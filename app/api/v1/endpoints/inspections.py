import os
import uuid

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy.orm import Session

from app.core.database import get_db, safe_commit
from app.core.security import get_current_subject, get_current_user
from app.models.inspection import VehicleDocument
from app.schemas.inspection import VehicleDocumentOut
from app.services import storage
from app.services.redis_broadcaster import broadcaster, entity_event

router = APIRouter()

UPLOAD_KIND = "transport_documents"
MAX_UPLOAD_SIZE = 15 * 1024 * 1024  # 15 MB

@router.post("/transport_documents", response_model=VehicleDocumentOut, status_code=201, tags=["Vehicle Documents"])
@router.post("/documents", response_model=VehicleDocumentOut, status_code=201, tags=["Vehicle Documents"])
def create_vehicle_document(
    vehicle_type: str = Form(...),
    vehicle_nummer: str = Form(...),
    title: str = Form(""),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user)
):
    if vehicle_type not in ["lkw", "chassi"]:
        raise HTTPException(status_code=400, detail="vehicle_type must be lkw or chassi")

    ext = os.path.splitext(file.filename or "")[1].lower()
    if ext not in [".pdf", ".jpg", ".jpeg", ".png"]:
        raise HTTPException(status_code=400, detail="Allowed extensions are PDF, JPG, PNG")

    unique_filename = f"doc_{uuid.uuid4().hex}{ext}"

    try:
        storage.save_upload(
            file.file,
            UPLOAD_KIND,
            unique_filename,
            MAX_UPLOAD_SIZE,
            content_type=file.content_type,
        )
    except storage.FileTooLarge:
        raise HTTPException(status_code=413, detail="Файл слишком большой (максимум 15MB)")
    except storage.StorageError as e:
        raise HTTPException(status_code=500, detail=f"Could not save file: {e}")

    # Fallback to original filename if title is empty
    if not title.strip():
        title = os.path.splitext(file.filename or "Document")[0]

    item = VehicleDocument(
        vehicle_type=vehicle_type,
        vehicle_nummer=vehicle_nummer,
        title=title,
        file_name=unique_filename,
        mime=file.content_type or "application/octet-stream",
        uploaded_by=current_user.get("id")
    )
    
    db.add(item)
    safe_commit(db, item)
    broadcaster.publish_sync("inspections", entity_event("vehicle_document", "created", id=item.id))
    return item

@router.delete("/transport_documents/{document_id}", tags=["Vehicle Documents"])
@router.delete("/documents/{document_id}", tags=["Vehicle Documents"])
def delete_vehicle_document(
    document_id: int,
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user)
):
    """
    Delete a vehicle document record.
    """
    item = db.query(VehicleDocument).filter(VehicleDocument.id == document_id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Документ не найден")

    if item.file_name:
        storage.delete(UPLOAD_KIND, item.file_name)

    db.delete(item)
    safe_commit(db)
    broadcaster.publish_sync("inspections", entity_event("vehicle_document", "deleted", id=document_id))
    return {"status": 200, "message": "Документ удален"}

@router.get("/transport_documents", response_model=list[VehicleDocumentOut], tags=["Vehicle Documents"])
@router.get("/documents", response_model=list[VehicleDocumentOut], tags=["Vehicle Documents"])
def get_vehicle_documents(
    vehicle_type: str | None = None,
    vehicle_nummer: str | None = None,
    db: Session = Depends(get_db),
    subject: dict = Depends(get_current_subject)
):
    query = db.query(VehicleDocument)
    if vehicle_type:
        query = query.filter(VehicleDocument.vehicle_type == vehicle_type)
    if vehicle_nummer:
        query = query.filter(VehicleDocument.vehicle_nummer == vehicle_nummer)
    return query.order_by(VehicleDocument.created_at.desc()).all()
