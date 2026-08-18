"""Проверка хранилища Backblaze B2: конфиг, права, заливка, ссылка, удаление.

Запуск из корня проекта:

    PYTHONPATH=. python scripts/check_b2.py

Скрипт заливает во временный ключ маленький PNG и удаляет его за собой,
поэтому его безопасно гонять и на боевом бакете.
"""

import io
import os
import sys
import uuid

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import httpx  # noqa: E402

from app.core.config import settings  # noqa: E402
from app.services import storage  # noqa: E402

GREEN, RED, YELLOW, RESET = "\033[32m", "\033[31m", "\033[33m", "\033[0m"
ok = lambda m: print(f"  {GREEN}OK{RESET}   {m}")
bad = lambda m: print(f"  {RED}FAIL{RESET} {m}")
warn = lambda m: print(f"  {YELLOW}~{RESET}    {m}")

# 1x1 PNG
PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
    "0000000a49444154789c6360000002000100ffff03000006000557 0bd4c2"
    "0000000049454e44ae426082".replace(" ", "")
)

fails = []


def step(n, title):
    print(f"\n[{n}] {title}")


step(1, "Конфигурация")
absent = storage.missing_settings()
if absent:
    bad(f"не заданы переменные: {', '.join(absent)}")
    sys.exit(1)
ok(f"бакет={settings.B2_BUCKET_NAME}  регион={settings.b2_region}")

# Формат ключей проверяем до сети: B2 на кривой ключ отвечает невнятно
# ("Malformed Access Key Id" / оборванное соединение), и без этой подсказки
# легко уйти искать проблему в правах или в сети.
if len(settings.B2_KEY_ID) != 25:
    bad(f"B2_KEY_ID: длина {len(settings.B2_KEY_ID)}, ожидается 25 символов")
    if len(settings.B2_KEY_ID) == 12:
        # Частая ловушка: мастер-ключ выглядит как рабочий, но S3-совместимый
        # API его не принимает — только «родной» B2 API.
        print("       12 символов = keyID мастер-ключа (он же Account ID). "
              "Мастер-ключ НЕ работает с S3-совместимым API.")
        print("       Нужен обычный ключ: Application Keys -> Add a New Application Key.")
    fails.append("keyID")
else:
    ok("формат B2_KEY_ID похож на настоящий keyID")

if len(settings.B2_APPLICATION_KEY) != 31 or not settings.B2_APPLICATION_KEY.startswith("K"):
    bad(f"B2_APPLICATION_KEY: длина {len(settings.B2_APPLICATION_KEY)}, ожидается 31 символ "
        "с началом 'K00…' — показывается один раз при создании ключа")
    fails.append("applicationKey")
else:
    ok("формат B2_APPLICATION_KEY похож на настоящий applicationKey")

if settings.B2_PUBLIC_BASE_URL:
    ok("режим ссылок: ПУБЛИЧНЫЙ (B2_PUBLIC_BASE_URL задан)")
else:
    ok("режим ссылок: presigned (бакет приватный)")

if fails:
    print(f"\n{RED}Ключи заведомо некорректны — дальше идти смысла нет.{RESET}")
    print("Backblaze -> Application Keys -> Add a New Application Key, скопируйте "
          "keyID и applicationKey в .env.\n")
    sys.exit(1)

step(2, "Права уровня бакета")
client = storage._s3_client()
try:
    client.head_bucket(Bucket=settings.B2_BUCKET_NAME)
    ok("бакет доступен")
except Exception as e:
    # Ключ, ограниченный одним бакетом, не имеет прав уровня аккаунта.
    warn(f"head_bucket недоступен ({str(e)[:70]}) — обычно это scoped-ключ, не ошибка")

step(3, "Содержимое бакета")
try:
    resp = client.list_objects_v2(Bucket=settings.B2_BUCKET_NAME, MaxKeys=1000)
    keys = [o["Key"] for o in resp.get("Contents", [])]
    if not keys:
        print("       (бакет пуст)")
    for kind in storage.UPLOAD_KINDS:
        n = len([k for k in keys if k.startswith(kind + "/")])
        print(f"       {kind}/ — {n} файл(ов)")
except Exception as e:
    warn(f"list недоступен ({str(e)[:70]}) — ключу не выдано listFiles")

step(4, "Заливка")
name = f"selftest_{uuid.uuid4().hex}.png"
try:
    storage.save_upload(io.BytesIO(PNG), "lkw", name, 15 * 1024 * 1024, content_type="image/png")
    ok(f"загружен ключ lkw/{name}")
except Exception as e:
    bad(f"{type(e).__name__}: {str(e)[:200]}")
    sys.exit(1)

step(5, "Скачивание по ссылке, которую отдаёт приложение")
url = storage.url_for("lkw", name)
print(f"       {url[:100]}{'…' if len(url) > 100 else ''}")
try:
    r = httpx.get(url, follow_redirects=True, timeout=30)
    if r.status_code == 200 and r.content == PNG:
        ok(f"HTTP 200, содержимое совпало, Content-Type={r.headers.get('content-type')}")
    else:
        bad(f"HTTP {r.status_code}, получено {len(r.content)} байт вместо {len(PNG)}")
        if settings.B2_PUBLIC_BASE_URL:
            print("       B2_PUBLIC_BASE_URL задан — проверьте, что бакет действительно "
                  "Public и хост вида https://f003.backblazeb2.com/file/<bucket>")
        fails.append("download")
except Exception as e:
    bad(f"{type(e).__name__}: {str(e)[:150]}")
    fails.append("download")

step(6, "Удаление")
storage.delete("lkw", name)
try:
    client.head_object(Bucket=settings.B2_BUCKET_NAME, Key=f"lkw/{name}")
    bad("объект остался в бакете")
    fails.append("delete")
except Exception:
    ok("объект удалён")

print("\n" + "=" * 60)
print(f"{RED}ЕСТЬ ПРОБЛЕМЫ: {', '.join(fails)}{RESET}" if fails else f"{GREEN}ХРАНИЛИЩЕ РАБОТАЕТ{RESET}")
print("=" * 60 + "\n")
sys.exit(1 if fails else 0)
