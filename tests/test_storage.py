import io

import pytest

from app.core.config import settings
from app.services import storage


def test_safe_name_rejects_traversal():
    assert storage.is_safe_name("abc123.jpg")
    assert not storage.is_safe_name("../../etc/passwd")
    assert not storage.is_safe_name("sub/dir.jpg")
    assert not storage.is_safe_name("")


def test_key_layout():
    # Раскладка ключей повторяет старую папку uploads/, чтобы уже залитые в
    # бакет файлы резолвились по тем же именам, что лежат в БД.
    assert storage.build_key("lkw", "a.jpg") == "lkw/a.jpg"
    assert storage.build_key("transport_documents", "doc_1.pdf") == "transport_documents/doc_1.pdf"


def test_missing_settings_reports_empty_vars(monkeypatch):
    monkeypatch.setattr(settings, "B2_BUCKET_NAME", "")
    assert storage.missing_settings() == ["B2_BUCKET_NAME"]


def test_missing_settings_empty_when_configured():
    assert storage.missing_settings() == []


def test_save_upload_rejects_oversized_file(b2):
    with pytest.raises(storage.FileTooLarge):
        storage.save_upload(io.BytesIO(b"x" * 100), "lkw", "big.jpg", max_size=10)
    # Оборванная загрузка не должна оставлять объект в бакете.
    assert b2.objects == {}


def test_save_upload_rejects_unsafe_name(b2):
    # Тот же инвариант, что у delete() и у выдачи: иначе объект попал бы в бакет,
    # но приложение не смогло бы его ни отдать, ни удалить.
    with pytest.raises(storage.StorageError):
        storage.save_upload(io.BytesIO(b"x"), "lkw", "../evil.jpg", max_size=1024)
    assert b2.objects == {}


def test_delete_logs_when_key_is_skipped(b2, caplog):
    # Строку из БД вызывающий уже удалил — молчаливый пропуск оставил бы объект
    # в бакете без следа в логах.
    with caplog.at_level("WARNING"):
        storage.delete("transport_documents", "../secret")
    assert "Пропущено удаление" in caplog.text


def test_save_upload_rejects_unknown_kind(b2):
    with pytest.raises(storage.StorageError):
        storage.save_upload(io.BytesIO(b"x"), "secrets", "a.jpg", max_size=1024)
    assert b2.objects == {}


def test_save_upload_puts_object_in_bucket(b2):
    storage.save_upload(
        io.BytesIO(b"hello"), "transport_documents", "doc_1.pdf", max_size=1024, content_type="application/pdf"
    )
    body, extra = b2.objects[("portus-test", "transport_documents/doc_1.pdf")]
    assert body == b"hello"
    assert extra["ContentType"] == "application/pdf"


def test_save_upload_handles_large_file_via_spool(b2):
    # Больше _SPOOL_MAX_SIZE — буфер перетекает во временный файл, содержимое
    # при этом должно доехать целиком.
    payload = b"y" * (storage._SPOOL_MAX_SIZE + 1024)
    storage.save_upload(io.BytesIO(payload), "lkw", "big.jpg", max_size=len(payload))
    body, _ = b2.objects[("portus-test", "lkw/big.jpg")]
    assert body == payload


def test_delete_removes_object(b2):
    storage.save_upload(io.BytesIO(b"x"), "transport_documents", "doc_1.pdf", max_size=1024)
    storage.delete("transport_documents", "doc_1.pdf")
    assert b2.deleted == [("portus-test", "transport_documents/doc_1.pdf")]
    assert b2.objects == {}


def test_delete_ignores_unsafe_name(b2):
    storage.delete("transport_documents", "../secret")
    assert b2.deleted == []


def test_url_is_presigned_for_private_bucket(b2):
    url = storage.url_for("lkw", "a.jpg")
    assert url.startswith("https://s3.test.backblazeb2.com/portus-test/lkw/a.jpg?X-Amz-Signature=")


def test_url_uses_public_base_when_configured(b2, monkeypatch):
    monkeypatch.setattr(settings, "B2_PUBLIC_BASE_URL", "https://cdn.example.com/bucket/")
    assert storage.url_for("lkw", "a.jpg") == "https://cdn.example.com/bucket/lkw/a.jpg"


def test_region_derived_from_endpoint(monkeypatch):
    monkeypatch.setattr(settings, "B2_REGION", "")
    monkeypatch.setattr(settings, "B2_ENDPOINT_URL", "https://s3.eu-central-003.backblazeb2.com")
    assert settings.b2_region == "eu-central-003"


class TestServeUploads:
    """Историческая ссылка /api/uploads/{kind}/{name} должна вести в бакет."""

    def test_redirects_to_bucket(self, admin_client, b2):
        response = admin_client.get("/api/uploads/lkw/remote.jpg", follow_redirects=False)
        assert response.status_code == 307
        assert "portus-test/lkw/remote.jpg" in response.headers["location"]

    def test_v1_prefix_also_works(self, admin_client, b2):
        response = admin_client.get("/api/v1/uploads/lkw/remote.jpg", follow_redirects=False)
        assert response.status_code == 307

    def test_rejects_path_traversal(self, admin_client, b2):
        response = admin_client.get("/api/uploads/lkw/..%2F..%2Fetc%2Fpasswd")
        assert response.status_code == 404

    def test_rejects_unknown_kind(self, admin_client, b2):
        response = admin_client.get("/api/uploads/secrets/x.jpg")
        assert response.status_code == 404


class TestServeUploadsAuth:
    """Бакет приватный, значит роут — единственный источник рабочих ссылок."""

    def test_anonymous_is_rejected(self, client, b2):
        # Без токена сервер не должен даже подписывать ссылку.
        response = client.get("/api/uploads/lkw/secret.jpg", follow_redirects=False)
        assert response.status_code == 401

    def test_query_token_is_accepted(self, client, db_session, admin_user, b2):
        # `<img src>` не умеет слать заголовок Authorization — только так
        # админка может показывать вложения.
        from app.core.security import issue_token

        token = issue_token(db_session, subject_type="user", subject_id=admin_user.id)
        response = client.get(f"/api/uploads/lkw/a.jpg?token={token}", follow_redirects=False)
        assert response.status_code == 307

    def test_header_token_is_accepted(self, admin_client, b2):
        response = admin_client.get("/api/uploads/lkw/a.jpg", follow_redirects=False)
        assert response.status_code == 307

    def test_invalid_token_is_rejected(self, client, b2):
        response = client.get("/api/uploads/lkw/a.jpg?token=deadbeef", follow_redirects=False)
        assert response.status_code == 401

    def test_can_be_disabled_during_client_rollout(self, client, b2, monkeypatch):
        from app.core.config import settings as cfg

        monkeypatch.setattr(cfg, "UPLOADS_REQUIRE_AUTH", False)
        response = client.get("/api/uploads/lkw/a.jpg", follow_redirects=False)
        assert response.status_code == 307


class TestUploadEndpoints:
    """Загрузка через API должна укладывать объект в бакет, а в БД — только имя."""

    def _make_message(self, db_session):
        from app.models.vehicle_message import MessageLkw

        message = MessageLkw(id_lkw=1, type_sender="user", text="hi")
        db_session.add(message)
        db_session.commit()
        db_session.refresh(message)
        return message

    def test_lkw_attachment_goes_to_bucket(self, admin_client, db_session, b2):
        message = self._make_message(db_session)

        response = admin_client.post(
            f"/api/v1/files/upload/lkw/{message.id_message}",
            files={"file": ("photo.jpg", b"jpegdata", "image/jpeg")},
        )

        assert response.status_code == 201
        stored_name = response.json()["file_name"]
        # В БД — только имя, без пути и без хоста бакета.
        assert "/" not in stored_name and stored_name.endswith(".jpg")
        body, extra = b2.objects[("portus-test", f"lkw/{stored_name}")]
        assert body == b"jpegdata"
        assert extra["ContentType"] == "image/jpeg"

    def test_rejects_disallowed_extension(self, admin_client, db_session, b2):
        message = self._make_message(db_session)

        response = admin_client.post(
            f"/api/v1/files/upload/lkw/{message.id_message}",
            files={"file": ("virus.exe", b"MZ", "application/octet-stream")},
        )

        assert response.status_code == 400
        assert b2.objects == {}
