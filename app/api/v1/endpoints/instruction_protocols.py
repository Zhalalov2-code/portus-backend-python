"""Офисные протоколы ознакомления с инструкциями."""

from __future__ import annotations

import base64
import io
import json
import uuid
from datetime import date, datetime
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from sqlalchemy.orm import Session

from app.core.database import get_db, safe_commit
from app.core.security import get_current_user
from app.models.driver_instruction_protocol import (
    DriverInstructionProtocol,
    DriverInstructionProtocolItem,
)
from app.models.driver_instructions import DriverInstructions
from app.models.fahrer import Fahrer
from app.schemas.driver_instruction_protocol import (
    DriverInstructionProtocolResponse,
    ProtocolItemInput,
)
from app.services.instruction_protocol_pdf import build_protocol_pdf
from app.services.storage import FileTooLarge, StorageError, delete, save_upload

router = APIRouter()

STORAGE_PDF = "instruction_protocols"
STORAGE_SIG = "instruction_signatures"
PDF_MAX = 20 * 1024 * 1024
SIG_MAX = 5 * 1024 * 1024


def _assert_staff(user: dict):
    if user.get("type") == "fahrer":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Nur Büromitarbeiter dürfen Protokolle erstellen",
        )


def _public_path(kind: str, name: str) -> str:
    return f"/portusAdminApi/api/uploads/{kind}/{name}"


def _basename(path: str | None) -> str | None:
    if not path:
        return None
    return path.rsplit("/", 1)[-1]


def _parse_items(raw: str) -> list[ProtocolItemInput]:
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as e:
        raise HTTPException(status_code=400, detail=f"items: ungültiges JSON ({e})") from e
    if not isinstance(data, list) or not data:
        raise HTTPException(status_code=400, detail="items muss eine nicht-leere Liste sein")
    try:
        return [ProtocolItemInput.model_validate(row) for row in data]
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"items: {e}") from e


def _decode_signature(
    signature_file: UploadFile | None,
    signature_base64: str | None,
) -> bytes:
    if signature_file is not None and signature_file.filename:
        data = signature_file.file.read()
        if not data:
            raise HTTPException(status_code=400, detail="Unterschrift-Datei ist leer")
        if len(data) > SIG_MAX:
            raise HTTPException(status_code=413, detail="Unterschrift zu groß")
        return data
    if signature_base64:
        raw = signature_base64.strip()
        if "," in raw and raw.lower().startswith("data:"):
            raw = raw.split(",", 1)[1]
        try:
            data = base64.b64decode(raw, validate=False)
        except Exception as e:
            raise HTTPException(status_code=400, detail="Ungültige Base64-Unterschrift") from e
        if not data:
            raise HTTPException(status_code=400, detail="Unterschrift ist leer")
        if len(data) > SIG_MAX:
            raise HTTPException(status_code=413, detail="Unterschrift zu groß")
        return data
    raise HTTPException(status_code=400, detail="Unterschrift fehlt (Datei oder signature_base64)")


@router.get("", response_model=list[DriverInstructionProtocolResponse])
def list_protocols(
    id_fahrer: Optional[int] = None,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    _assert_staff(user)
    q = db.query(DriverInstructionProtocol).order_by(DriverInstructionProtocol.signed_at.desc())
    if id_fahrer is not None:
        q = q.filter(DriverInstructionProtocol.id_fahrer == id_fahrer)
    return q.limit(200).all()


@router.get("/{protocol_id}", response_model=DriverInstructionProtocolResponse)
def get_protocol(
    protocol_id: int,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    _assert_staff(user)
    row = (
        db.query(DriverInstructionProtocol)
        .filter(DriverInstructionProtocol.id == protocol_id)
        .first()
    )
    if not row:
        raise HTTPException(status_code=404, detail="Protokoll nicht gefunden")
    return row


@router.post("", response_model=DriverInstructionProtocolResponse, status_code=status.HTTP_201_CREATED)
def create_protocol(
    id_fahrer: int = Form(...),
    items: str = Form(..., description='JSON: [{"id_instruction":1,"viewed":true},...]'),
    birth_date: Optional[str] = Form(None),
    signature_base64: Optional[str] = Form(None),
    signature_file: Optional[UploadFile] = File(None),
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    """Создать протокол: галочки по инструкциям + подпись → PDF в B2."""
    _assert_staff(user)

    fahrer = db.query(Fahrer).filter(Fahrer.id_fahrer == id_fahrer).first()
    if not fahrer:
        raise HTTPException(status_code=404, detail="Fahrer nicht gefunden")

    parsed_items = _parse_items(items)
    instruction_ids = [i.id_instruction for i in parsed_items]
    if len(set(instruction_ids)) != len(instruction_ids):
        raise HTTPException(status_code=400, detail="Doppelte Anweisung in items")

    instructions = (
        db.query(DriverInstructions)
        .filter(DriverInstructions.id.in_(instruction_ids))
        .all()
    )
    by_id = {ins.id: ins for ins in instructions}
    missing = [i for i in instruction_ids if i not in by_id]
    if missing:
        raise HTTPException(status_code=400, detail=f"Unbekannte Anweisungen: {missing}")

    # Все активные инструкции должны быть в протоколе
    active = (
        db.query(DriverInstructions)
        .filter(DriverInstructions.is_active.is_(True))
        .all()
    )
    active_ids = {a.id for a in active}
    submitted = set(instruction_ids)
    if active_ids - submitted:
        raise HTTPException(
            status_code=400,
            detail="Nicht alle aktiven Anweisungen sind im Protokoll markiert",
        )
    if submitted - active_ids:
        # Разрешаем только активные на момент подписи
        raise HTTPException(
            status_code=400,
            detail="Protokoll darf nur aktive Anweisungen enthalten",
        )

    parsed_birth: date | None = None
    if birth_date:
        try:
            parsed_birth = date.fromisoformat(birth_date[:10])
        except ValueError as e:
            raise HTTPException(status_code=400, detail="birth_date: YYYY-MM-DD erwartet") from e

    sig_bytes = _decode_signature(signature_file, signature_base64)
    signed_at = datetime.now()

    pdf_items = []
    for item in parsed_items:
        ins = by_id[item.id_instruction]
        pdf_items.append(
            {
                "instruction_name": ins.name_instruction,
                "version": ins.version,
                "viewed": bool(item.viewed),
            }
        )

    pdf_bytes = build_protocol_pdf(
        fahrer_name=fahrer.name,
        fahrer_lastname=fahrer.lastname,
        birth_date=parsed_birth,
        signed_at=signed_at,
        items=pdf_items,
        signature_png=sig_bytes,
    )

    uploaded: list[tuple[str, str]] = []
    try:
        sig_name = f"{uuid.uuid4().hex}.png"
        save_upload(
            source=io.BytesIO(sig_bytes),
            kind=STORAGE_SIG,
            file_name=sig_name,
            max_size=SIG_MAX,
            content_type="image/png",
        )
        uploaded.append((STORAGE_SIG, sig_name))
        sig_path = _public_path(STORAGE_SIG, sig_name)

        pdf_name = f"{uuid.uuid4().hex}.pdf"
        save_upload(
            source=io.BytesIO(pdf_bytes),
            kind=STORAGE_PDF,
            file_name=pdf_name,
            max_size=PDF_MAX,
            content_type="application/pdf",
        )
        uploaded.append((STORAGE_PDF, pdf_name))
        pdf_path = _public_path(STORAGE_PDF, pdf_name)

        created_by = user.get("id") if user.get("type") == "user" else None

        protocol = DriverInstructionProtocol(
            id_fahrer=fahrer.id_fahrer,
            fahrer_name=fahrer.name,
            fahrer_lastname=fahrer.lastname,
            birth_date=parsed_birth,
            status="signed",
            protocol_pdf_path=pdf_path,
            protocol_pdf_filename=f"Protokoll_{fahrer.lastname}_{signed_at.strftime('%Y%m%d_%H%M')}.pdf",
            signature_image_path=sig_path,
            created_by=created_by,
            signed_at=signed_at,
        )
        for item in parsed_items:
            ins = by_id[item.id_instruction]
            protocol.items.append(
                DriverInstructionProtocolItem(
                    id_instruction=ins.id,
                    instruction_name=ins.name_instruction,
                    version=ins.version,
                    viewed=1 if item.viewed else 0,
                )
            )

        db.add(protocol)
        safe_commit(db, protocol)
        db.refresh(protocol)
        return protocol

    except FileTooLarge:
        for kind, name in uploaded:
            delete(kind=kind, file_name=name)
        raise HTTPException(status_code=413, detail="Datei zu groß")
    except StorageError as e:
        for kind, name in uploaded:
            delete(kind=kind, file_name=name)
        raise HTTPException(status_code=500, detail=f"Speicherfehler: {e}") from e
    except Exception:
        for kind, name in uploaded:
            delete(kind=kind, file_name=name)
        raise


@router.delete("/{protocol_id}")
def delete_protocol(
    protocol_id: int,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    _assert_staff(user)

    row = (
        db.query(DriverInstructionProtocol)
        .filter(DriverInstructionProtocol.id == protocol_id)
        .first()
    )
    if not row:
        raise HTTPException(status_code=404, detail="Protokoll nicht gefunden")

    for path, kind in (
        (row.protocol_pdf_path, STORAGE_PDF),
        (row.signature_image_path, STORAGE_SIG),
    ):
        name = _basename(path)
        if name:
            delete(kind=kind, file_name=name)

    db.delete(row)
    safe_commit(db)
    return {"detail": "Protokoll gelöscht"}
