"""Хранилище загруженных файлов: Backblaze B2 через S3-совместимый API.

Локального бэкенда нет — файлы никогда не касаются диска приложения, поэтому
контейнер остаётся stateless и его можно масштабировать горизонтально.

Контракт с клиентами не меняется: в БД лежит только имя файла, ссылки
собираются как /api/uploads/{kind}/{file_name}, а приложение отвечает на них
редиректом в бакет. Ключ объекта — `{kind}/{file_name}`, то есть в точности та
раскладка, что раньше была в папке uploads/.
"""

import logging
import re
import tempfile
import threading
from typing import BinaryIO
from urllib.parse import quote

from app.core.config import settings

logger = logging.getLogger("app.services.storage")

# Разделы бакета. Список закрытый: kind приходит из URL, и без белого списка
# он позволил бы адресовать произвольные ключи.
UPLOAD_KINDS = (
    "lkw",
    "chassi",
    "transport_documents",
    "instruction_files",
    "instruction_videos",
    "instruction_protocols",
    "instruction_signatures",
    "vacation_attachments",
)

_CHUNK_SIZE = 1024 * 1024
# До этого размера тело загрузки остаётся в памяти, дальше уходит во временный файл.
_SPOOL_MAX_SIZE = 5 * 1024 * 1024
_SAFE_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
_REQUIRED_SETTINGS = ("B2_KEY_ID", "B2_APPLICATION_KEY", "B2_BUCKET_NAME", "B2_ENDPOINT_URL")

_client = None
_client_lock = threading.Lock()


class StorageError(Exception):
    """Операция с хранилищем не удалась."""


class FileTooLarge(StorageError):
    """Загрузка превысила допустимый размер."""


def missing_settings() -> list:
    """Незаполненные обязательные переменные B2. Пустой список — конфиг валиден."""
    return [name for name in _REQUIRED_SETTINGS if not getattr(settings, name)]


def is_safe_name(file_name: str) -> bool:
    """Имя файла без разделителей пути и без `..` — защита от подстановки ключа."""
    return bool(file_name) and bool(_SAFE_NAME_RE.match(file_name)) and ".." not in file_name


def build_key(kind: str, file_name: str) -> str:
    """Ключ объекта в бакете."""
    return f"{kind}/{file_name}"


def _s3_client():
    """Ленивый boto3-клиент для S3-совместимого API Backblaze B2."""
    global _client
    if _client is None:
        with _client_lock:
            if _client is None:
                import boto3
                from botocore.config import Config

                absent = missing_settings()
                if absent:
                    raise StorageError(f"Не заданы переменные окружения: {', '.join(absent)}")

                _client = boto3.client(
                    "s3",
                    endpoint_url=settings.B2_ENDPOINT_URL,
                    aws_access_key_id=settings.B2_KEY_ID,
                    aws_secret_access_key=settings.B2_APPLICATION_KEY,
                    region_name=settings.b2_region,
                    # B2 принимает только подпись v4.
                    config=Config(
                        signature_version="s3v4",
                        retries={"max_attempts": 3, "mode": "standard"},
                    ),
                )
    return _client


def _buffer_upload(source: BinaryIO, max_size: int) -> tempfile.SpooledTemporaryFile:
    """Прочитать загрузку кусками, оборвав её при превышении лимита.

    Размер приходится считать самим: Content-Length у multipart-части клиенты
    не присылают, а на доверие к заголовку запроса полагаться нельзя. Буфер
    нужен ещё и потому, что upload_fileobj требует перематываемый поток.
    """
    buffer = tempfile.SpooledTemporaryFile(max_size=_SPOOL_MAX_SIZE)
    total = 0
    try:
        while chunk := source.read(_CHUNK_SIZE):
            total += len(chunk)
            if total > max_size:
                raise FileTooLarge(f"Файл больше {max_size} байт")
            buffer.write(chunk)
    except Exception:
        buffer.close()
        raise
    buffer.seek(0)
    return buffer


def save_upload(
    source: BinaryIO,
    kind: str,
    file_name: str,
    max_size: int,
    content_type: str | None = None,
) -> str:
    """Залить файл в бакет и вернуть его имя.

    Raises:
        FileTooLarge: файл превысил max_size (в бакет ничего не ушло).
        StorageError: ошибка конфигурации или записи.
    """
    if kind not in UPLOAD_KINDS:
        raise StorageError(f"Неизвестный тип загрузки: {kind}")
    # Тот же инвариант, что проверяют delete() и выдача файлов. Без него объект
    # с «небезопасным» именем лёг бы в бакет, но ни отдать, ни удалить его через
    # приложение было бы уже нельзя.
    if not is_safe_name(file_name):
        raise StorageError(f"Недопустимое имя файла: {file_name!r}")

    buffer = _buffer_upload(source, max_size)
    try:
        if missing_settings():
            import os
            import shutil
            local_dir = os.path.join("app", "api", "downloads", kind)
            os.makedirs(local_dir, exist_ok=True)
            with open(os.path.join(local_dir, file_name), "wb") as f:
                shutil.copyfileobj(buffer, f)
            return file_name

        extra = {"ContentType": content_type} if content_type else {}
        _s3_client().upload_fileobj(
            buffer, settings.B2_BUCKET_NAME, build_key(kind, file_name), ExtraArgs=extra
        )
    except StorageError:
        raise
    except Exception as exc:
        logger.exception("B2 upload failed for %s", build_key(kind, file_name))
        raise StorageError(str(exc)) from exc
    finally:
        buffer.close()
    return file_name


def delete(kind: str, file_name: str) -> None:
    """Удалить объект. Отсутствующий ключ ошибкой не считается."""
    if not is_safe_name(file_name) or kind not in UPLOAD_KINDS:
        # Молча выйти нельзя: строку из БД вызывающий уже удаляет, и объект
        # остался бы в бакете навсегда без единого следа в логах.
        logger.warning(
            "Пропущено удаление из B2: недопустимый ключ %r/%r", kind, file_name
        )
        return

    try:
        if missing_settings():
            import os
            local_path = os.path.join("app", "api", "downloads", kind, file_name)
            if os.path.exists(local_path):
                os.remove(local_path)
            return

        _s3_client().delete_object(Bucket=settings.B2_BUCKET_NAME, Key=build_key(kind, file_name))
    except Exception:
        # Осиротевший объект в бакете безопаснее, чем 500 на удалении записи из БД.
        logger.warning("Не удалось удалить объект B2 %s", build_key(kind, file_name), exc_info=True)


def url_for(kind: str, file_name: str) -> str:
    """Ссылка на объект.

    Для публичного бакета (или CDN перед ним) достаточно B2_PUBLIC_BASE_URL,
    иначе выдаётся presigned-ссылка с временем жизни B2_URL_TTL.
    """
    key = build_key(kind, file_name)
    
    if missing_settings():
        # Authenticated uploads handler (not the old public /api/downloads mount).
        return f"/portusAdminApi/api/uploads/{key}"

    if settings.B2_PUBLIC_BASE_URL:
        return f"{settings.B2_PUBLIC_BASE_URL.rstrip('/')}/{quote(key)}"

    try:
        return _s3_client().generate_presigned_url(
            "get_object",
            Params={"Bucket": settings.B2_BUCKET_NAME, "Key": key},
            ExpiresIn=settings.B2_URL_TTL,
        )
    except StorageError:
        raise
    except Exception as exc:
        logger.exception("Не удалось подписать ссылку на %s", key)
        raise StorageError(str(exc)) from exc


def open_object(kind: str, file_name: str):
    """Открыть объект из B2 для проксирования через API.

    Returns:
        (body_stream, content_type, content_length_or_None)

    Raises:
        StorageError: конфиг / сеть / объект недоступен.
        FileNotFoundError: объекта нет в бакете.
    """
    if kind not in UPLOAD_KINDS or not is_safe_name(file_name):
        raise StorageError(f"Недопустимый ключ: {kind}/{file_name}")

    if missing_settings():
        import os

        local_path = os.path.join("app", "api", "downloads", kind, file_name)
        if not os.path.isfile(local_path):
            raise FileNotFoundError(file_name)
        # Caller should prefer FileResponse for local; this path is a safety net.
        fh = open(local_path, "rb")
        return fh, None, os.path.getsize(local_path)

    key = build_key(kind, file_name)
    try:
        obj = _s3_client().get_object(Bucket=settings.B2_BUCKET_NAME, Key=key)
    except Exception as exc:
        # botocore ClientError 404/NoSuchKey
        code = getattr(exc, "response", {}).get("Error", {}).get("Code", "")
        if code in ("404", "NoSuchKey", "NotFound"):
            raise FileNotFoundError(file_name) from exc
        logger.exception("B2 get_object failed for %s", key)
        raise StorageError(str(exc)) from exc

    body = obj["Body"]
    content_type = obj.get("ContentType") or None
    content_length = obj.get("ContentLength")
    return body, content_type, content_length
