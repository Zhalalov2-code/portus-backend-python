from datetime import date, timedelta
import pytest
from app.models.user import User
from app.models.reference import Department
from app.models.vacation import Vacation, VacationEntitlement
from app.core.security import get_password_hash, issue_token


@pytest.fixture
def hr_user(db_session):
    dept = Department(name="Personalabteilung")
    db_session.add(dept)
    db_session.commit()
    db_session.refresh(dept)

    user = User(
        username="hr_user",
        password=get_password_hash("secret123"),
        name="Petra",
        lastname="HR",
        role="user",
        department_id=dept.id,
        vacation_days_per_year=30,
    )
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)
    return user


@pytest.fixture
def manager_user(db_session):
    dept = Department(name="Leitung")
    db_session.add(dept)
    db_session.commit()
    db_session.refresh(dept)

    user = User(
        username="manager_user",
        password=get_password_hash("secret123"),
        name="Clara",
        lastname="Chef",
        role="owner",
        department_id=dept.id,
        vacation_days_per_year=30,
    )
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)
    return user


@pytest.fixture
def employee_user(db_session):
    dept = Department(name="Lager")
    db_session.add(dept)
    db_session.commit()
    db_session.refresh(dept)

    user = User(
        username="erik_user",
        password=get_password_hash("secret123"),
        name="Erik",
        lastname="Mitarbeiter",
        role="user",
        department_id=dept.id,
        vacation_days_per_year=25,
    )
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)
    return user


@pytest.fixture
def teamleiter_user(db_session, employee_user):
    user = User(
        username="tim_teamleiter",
        password=get_password_hash("secret123"),
        name="Tim",
        lastname="Leiter",
        role="teamleiter",
        department_id=employee_user.department_id,
        vacation_days_per_year=30,
    )
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)
    return user


def auth_client(client, db_session, user):
    token = issue_token(db_session, subject_type="user", subject_id=user.id)
    client.headers.update({"Authorization": f"Bearer {token}"})
    return client


def test_get_holidays(client, db_session, employee_user):
    c = auth_client(client, db_session, employee_user)
    resp = c.get("/vacations/holidays?year=2026&state=HH")
    assert resp.status_code == 200
    holidays = resp.json()
    assert len(holidays) > 0
    names = [h["name"] for h in holidays]
    assert "Neujahr" in names
    assert "Tag der Arbeit" in names


def test_create_and_list_vacations(client, db_session, employee_user):
    c = auth_client(client, db_session, employee_user)
    # Mon 2026-06-01 to Fri 2026-06-05 (5 working days)
    payload = {
        "user_id": employee_user.id,
        "absence_type": "urlaub",
        "start_date": "2026-06-01",
        "end_date": "2026-06-05",
        "half_day_start": False,
        "half_day_end": False,
        "reason": "Sommerurlaub",
    }
    resp = c.post("/vacations", json=payload)
    assert resp.status_code == 201
    data = resp.json()
    assert data["user_id"] == employee_user.id
    assert data["status"] == "pending"
    assert data["days_count"] == 5.0
    assert data["absence_type"] == "urlaub"
    assert data["user_name"] == "Erik"
    vac_id = data["id"]

    # Overlap check
    resp_overlap = c.post("/vacations", json=payload)
    assert resp_overlap.status_code == 400

    # List vacations
    resp_list = c.get(f"/vacations?user_id={employee_user.id}&year=2026")
    assert resp_list.status_code == 200
    items = resp_list.json()
    assert len(items) == 1
    assert items[0]["id"] == vac_id


def test_two_stage_approval_workflow_with_teamleiter(client, db_session, employee_user, teamleiter_user, manager_user):
    # 1. Employee creates request in department with Teamleiter
    c_emp = auth_client(client, db_session, employee_user)
    payload = {
        "user_id": employee_user.id,
        "absence_type": "schulung",
        "start_date": "2026-07-06",
        "end_date": "2026-07-10",
        "reason": "Fortbildung",
    }
    resp = c_emp.post("/vacations", json=payload)
    assert resp.status_code == 201
    data = resp.json()
    vac_id = data["id"]
    assert data["has_teamleiter"] is True
    assert data["teamleiter_name"] == "Tim Leiter"

    # 2. Manager cannot approve directly before Teamleiter precheck
    c_mgr = auth_client(client, db_session, manager_user)
    resp_fail = c_mgr.put(f"/vacations/{vac_id}/status", json={"status": "approved"})
    assert resp_fail.status_code == 400

    # 3. Teamleiter prechecks -> hr_approved
    c_tl = auth_client(client, db_session, teamleiter_user)
    resp_precheck = c_tl.put(f"/vacations/{vac_id}/status", json={"status": "hr_approved", "approver_comment": "Geprüft von TL"})
    assert resp_precheck.status_code == 200
    assert resp_precheck.json()["status"] == "hr_approved"
    assert resp_precheck.json()["hr_comment"] == "Geprüft von TL"

    # 4. Manager releases -> approved
    c_mgr = auth_client(client, db_session, manager_user)
    resp_release = c_mgr.put(f"/vacations/{vac_id}/status", json={"status": "approved", "approver_comment": "Genehmigt"})
    assert resp_release.status_code == 200
    assert resp_release.json()["status"] == "approved"
    assert resp_release.json()["approver_comment"] == "Genehmigt"


def test_direct_approval_when_no_teamleiter(client, db_session, employee_user, manager_user):
    # Department Lager currently has NO teamleiter in this test
    c_emp = auth_client(client, db_session, employee_user)
    payload = {
        "user_id": employee_user.id,
        "absence_type": "urlaub",
        "start_date": "2026-07-13",
        "end_date": "2026-07-17",
        "reason": "Urlaub ohne TL",
    }
    resp = c_emp.post("/vacations", json=payload)
    assert resp.status_code == 201
    data = resp.json()
    assert data["has_teamleiter"] is False
    vac_id = data["id"]

    # Since department has NO teamleiter, manager can approve directly!
    c_mgr = auth_client(client, db_session, manager_user)
    resp_approve = c_mgr.put(f"/vacations/{vac_id}/status", json={"status": "approved", "approver_comment": "Direkt genehmigt"})
    assert resp_approve.status_code == 200
    assert resp_approve.json()["status"] == "approved"


def test_teamleiter_applies_direct_to_manager(client, db_session, teamleiter_user, manager_user):
    # Teamleiter themself creates a vacation request
    c_tl = auth_client(client, db_session, teamleiter_user)
    payload = {
        "user_id": teamleiter_user.id,
        "absence_type": "urlaub",
        "start_date": "2026-07-20",
        "end_date": "2026-07-24",
        "reason": "Urlaub des Teamleiters",
    }
    resp = c_tl.post("/vacations", json=payload)
    assert resp.status_code == 201
    data = resp.json()
    # Applicant is the teamleiter, so no other teamleiter exists for them -> direct to manager
    assert data["has_teamleiter"] is False
    vac_id = data["id"]

    # Manager approves directly
    c_mgr = auth_client(client, db_session, manager_user)
    resp_approve = c_mgr.put(f"/vacations/{vac_id}/status", json={"status": "approved"})
    assert resp_approve.status_code == 200
    assert resp_approve.json()["status"] == "approved"


def test_sick_leave_hr_cannot_approve_only_owner_can(client, db_session, employee_user, hr_user, manager_user):
    # HR adds a sick leave for an employee
    c_hr = auth_client(client, db_session, hr_user)
    payload = {
        "user_id": employee_user.id,
        "absence_type": "krank",
        "start_date": "2026-08-03",
        "end_date": "2026-08-04",
        "reason": "Grippe",
        "status": "approved",  # HR tries to send approved, but backend must force pending
    }
    resp = c_hr.post("/vacations", json=payload)
    assert resp.status_code == 201
    vac_id = resp.json()["id"]
    assert resp.json()["absence_type"] == "krank"
    assert resp.json()["status"] == "pending"

    # HR attempts to approve -> MUST FAIL with 403 Forbidden
    resp_hr_approve = c_hr.put(f"/vacations/{vac_id}/status", json={"status": "approved", "approver_comment": "AU liegt vor"})
    assert resp_hr_approve.status_code == 403

    # Only Owner can approve sick leave directly
    c_owner = auth_client(client, db_session, manager_user)
    resp_owner_approve = c_owner.put(f"/vacations/{vac_id}/status", json={"status": "approved", "approver_comment": "Vom Chef genehmigt"})
    assert resp_owner_approve.status_code == 200
    assert resp_owner_approve.json()["status"] == "approved"


def test_hr_creates_vacation_for_self_is_pending_only(client, db_session, hr_user, manager_user):
    # HR creates vacation for herself
    c_hr = auth_client(client, db_session, hr_user)
    payload = {
        "user_id": hr_user.id,
        "absence_type": "urlaub",
        "start_date": "2026-08-10",
        "end_date": "2026-08-14",
        "reason": "Urlaub HR",
        "status": "approved",  # Form may attempt to send approved
    }
    resp = c_hr.post("/vacations", json=payload)
    assert resp.status_code == 201
    vac_id = resp.json()["id"]
    assert resp.json()["status"] == "pending"  # Must NEVER be approved immediately!

    # HR cannot approve it herself
    resp_fail = c_hr.put(f"/vacations/{vac_id}/status", json={"status": "approved"})
    assert resp_fail.status_code == 403

    # Owner approves it
    c_owner = auth_client(client, db_session, manager_user)
    resp_ok = c_owner.put(f"/vacations/{vac_id}/status", json={"status": "approved"})
    assert resp_ok.status_code == 200
    assert resp_ok.json()["status"] == "approved"


def test_vacation_summary_calculation(client, db_session, employee_user):
    c = auth_client(client, db_session, employee_user)
    # Create and approve a 5-day vacation
    v = Vacation(
        user_id=employee_user.id,
        department_id=employee_user.department_id,
        absence_type="urlaub",
        start_date=date(2026, 9, 7),
        end_date=date(2026, 9, 11),
        days_count=5.0,
        status="approved",
    )
    # And a pending 3-day vacation
    v_pending = Vacation(
        user_id=employee_user.id,
        department_id=employee_user.department_id,
        absence_type="urlaub",
        start_date=date(2026, 10, 5),
        end_date=date(2026, 10, 7),
        days_count=3.0,
        status="pending",
    )
    db_session.add_all([v, v_pending])
    db_session.commit()

    resp = c.get(f"/vacations/summary?user_id={employee_user.id}&year=2026")
    assert resp.status_code == 200
    data = resp.json()
    assert data["base_days"] == 25
    assert data["used_days"] == 5.0
    assert data["pending_days"] == 3.0
    assert data["remaining_days"] == 20.0
    assert data["available_days"] == 17.0


def test_soft_delete_vacation(client, db_session, employee_user, hr_user):
    c_emp = auth_client(client, db_session, employee_user)
    payload = {
        "user_id": employee_user.id,
        "absence_type": "urlaub",
        "start_date": "2026-11-02",
        "end_date": "2026-11-06",
    }
    resp = c_emp.post("/vacations", json=payload)
    vac_id = resp.json()["id"]

    c_hr = auth_client(client, db_session, hr_user)
    del_resp = c_hr.delete(f"/vacations/{vac_id}?requester_id={hr_user.id}")
    assert del_resp.status_code == 204

    # Deleted vacation should not appear in list
    list_resp = c_emp.get(f"/vacations?user_id={employee_user.id}&year=2026")
    assert not any(v["id"] == vac_id for v in list_resp.json())


def test_reject_requires_comment(client, db_session, employee_user, teamleiter_user):
    c_emp = auth_client(client, db_session, employee_user)
    resp = c_emp.post("/vacations", json={
        "user_id": employee_user.id,
        "absence_type": "urlaub",
        "start_date": "2026-12-07",
        "end_date": "2026-12-11",
    })
    vac_id = resp.json()["id"]

    c_tl = auth_client(client, db_session, teamleiter_user)
    resp_empty = c_tl.put(f"/vacations/{vac_id}/status", json={"status": "rejected", "approver_comment": "  "})
    assert resp_empty.status_code == 400

    resp_ok = c_tl.put(
        f"/vacations/{vac_id}/status",
        json={"status": "rejected", "approver_comment": "Zu wenig Personal in KW 50"},
    )
    assert resp_ok.status_code == 200
    assert resp_ok.json()["status"] == "rejected"
    assert "Zu wenig Personal" in resp_ok.json()["approver_comment"]

    from app.models.notification import Notification
    notes = (
        db_session.query(Notification)
        .filter(Notification.user_id == employee_user.id, Notification.type == "vacation_status")
        .all()
    )
    assert notes
    assert "abgelehnt" in notes[-1].message.lower() or "Grund" in notes[-1].message
    assert "Zu wenig Personal" in notes[-1].message
    assert notes[-1].vacation_id == vac_id


def test_department_limit_blocks_fourth(client, db_session, employee_user):
    dept_id = employee_user.department_id
    start, end = date(2026, 5, 4), date(2026, 5, 8)  # Mon–Fri

    others = []
    for i in range(3):
        u = User(
            username=f"lager_peer_{i}",
            password=get_password_hash("x"),
            name=f"Peer{i}",
            lastname="Lager",
            role="mitarbeiter",
            department_id=dept_id,
            vacation_days_per_year=28,
        )
        db_session.add(u)
        db_session.flush()
        others.append(u)
        db_session.add(Vacation(
            user_id=u.id,
            department_id=dept_id,
            absence_type="urlaub",
            start_date=start,
            end_date=end,
            days_count=5.0,
            status="approved",
        ))
    db_session.commit()

    c = auth_client(client, db_session, employee_user)
    resp = c.post("/vacations", json={
        "user_id": employee_user.id,
        "absence_type": "urlaub",
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
    })
    assert resp.status_code == 422
    body = resp.json()
    assert body["error"] == "department_limit"
    assert body["limit"] == 3
    assert body["count"] == 3
    assert body["date"] == "2026-05-04"
    assert len(body["names"]) == 3

    # krank is exempt from the department cap
    resp_krank = c.post("/vacations", json={
        "user_id": employee_user.id,
        "absence_type": "krank",
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
    })
    assert resp_krank.status_code == 201


def test_department_max_concurrent_absences_override(client, db_session, employee_user, hr_user):
    dept_id = employee_user.department_id
    c_hr = auth_client(client, db_session, hr_user)
    put = c_hr.put(f"/references/departments/{dept_id}", json={"max_concurrent_absences": 2})
    assert put.status_code == 200
    assert put.json()["max_concurrent_absences"] == 2

    start, end = date(2026, 6, 15), date(2026, 6, 16)
    for i in range(2):
        u = User(
            username=f"cap2_{i}",
            password=get_password_hash("x"),
            name=f"Cap{i}",
            lastname="Two",
            role="mitarbeiter",
            department_id=dept_id,
            vacation_days_per_year=28,
        )
        db_session.add(u)
        db_session.flush()
        db_session.add(Vacation(
            user_id=u.id,
            department_id=dept_id,
            absence_type="urlaub",
            start_date=start,
            end_date=end,
            days_count=2.0,
            status="pending",
        ))
    db_session.commit()

    c = auth_client(client, db_session, employee_user)
    resp = c.post("/vacations", json={
        "user_id": employee_user.id,
        "absence_type": "urlaub",
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
    })
    assert resp.status_code == 422
    assert resp.json()["limit"] == 2


def test_put_summary_hr_carryover(client, db_session, employee_user, hr_user):
    c_hr = auth_client(client, db_session, hr_user)
    # Deadline must be in the future relative to "today" (test run date),
    # otherwise carryover is treated as expired for the current year.
    resp = c_hr.put("/vacations/summary", json={
        "requester_id": hr_user.id,
        "user_id": employee_user.id,
        "year": 2026,
        "base_days": 28,
        "carryover_days": 5,
        "carryover_deadline": "2026-12-31",
    })
    assert resp.status_code == 200
    data = resp.json()
    assert data["base_days"] == 28
    assert data["carryover_days"] == 5.0
    assert data["carryover_deadline"] == "2026-12-31"
    assert data["total_days"] == 33.0

    c_emp = auth_client(client, db_session, employee_user)
    get_resp = c_emp.get(f"/vacations/summary?user_id={employee_user.id}&year=2026")
    assert get_resp.status_code == 200
    assert get_resp.json()["base_days"] == 28
    assert get_resp.json()["carryover_days"] == 5.0


def test_vacation_attachment_upload(client, db_session, employee_user, b2):
    c = auth_client(client, db_session, employee_user)
    create = c.post("/vacations", json={
        "user_id": employee_user.id,
        "absence_type": "krank",
        "start_date": "2026-12-14",
        "end_date": "2026-12-15",
        "reason": "AU",
    })
    assert create.status_code == 201
    vac_id = create.json()["id"]

    up = c.post(
        f"/vacations/{vac_id}/attachment",
        files={"file": ("au.pdf", b"%PDF-1.4 fake", "application/pdf")},
    )
    assert up.status_code == 200
    body = up.json()
    assert body["attachment_filename"] == "au.pdf"
    assert body["attachment_path"].startswith("vacation_attachments/")

    listed = c.get(f"/vacations?user_id={employee_user.id}&year=2026")
    match = next(v for v in listed.json() if v["id"] == vac_id)
    assert match["attachment_filename"] == "au.pdf"

    deleted = c.delete(f"/vacations/{vac_id}/attachment?requester_id={employee_user.id}")
    assert deleted.status_code == 200
    assert deleted.json()["attachment_path"] is None
