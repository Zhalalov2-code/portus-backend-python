import io

import pytest


def _pdf_bytes(name: str = "a.pdf") -> tuple[str, io.BytesIO, str]:
    # Minimal valid-enough payload for upload (content-type checked, not PDF parse)
    return (name, io.BytesIO(b"%PDF-1.4 fake"), "application/pdf")


def _video_bytes(name: str = "a.mp4") -> tuple[str, io.BytesIO, str]:
    return (name, io.BytesIO(b"\x00\x00\x00\x18ftypmp42"), "video/mp4")


def test_create_with_multiple_pdfs_and_videos(admin_client, b2):
    files = [
        ("pdf_files", _pdf_bytes("one.pdf")),
        ("pdf_files", _pdf_bytes("two.pdf")),
        ("video_files", _video_bytes("v1.mp4")),
        ("video_files", _video_bytes("v2.mp4")),
    ]
    data = {
        "name_instruction": "Multi Part Guide",
        "version": "1.0",
        "is_active": "true",
        "pdf_filenames": ["Part 1", "Part 2"],
        "video_filenames": ["Clip A", "Clip B"],
    }
    resp = admin_client.post("/api/v1/driver_instructions", data=data, files=files)
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["name_instruction"] == "Multi Part Guide"
    assert len(body["files"]) == 4
    pdfs = [f for f in body["files"] if f["kind"] == "pdf"]
    videos = [f for f in body["files"] if f["kind"] == "video"]
    assert len(pdfs) == 2
    assert len(videos) == 2
    assert pdfs[0]["filename"] == "Part 1"
    assert videos[1]["filename"] == "Clip B"
    # Legacy = first of each kind
    assert body["pdf_filename"] == "Part 1"
    assert body["video_filename"] == "Clip A"
    assert body["pdf_path"]
    assert body["video_path"]


def test_create_legacy_single_pdf(admin_client, b2):
    files = [("pdf_file", _pdf_bytes("legacy.pdf"))]
    data = {
        "name_instruction": "Legacy Single",
        "version": "2.0",
        "pdf_filename": "Shown Name.pdf",
    }
    resp = admin_client.post("/api/v1/driver_instructions", data=data, files=files)
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert len(body["files"]) == 1
    assert body["files"][0]["kind"] == "pdf"
    assert body["pdf_filename"] == "Shown Name.pdf"


def test_create_requires_pdf(admin_client, b2):
    files = [("video_files", _video_bytes())]
    data = {"name_instruction": "No PDF", "version": "1"}
    resp = admin_client.post("/api/v1/driver_instructions", data=data, files=files)
    assert resp.status_code == 400


def test_add_and_delete_file(admin_client, b2):
    create = admin_client.post(
        "/api/v1/driver_instructions",
        data={"name_instruction": "Editable", "version": "1"},
        files=[("pdf_files", _pdf_bytes("base.pdf"))],
    )
    assert create.status_code == 201, create.text
    inst = create.json()
    inst_id = inst["id"]
    first_pdf_id = inst["files"][0]["id"]

    add = admin_client.post(
        f"/api/v1/driver_instructions/{inst_id}/files",
        data={"pdf_filenames": ["Extra.pdf"]},
        files=[("pdf_files", _pdf_bytes("extra.pdf")), ("video_files", _video_bytes())],
    )
    assert add.status_code == 200, add.text
    body = add.json()
    assert len([f for f in body["files"] if f["kind"] == "pdf"]) == 2
    assert len([f for f in body["files"] if f["kind"] == "video"]) == 1
    extra_pdf = next(f for f in body["files"] if f["filename"] == "Extra.pdf")

    # Cannot delete last remaining... first delete one pdf ok
    delete_extra = admin_client.delete(
        f"/api/v1/driver_instructions/{inst_id}/files/{extra_pdf['id']}"
    )
    assert delete_extra.status_code == 200, delete_extra.text
    assert len([f for f in delete_extra.json()["files"] if f["kind"] == "pdf"]) == 1

    # Last PDF blocked
    blocked = admin_client.delete(
        f"/api/v1/driver_instructions/{inst_id}/files/{first_pdf_id}"
    )
    assert blocked.status_code == 400


def test_patch_metadata_and_add_files(admin_client, b2):
    create = admin_client.post(
        "/api/v1/driver_instructions",
        data={"name_instruction": "Patchable", "version": "1"},
        files=[("pdf_files", _pdf_bytes("base.pdf"))],
    )
    assert create.status_code == 201, create.text
    inst_id = create.json()["id"]

    patch = admin_client.patch(
        f"/api/v1/driver_instructions/{inst_id}",
        data={
            "name_instruction": "Patched Name",
            "version": "2.1",
            "is_active": "false",
            "pdf_filenames": ["Extra.pdf"],
        },
        files=[("pdf_files", _pdf_bytes("extra.pdf"))],
    )
    assert patch.status_code == 200, patch.text
    body = patch.json()
    assert body["name_instruction"] == "Patched Name"
    assert body["version"] == "2.1"
    assert body["is_active"] is False
    assert len([f for f in body["files"] if f["kind"] == "pdf"]) == 2


def test_duplicate_name_rejected(admin_client, b2):
    first = admin_client.post(
        "/api/v1/driver_instructions",
        data={"name_instruction": "Unique Name", "version": "1"},
        files=[("pdf_files", _pdf_bytes())],
    )
    assert first.status_code == 201
    second = admin_client.post(
        "/api/v1/driver_instructions",
        data={"name_instruction": "Unique Name", "version": "2"},
        files=[("pdf_files", _pdf_bytes())],
    )
    assert second.status_code == 400


def test_driver_sees_only_active_instructions(client, admin_client, db_session, b2):
    from app.core.security import get_password_hash, issue_token
    from app.models.fahrer import Fahrer

    active = admin_client.post(
        "/api/v1/driver_instructions",
        data={"name_instruction": "Active Guide", "version": "1"},
        files=[("pdf_files", _pdf_bytes())],
    )
    inactive = admin_client.post(
        "/api/v1/driver_instructions",
        data={"name_instruction": "Old Guide", "version": "1", "is_active": "false"},
        files=[("pdf_files", _pdf_bytes())],
    )
    assert active.status_code == 201 and inactive.status_code == 201
    active_id = active.json()["id"]
    inactive_id = inactive.json()["id"]

    fahrer = Fahrer(
        driver_uid="123456",
        password=get_password_hash("pass"),
        name="Driver",
        lastname="One",
        lkw="",
        chassi="",
    )
    db_session.add(fahrer)
    db_session.commit()
    token = issue_token(db_session, subject_type="fahrer", subject_id=fahrer.id_fahrer)
    headers = {"Authorization": f"Bearer {token}"}

    resp = client.get("/api/v1/driver_instructions", headers=headers)
    assert resp.status_code == 200
    ids = [i["id"] for i in resp.json()]
    assert active_id in ids
    assert inactive_id not in ids

    assert client.get(f"/api/v1/driver_instructions/{active_id}", headers=headers).status_code == 200
    assert client.get(f"/api/v1/driver_instructions/{inactive_id}", headers=headers).status_code == 404


def test_get_one_and_delete_instruction(admin_client, b2):
    create = admin_client.post(
        "/api/v1/driver_instructions",
        data={"name_instruction": "To Delete", "version": "1"},
        files=[
            ("pdf_files", _pdf_bytes("a.pdf")),
            ("video_files", _video_bytes("a.mp4")),
        ],
    )
    assert create.status_code == 201, create.text
    inst_id = create.json()["id"]

    got = admin_client.get(f"/api/v1/driver_instructions/{inst_id}")
    assert got.status_code == 200
    assert len(got.json()["files"]) == 2

    deleted = admin_client.delete(f"/api/v1/driver_instructions/{inst_id}")
    assert deleted.status_code == 200
    assert admin_client.get(f"/api/v1/driver_instructions/{inst_id}").status_code == 404
    # Storage deletes recorded
    assert len(b2.deleted) >= 2
