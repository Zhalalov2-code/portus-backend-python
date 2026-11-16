import base64
import io
import json

from app.models.fahrer import Fahrer
from app.models.driver_instructions import DriverInstructions
from app.models.driver_instruction_file import DriverInstructionFile


def _png_bytes() -> bytes:
    # Minimal 1x1 PNG
    return base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
    )


def _seed_fahrer(db):
    f = Fahrer(
        driver_code="P001",
        password="x",
        name="Max",
        lastname="Mustermann",
        lkw="",
        chassi="",
    )
    db.add(f)
    db.commit()
    db.refresh(f)
    return f


def _seed_instruction(db, name: str, version: str = "1.0", active: bool = True):
    ins = DriverInstructions(
        name_instruction=name,
        pdf_path="/portusAdminApi/api/uploads/instruction_files/x.pdf",
        pdf_filename="x.pdf",
        version=version,
        is_active=active,
    )
    db.add(ins)
    db.flush()
    db.add(
        DriverInstructionFile(
            id_instruction=ins.id,
            kind="pdf",
            file_path=ins.pdf_path,
            filename=ins.pdf_filename,
            sort_order=0,
        )
    )
    db.commit()
    db.refresh(ins)
    return ins


def test_create_protocol_with_signature(admin_client, db_session, b2):
    fahrer = _seed_fahrer(db_session)
    a = _seed_instruction(db_session, "ADR Regeln")
    b = _seed_instruction(db_session, "Ladungssicherung", version="2.0")

    items = json.dumps(
        [
            {"id_instruction": a.id, "viewed": True},
            {"id_instruction": b.id, "viewed": False},
        ]
    )
    resp = admin_client.post(
        "/api/v1/driver_instructions/protocols",
        data={
            "id_fahrer": str(fahrer.id_fahrer),
            "items": items,
            "birth_date": "1990-05-01",
            "signature_base64": base64.b64encode(_png_bytes()).decode(),
        },
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["fahrer_lastname"] == "Mustermann"
    assert body["status"] == "signed"
    assert body["protocol_pdf_path"]
    assert len(body["items"]) == 2
    viewed = {i["instruction_name"]: i["viewed"] for i in body["items"]}
    assert viewed["ADR Regeln"] is True
    assert viewed["Ladungssicherung"] is False
    assert body["protocol_pdf_path"].endswith(".pdf")


def test_create_requires_all_active(admin_client, db_session, b2):
    fahrer = _seed_fahrer(db_session)
    a = _seed_instruction(db_session, "Only One Marked")
    _seed_instruction(db_session, "Missing From Form")

    resp = admin_client.post(
        "/api/v1/driver_instructions/protocols",
        data={
            "id_fahrer": str(fahrer.id_fahrer),
            "items": json.dumps([{"id_instruction": a.id, "viewed": True}]),
            "signature_base64": base64.b64encode(_png_bytes()).decode(),
        },
    )
    assert resp.status_code == 400


def test_list_and_get_protocol(admin_client, db_session, b2):
    fahrer = _seed_fahrer(db_session)
    a = _seed_instruction(db_session, "Solo")

    created = admin_client.post(
        "/api/v1/driver_instructions/protocols",
        data={
            "id_fahrer": str(fahrer.id_fahrer),
            "items": json.dumps([{"id_instruction": a.id, "viewed": True}]),
            "signature_base64": base64.b64encode(_png_bytes()).decode(),
        },
    )
    assert created.status_code == 201, created.text
    pid = created.json()["id"]

    listed = admin_client.get("/api/v1/driver_instructions/protocols")
    assert listed.status_code == 200
    assert any(p["id"] == pid for p in listed.json())

    got = admin_client.get(f"/api/v1/driver_instructions/protocols/{pid}")
    assert got.status_code == 200
    assert got.json()["id"] == pid


def test_cannot_delete_instruction_used_in_protocol(admin_client, db_session, b2):
    fahrer = _seed_fahrer(db_session)
    a = _seed_instruction(db_session, "Locked By Protocol")

    created = admin_client.post(
        "/api/v1/driver_instructions/protocols",
        data={
            "id_fahrer": str(fahrer.id_fahrer),
            "items": json.dumps([{"id_instruction": a.id, "viewed": True}]),
            "signature_base64": base64.b64encode(_png_bytes()).decode(),
        },
    )
    assert created.status_code == 201, created.text

    blocked = admin_client.delete(f"/api/v1/driver_instructions/{a.id}")
    assert blocked.status_code == 400


def test_pdf_builder_returns_pdf_bytes():
    from datetime import datetime, date
    from app.services.instruction_protocol_pdf import build_protocol_pdf

    pdf = build_protocol_pdf(
        fahrer_name="Max",
        fahrer_lastname="Test",
        birth_date=date(1990, 1, 1),
        signed_at=datetime(2026, 3, 15, 12, 0),
        items=[{"instruction_name": "Test", "version": "1", "viewed": True}],
        signature_png=_png_bytes(),
    )
    assert pdf[:4] == b"%PDF"
    assert len(pdf) > 500
