import os
import uuid
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, File, Form, UploadFile
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import get_current_subject, get_current_user
from app.models.inspection import VehicleDocument
from app.schemas.inspection import VehicleDocumentOut
from app.services.redis_broadcaster import broadcaster, entity_event

router = APIRouter()

UPLOAD_DIR = "uploads/documents"
os.makedirs(UPLOAD_DIR, exist_ok=True)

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
    file_path = os.path.join(UPLOAD_DIR, unique_filename)

    try:
        with open(file_path, "wb") as buffer:
            buffer.write(file.file.read())
    except Exception as e:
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
    db.commit()
    db.refresh(item)
    broadcaster.publish_sync("inspections", entity_event("vehicle_document", "created", id=item.id))
    return item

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

    # Удаляем файл с диска
    if item.file_name:
        file_path = os.path.join(UPLOAD_DIR, item.file_name)
        if os.path.exists(file_path):
            os.remove(file_path)

    db.delete(item)
    db.commit()
    broadcaster.publish_sync("inspections", entity_event("vehicle_document", "deleted", id=document_id))
    return {"status": 200, "message": "Документ удален"}

@router.get("/documents", response_model=List[VehicleDocumentOut], tags=["Vehicle Documents"])
def get_vehicle_documents(
    vehicle_type: Optional[str] = None,
    vehicle_nummer: Optional[str] = None,
    db: Session = Depends(get_db),
    subject: dict = Depends(get_current_subject)
):
    query = db.query(VehicleDocument)
    if vehicle_type:
        query = query.filter(VehicleDocument.vehicle_type == vehicle_type)
    if vehicle_nummer:
        query = query.filter(VehicleDocument.vehicle_nummer == vehicle_nummer)
    return query.order_by(VehicleDocument.created_at.desc()).all()
