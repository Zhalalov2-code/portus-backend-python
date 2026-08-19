# 🚀 Portus FastAPI Backend

Современный асинхронный REST API и WebSocket-сервер на **FastAPI**, разработанный взамен устаревшего монолитного PHP-бекенда (`portusApp1`).

---

## 🛠️ Технологический стек

- **Фреймворк**: FastAPI (Python 3.11+)
- **ASGI Сервер**: Uvicorn
- **ORM / База данных**: SQLAlchemy 2.0 + PyMySQL (MySQL)
- **Схемы и валидация**: Pydantic v2
- **Безопасность & Авторизация**: Passlib (Bcrypt) — полная совместимость с паролями PHP `password_hash()` + таблица `auth_tokens`
- **Real-time WebSockets**: Нативные асинхронные сокеты FastAPI + Redis Pub/Sub
- **Push-уведомления**: Expo Push API (для мобильного приложения водителей)
- **Хранилище файлов**: Backblaze B2 (S3-совместимый API, boto3) — на диск ничего не пишется

---

## 📁 Структура проекта

```
new server-portus/
├── app/
│   ├── api/
│   │   └── v1/
│   │       ├── endpoints/
│   │       │   ├── auth.py          # Логин пользователей и водителей
│   │       │   ├── users.py         # Управление сотрудниками
│   │       │   ├── fahrer.py        # Управление водителями
│   │       │   ├── lkw.py           # Управление грузовиками
│   │       │   ├── chassi.py        # Управление прицепами/шасси
│   │       │   ├── tasks.py         # Задачи и комментарии
│   │       │   ├── dispo.py         # Заказы клиентов / Диспетчеризация
│   │       │   ├── notifications.py # Уведомления и push-уведомления
│   │       │   └── websockets.py    # Асинхронный WebSocket-сервер
│   │       └── router.py            # Маршрутизатор
│   ├── core/
│   │   ├── config.py                # Конфигурация (.env)
│   │   ├── database.py              # Подключение к MySQL
│   │   ├── security.py              # Проверка паролей и токенов
│   │   └── cors.py                  # Настройка CORS
│   ├── models/                      # SQLAlchemy ORM Модели
│   ├── schemas/                     # Pydantic Валидация Схемы
│   ├── services/                    # Хранилище B2, Expo Push, Redis Broadcaster
│   └── main.py                      # Точка входа приложения
├── .env.example
├── Dockerfile
├── docker-compose.yml
└── requirements.txt
```

---

## 🚀 Быстрый запуск

### 1. Установка зависимостей (локально)

```bash
# Создание виртуального окружения
python -m venv venv

# Активация на Windows (PowerShell)
.\venv\Scripts\Activate.ps1

# Установка библиотек
pip install -r requirements.txt
```

### 2. Настройка окружения

Создайте файл `.env` на основе `.env.example`:
```bash
cp .env.example .env
```
Убедитесь, что параметры подключения к MySQL и Redis указаны верно.

### 3. Запуск dev-сервера

```bash
uvicorn app.main:app --reload --port 8000
```

После запуска:
- **Интерактивная документация Swagger UI**: `http://localhost:8000/docs`
- **ReDoc**: `http://localhost:8000/redoc`
- **Health-check проверка**: `http://localhost:8000/health`

---

## 🐳 Запуск через Docker

```bash
docker-compose up --build -d
```

---

## 📦 Хранилище файлов (Backblaze B2)

Все загрузки — вложения к сообщениям `lkw`/`chassi` и документы техники — хранятся
в бакете Backblaze B2 через его S3-совместимый API. **На диск приложения ничего не
пишется**, поэтому контейнер остаётся stateless и масштабируется горизонтально.

**Контракт с клиентами не меняется.** В БД по-прежнему лежит только имя файла,
а ссылки собираются как `/api/uploads/{lkw|chassi|documents}/{file_name}`. На такой
запрос приложение отвечает `307`-редиректом в бакет, и байты идут от Backblaze
напрямую клиенту, минуя наш трафик. Ключ объекта — `{kind}/{file_name}`.

### Настройка

1. В консоли Backblaze создайте бакет (**Private**) и Application Key с доступом к нему.
2. Заполните `.env`:

```env
B2_KEY_ID="<keyID>"
B2_APPLICATION_KEY="<applicationKey>"
B2_BUCKET_NAME="portus-uploads"
B2_ENDPOINT_URL="https://s3.eu-central-003.backblazeb2.com"   # см. Endpoint бакета
B2_URL_TTL=3600
```

Первые четыре переменные обязательны. Если какой-то нет, приложение стартует, но при
запуске пишет в лог `ERROR` и все файловые операции отдают ошибку — остальной API
при этом работает.

`B2_REGION` можно не указывать — регион берётся из хоста эндпоинта.
Для **публичного** бакета или CDN перед ним задайте `B2_PUBLIC_BASE_URL`
(например `https://f003.backblazeb2.com/file/portus-uploads`) — тогда вместо
подписанных ссылок будут выдаваться прямые, без обращения к API B2.

### Доступ к файлам

Бакет приватный, поэтому рабочую ссылку может выписать только сервер — ключ B2
клиентам не отдаётся. Роут `/api/uploads/...` требует токен (`UPLOADS_REQUIRE_AUTH`),
и принимает его двумя способами:

```
Authorization: Bearer <token>        # мобильное приложение
/api/uploads/lkw/abc.jpg?token=<token>   # админка: <img src> не умеет слать заголовок
```

Без токена — `401`, и сервер даже не подписывает ссылку. Query-вариант сделан
только для файлов: токен в строке запроса попадает в логи прокси и в `Referer`,
поэтому на обычных JSON-эндпоинтах он не принимается.

На время обновления клиентов проверку можно временно выключить —
`UPLOADS_REQUIRE_AUTH=false`.

### ⚠️ Перенос существующих файлов

Дискового фолбэка нет, поэтому старые вложения нужно залить в бакет **до** деплоя —
иначе сразу после перезапуска они начнут отдавать 404:

```bash
b2 sync ./uploads b2://portus-uploads
```

Миграция базы не требуется: ключи объектов совпадают с прежними путями внутри `uploads/`.
