from fastapi import APIRouter, HTTPException, status, Depends
from app.schemas.driver_vacation import VacationCreate, VacationResponse, BlockedDatesResponse, VacationDecision
from app.models.driver_vacation import DriverVacation
from app.models.fahrer import Fahrer
from sqlalchemy.orm import Session, joinedload
from sqlalchemy import select, and_
from app.core.database import get_db, safe_commit
from app.core.security import get_current_user, get_current_subject
from app.services.redis_broadcaster import broadcaster, entity_event
from datetime import timedelta, date

router = APIRouter()

MAX_DRIVERS_PER_DAY = 3

ACTIVE_STATUSES = [
    'pending_teamlead',
    'pending_boss',
    'approved'
]

# Drivers may edit/delete only while the request is still with the teamlead.
DRIVER_MUTABLE_STATUSES = ('pending_teamlead',)



@router.post('', response_model=VacationResponse, status_code=status.HTTP_201_CREATED)
def create_driver_vacation(
    payload: VacationCreate,
    db: Session = Depends(get_db),
    subject: dict = Depends(get_current_subject)):
    
    # 1. Проверка авторизации
    role = subject.get("data", {}).get("role", "").lower()
    
    if subject.get("type") == "fahrer":
        user_id = subject["data"].get("id_fahrer")
    elif subject.get("type") == "user" and role in ["owner", "teamleiter"]:
        if not payload.id_fahrer:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Менеджер должен указать id_fahrer")
        user_id = payload.id_fahrer
    else:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Нет прав на создание отпуска")

    # Проверка 1: нет ли у водителя уже активной заявки на эти даты
    own_overlap_query = select(DriverVacation).where(
        and_(
         DriverVacation.id_fahrer == user_id,
         DriverVacation.start_date <= payload.end_date,
         DriverVacation.end_date >= payload.start_date,
         DriverVacation.status.in_(ACTIVE_STATUSES)
        )
    )

    own_overlap = db.scalar(own_overlap_query)
    if own_overlap:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail = "У водителя уже есть активная заявка на отпуск")
    
    # Проверка 2: пересекающиеся заявки с блокировкой строк (anti race on capacity)
    overlap_query = (
        select(DriverVacation)
        .where(
            and_(
                DriverVacation.status.in_(ACTIVE_STATUSES),
                DriverVacation.start_date <= payload.end_date,
                DriverVacation.end_date >= payload.start_date,
            )
        )
        .with_for_update()
    )

    existing_vacations = db.scalars(overlap_query).all()

    # Проверка 3: поденный подсчет занятых мест
    blocked_dates: list[date] = []
    current_day = payload.start_date

    while current_day <= payload.end_date:
        count = sum(1 for v in existing_vacations if v.start_date <= current_day <= v.end_date) 
        if count >= MAX_DRIVERS_PER_DAY:
            blocked_dates.append(current_day)
        current_day += timedelta(days=1)

    if blocked_dates:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail = f"На выбранные даты уже есть заявки {blocked_dates}, превышен лимит в {MAX_DRIVERS_PER_DAY} человека.")

    fahrer = db.get(Fahrer, user_id)

    new_vacation = DriverVacation(
        id_fahrer = user_id,
        driver_uid = fahrer.driver_uid if fahrer else None,
        start_date = payload.start_date,
        end_date = payload.end_date,
        count_day_vacation = payload.count_day_vacation,
        driver_comment = payload.driver_comment,
        absence_type = payload.absence_type or 'urlaub',
        status = "pending_teamlead"
    )

    db.add(new_vacation)
    safe_commit(db, new_vacation)

    broadcaster.publish_sync(
        "driver_vacation",
        entity_event("driver_vacation", "created", id=new_vacation.id, fahrer_id=user_id)
    )

    return new_vacation


@router.get('/my-vacations', response_model=list[VacationResponse], status_code=status.HTTP_200_OK)
def get_my_vacations(subject: dict = Depends(get_current_subject), db: Session = Depends(get_db)):
    if subject.get("type") != "fahrer":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Только для водителей")
    user_id = subject["data"].get("id_fahrer")
    return db.scalars(select(DriverVacation).where(DriverVacation.id_fahrer == user_id).order_by(DriverVacation.start_date.desc())).all()

@router.get('/all-driver-vacation', response_model=list[VacationResponse], status_code=status.HTTP_200_OK)
def get_all_vacations(db: Session = Depends(get_db), subject: dict = Depends(get_current_subject)):
    query = select(DriverVacation).options(joinedload(DriverVacation.fahrer))

    if subject.get("type") == "fahrer":
        query = query.where(
            DriverVacation.id_fahrer == subject["data"]["id_fahrer"],
            DriverVacation.status == "approved",
        )
        return db.scalars(query.order_by(DriverVacation.start_date.desc())).all()

    role = subject["data"].get("role", "").lower()
    
    if role == "owner":
        query = query.where(DriverVacation.status != "pending_teamlead")
    elif role == "teamleiter":
        pass 
    else:
        query = query.where(DriverVacation.status == "approved")
        
    return db.scalars(query.order_by(DriverVacation.start_date.desc())).all()


@router.get('/blocked-dates', response_model=BlockedDatesResponse, status_code=status.HTTP_200_OK)
def get_blocked_dates(
    start_date: date,
    end_date: date,
    db: Session = Depends(get_db),
    subject: dict = Depends(get_current_subject),
):
    if end_date < start_date:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail = "Конечная дата не может быть раньше начальной")

    # Проверка пересекающиеся заявки
    overlap_query = select(DriverVacation).where(
        and_(
            DriverVacation.status.in_(ACTIVE_STATUSES),
            DriverVacation.start_date <= end_date,
            DriverVacation.end_date >= start_date    
        )
    )

    existing_vacations = db.scalars(overlap_query).all()

    blocked_dates: list[date] = []
    current_day = start_date

    while current_day <= end_date:
        count = sum(1 for v in existing_vacations if v.start_date <= current_day <= v.end_date) 
        if count >= MAX_DRIVERS_PER_DAY:
            blocked_dates.append(current_day)
        current_day += timedelta(days=1)

    return BlockedDatesResponse(blocked_dates=blocked_dates, max_limit_per_day=MAX_DRIVERS_PER_DAY)


@router.post('/{vacation_id}/teamlead_decision', status_code=status.HTTP_200_OK, response_model=VacationResponse)
def teamlead_decide(vacation_id: int, decision: VacationDecision, db: Session = Depends(get_db), current_user: dict = Depends(get_current_user)):
    role = current_user.get("role", "").lower()
    if role not in ["owner", "teamleiter"]:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Доступ запрещен")

    vacation = db.get(DriverVacation, vacation_id)
    if not vacation:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail = "Заявка не найдена")

    # Проверка что заявка еще в статусе pending_teamlead
    if vacation.status != "pending_teamlead":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail = f"Нельзя изменить заявку в текущем статусе {vacation.status}")
    
    vacation.teamlead_id = current_user.get("id")
    if decision.action == "approve":
        vacation.teamlead_comment = decision.comment or "Одобрено Тимлидом"
        vacation.status = "pending_boss"
    else:
        vacation.teamlead_comment = decision.comment or "Отклонено Тимлидом"
        vacation.status = "rejected_by_teamlead"

    safe_commit(db, vacation)

    broadcaster.publish_sync(
        "driver_vacation",
        entity_event("driver_vacation", "updated", id=vacation.id, status=vacation.status)
    )

    return vacation
    
@router.post('/{vacation_id}/boss-decision', status_code=status.HTTP_200_OK, response_model=VacationResponse)
def boss_decide(vacation_id: int, decision: VacationDecision, db: Session = Depends(get_db), current_user: dict = Depends(get_current_user)):
    role = current_user.get("role", "").lower()
    if role != "owner":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Доступ запрещен")

    vacation = db.get(DriverVacation, vacation_id)
    if not vacation:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail = "Заявка не найдена")

    # Проверка что заявка еще в статусе pending_boss
    if vacation.status != "pending_boss":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail = f"Нельзя изменить заявку в текущем статусе {vacation.status}")
    
    vacation.boss_id = current_user.get("id")
    if decision.action == "approve":
        vacation.boss_comment = decision.comment or "Одобрено руководством"
        vacation.status = "approved"
    else:
        vacation.boss_comment = decision.comment or "Отклонено руководством"
        vacation.status = "rejected_by_boss"

    safe_commit(db, vacation)

    broadcaster.publish_sync(
        "driver_vacation",
        entity_event("driver_vacation", "updated", id=vacation.id, status=vacation.status)
    )

    return vacation

@router.post('/{vacation_id}/cancel', status_code=status.HTTP_200_OK, response_model=VacationResponse)
def cancel_vacation(vacation_id: int, db: Session = Depends(get_db), subject: dict = Depends(get_current_subject)):
    if subject.get("type") != "fahrer":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Только для водителей")
    user_id = subject["data"].get("id_fahrer")
    vacation = db.get(DriverVacation, vacation_id)
    if not vacation:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail = "Заявка не найдена")
    
    if vacation.id_fahrer != user_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail = "У вас нет прав на отмену этой заявки")
    
    if vacation.status != "approved":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail = f"Нельзя отменить заявку в текущем статусе {vacation.status}")
    
    vacation.status = "cancelled"
    safe_commit(db, vacation)

    broadcaster.publish_sync(
        "driver_vacation",
        entity_event("driver_vacation", "updated", id=vacation.id, status=vacation.status)
    )
    
    return vacation

@router.post('/{vacation_id}/reject_by_teamleader')
def reject_vacation_by_teamlead(vacation_id: int, db: Session = Depends(get_db), current_user: dict = Depends(get_current_user)):
    role = current_user.get("role", "").lower()
    if role not in ["owner", "teamleiter"]:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Доступ запрещен")

    vacation = db.get(DriverVacation, vacation_id)
    if not vacation:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail = "Заявка не найдена")
    
    if vacation.status != "pending_teamlead":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail = f"Нельзя изменить заявку в текущем статусе {vacation.status}")
    
    vacation.teamlead_id = current_user.get("id")
    vacation.teamlead_comment = "Отклонено Тимлидом"
    vacation.status = "rejected_by_teamlead"
    safe_commit(db, vacation)

    broadcaster.publish_sync(
        "driver_vacation",
        entity_event("driver_vacation", "updated", id=vacation.id, status=vacation.status)
    )
    
    return vacation

@router.post('/{vacation_id}/reject_by_boss')
def reject_vacation_by_boss(vacation_id: int, db: Session = Depends(get_db), current_user: dict = Depends(get_current_user)):
    role = current_user.get("role", "").lower()
    if role != "owner":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Доступ запрещен")

    vacation = db.get(DriverVacation, vacation_id)
    if not vacation:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail = "Заявка не найдена")
    
    if vacation.status != "pending_boss":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail = f"Нельзя изменить заявку в текущем статусе {vacation.status}")
    
    vacation.boss_id = current_user.get("id")
    vacation.boss_comment = "Отклонено руководством"
    vacation.status = "rejected_by_boss"
    safe_commit(db, vacation)

    broadcaster.publish_sync(
        "driver_vacation",
        entity_event("driver_vacation", "updated", id=vacation.id, status=vacation.status)
    )
    
    return vacation

@router.delete('/{vacation_id}', status_code=status.HTTP_200_OK)
def delete_vacation(vacation_id: int, db: Session = Depends(get_db), subject: dict = Depends(get_current_subject)):
    role = subject.get("data", {}).get("role", "").lower()
    
    if subject.get("type") != "fahrer" and role not in ["owner", "teamleiter"]:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Нет прав на удаление отпуска")
        
    vacation = db.get(DriverVacation, vacation_id)
    if not vacation:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail = "Заявка не найдена")
    
    if subject.get("type") == "fahrer":
        user_id = subject["data"].get("id_fahrer")
        if vacation.id_fahrer != user_id:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail = "У вас нет прав на удаление этой заявки")
        if vacation.status not in DRIVER_MUTABLE_STATUSES:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Нельзя удалить заявку в статусе {vacation.status}. Отмените одобренный отпуск отдельно.",
            )
    elif vacation.status == "approved" and role != "owner":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Одобренный отпуск может удалить только owner",
        )
    
    db.delete(vacation)
    safe_commit(db)

    broadcaster.publish_sync(
        "driver_vacation",
        entity_event("driver_vacation", "deleted", id=vacation.id)
    )
    
    return {"message": "Заявка удалена"}

@router.put('/{vacation_id}')
def edit_vacation(vacation_id: int, payload: VacationCreate, db: Session = Depends(get_db), subject: dict = Depends(get_current_subject)):
    if subject.get("type") != "fahrer":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Только для водителей")
    user_id = subject["data"].get("id_fahrer")
    vacation = db.get(DriverVacation, vacation_id)
    
    if not vacation:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail = "Заявка не найдена")

    if vacation.id_fahrer != user_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail = "У вас нет прав на редактирование этой заявки")

    if vacation.status not in DRIVER_MUTABLE_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Нельзя редактировать заявку в статусе {vacation.status}",
        )

    # Re-check capacity for the new window (excluding this vacation).
    overlap_query = (
        select(DriverVacation)
        .where(
            and_(
                DriverVacation.id != vacation.id,
                DriverVacation.status.in_(ACTIVE_STATUSES),
                DriverVacation.start_date <= payload.end_date,
                DriverVacation.end_date >= payload.start_date,
            )
        )
        .with_for_update()
    )
    existing_vacations = db.scalars(overlap_query).all()
    blocked_dates: list[date] = []
    current_day = payload.start_date
    while current_day <= payload.end_date:
        count = sum(1 for v in existing_vacations if v.start_date <= current_day <= v.end_date)
        if count >= MAX_DRIVERS_PER_DAY:
            blocked_dates.append(current_day)
        current_day += timedelta(days=1)
    if blocked_dates:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"На выбранные даты уже есть заявки {blocked_dates}, превышен лимит в {MAX_DRIVERS_PER_DAY} человека.",
        )

    vacation.start_date = payload.start_date
    vacation.end_date = payload.end_date
    vacation.driver_comment = payload.driver_comment
    if payload.count_day_vacation is not None:
        vacation.count_day_vacation = payload.count_day_vacation
    if payload.absence_type:
        vacation.absence_type = payload.absence_type

    safe_commit(db, vacation)
    
    broadcaster.publish_sync(
        "driver_vacation",
        entity_event("driver_vacation", "updated", id=vacation.id)
    )
    
    return vacation