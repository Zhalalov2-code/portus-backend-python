# Server Portus (Backend)

REST API для экосистемы **Portus Logistics GmbH**: дашборд офиса и мобильное приложение водителей. Управляет бизнес-логикой, MySQL, аутентификацией, файлами (B2) и real-time через Redis + WebSocket.

Партнёрский фронтенд: `New-Portus-Dasboard` (React).

---

## Стек

| Область | Технологии |
|---------|------------|
| Framework | FastAPI 0.141, Uvicorn, Python 3.11 |
| ORM / БД | SQLAlchemy 2 + MySQL 8 (PyMySQL), БД `portusapp1` |
| Валидация | Pydantic v2 / pydantic-settings |
| Auth | bcrypt + **opaque Bearer-токены** в таблице `auth_tokens` (не JWT) |
| Real-time | Redis Pub/Sub + WebSocket (`/ws`, `/realtime`) |
| Файлы | Backblaze B2 (S3 API / boto3); локальный fallback без B2 |
| Jobs | APScheduler (дедлайны задач, TÜV, cleanup) |
| Push | Expo Push API (водители) |
| Тесты | pytest, pytest-asyncio |

---

## Запуск

### Локально

```bash
pip install -r requirements.txt

# Скопируйте .env.example → .env и заполните БД / Redis / B2
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

### Docker Compose

Сервисы: `web` (API :8000), `db` (MySQL 8), `redis`, `phpmyadmin` (:8889).

```bash
# Нужна внешняя сеть proxy (см. docker-compose.yml):
# docker network create school_proxy_network

docker compose up -d --build
```

В `.env` для Compose также нужен `DB_ROOT_PASS` (не в `.env.example`).

### Документация API

После старта:

- Swagger: `/portusAdminApi/docs`
- ReDoc: `/portusAdminApi/redoc`
- OpenAPI: `/portusAdminApi/openapi.json`
- Health: `/portusAdminApi/health` (проверяет `SELECT 1`)

---

## Префиксы URL

`PROJECT_PREFIX = /portusAdminApi`

Роутер смонтирован **дважды** (оба варианта нужны клиентам):

| Mount | Кто использует |
|-------|----------------|
| `/portusAdminApi/api/v1/...` | Dev-дашборд / mobile DEV_API |
| `/portusAdminApi/...` | Prod (reverse proxy без `/api/v1` на хосте) |

Загрузки файлов:

- `/portusAdminApi/api/v1/uploads/{kind}/{filename}`
- `/portusAdminApi/api/uploads/{kind}/{filename}`

→ редирект на B2 (или локальный файл в dev).

---

## Переменные окружения (`.env.example`)

| Группа | Переменные |
|--------|------------|
| App | `APP_NAME`, `APP_ENV`, `DEBUG` |
| MySQL | `DB_HOST`, `DB_PORT`, `DB_USER`, `DB_PASS`, `DB_NAME` |
| Redis | `REDIS_HOST`, `REDIS_PORT` |
| CORS | `ALLOWED_ORIGINS` (CSV); опционально `ALLOWED_ORIGIN` |
| Токены | `USER_INACTIVITY_TTL` (сек, default 4h, sliding), `DRIVER_TOKEN_TTL` (default 7d) |
| B2 | `B2_KEY_ID`, `B2_APPLICATION_KEY`, `B2_BUCKET_NAME`, `B2_ENDPOINT_URL`, `B2_REGION`, `B2_PUBLIC_BASE_URL`, `B2_URL_TTL` |
| Файлы | `UPLOADS_REQUIRE_AUTH` |
| Legacy | `ALLOW_PLAINTEXT_LOGIN` (миграция plaintext → bcrypt) |

Compose additionally: `DB_ROOT_PASS`.

---

## Аутентификация и роли

### Токены

1. Login (staff или fahrer) → opaque hex-токен (64 символа).
2. В БД хранится **SHA-256** хеш в `auth_tokens` (`subject_type`: `user` | `fahrer`).
3. Клиент шлёт `Authorization: Bearer <token>`.
4. Для WebSocket и скачивания файлов допускается `?token=`.
5. Staff: sliding inactivity TTL; driver: фиксированный TTL.

Пароли: bcrypt; совместимость с PHP `$2y$`.

### Роли и модули

| Роль | Права (кратко) |
|------|----------------|
| `admin`, `owner` | Полный доступ (`is_admin`), обход module grants |
| `teamleiter` / `department_head` | Precheck отпусков отдела |
| `mitarbeiter` | Обычный сотрудник |
| `pruefer` | Техконтроль (на фронте ограничен маршрутами) |

Гранты модулей в `user_module_access`: `fahrzeuge`, `betrieb`, `aufgaben`, `lager`, `dispo`.  
Зависимость: `require_module(...)` в `app/core/security.py`.

---

## API-модули

Базовый путь ниже — относительно одного из mount-префиксов.

| Router | Prefix | Назначение |
|--------|--------|------------|
| `auth` | — | Login user/fahrer, logout, `/auth/me` |
| `users` | — | CRUD пользователей, модули, пароль |
| `fahrer` | — | CRUD водителей, push token, пароль |
| `lkw` / `chassi` | — | Парк |
| `tasks` | — | Задачи, комментарии, чек-листы |
| `dispo` | — | Заказы (`require_module("dispo")`), фильтр `tab=active\|completed\|archived` |
| `notifications` | — | Инбокс, read / clear |
| `inventory` | `/inventory` | Склад (`lager`): items, receive/consume/adjust, transactions |
| `clothing` | `/clothing` | Спецодежда (`lager`): receive/issue/return/adjust |
| `vacations` | `/vacations` | Отпуска сотрудников, holidays, summary, attachments, status chain |
| `driver_vacation` | `/driver-vacations` | Отпуска водителей: teamlead → boss |
| `files` | — | Upload / list файлов LKW/Chassi |
| `references` | `/references` | `kunden`, `dienstleistungen`, `departments`, `detach_locations` |
| `inspections` | `/inspections` | Документы ТС (`documents` / `transport_documents`) |
| `vehicle_messages` | `/messages` | Чат по LKW/Chassi |
| `vehicle_history` | `/vehicle-history` | История назначений |
| `driver_instructions` | `/driver_instructions` | Инструкции для водителей |
| `websockets` | `/ws`, `/realtime` | Real-time |

Подробные схемы — в OpenAPI (`/portusAdminApi/docs`).

---

## Структура проекта

```
app/
├── main.py                 # FastAPI app, lifespan, dual mounts, health
├── api/v1/
│   ├── router.py           # Сборка роутеров
│   └── endpoints/          # HTTP + WS хендлеры
├── core/                   # config, database (safe_commit), security, cors, holidays
├── models/                 # SQLAlchemy
├── schemas/                # Pydantic
├── services/               # redis_broadcaster, storage (B2), notifier, expo_push
└── worker/                 # scheduler + jobs
migrations/                 # SQL-скрипты (не Alembic) + recalc_vacation_days.py
tests/                      # pytest
docker-compose.yml
Dockerfile
```

---

## Real-time (WebSocket)

1. Подключение: `/portusAdminApi/ws` или `/realtime` (+ dual `/api/v1` mount) с `?token=`.
2. Staff (`user`) получает все каналы (dashboard).
3. Driver — только `driver_vacation` и каналы назначенных `lkw-{id}` / `chassi-{id}`.
4. Мутации публикуют события через `redis_broadcaster` (локальный fan-out + Redis mirror).
5. Клиент может слать `{"type":"ping"}` → `pong`.

---

## Фоновые задачи (APScheduler)

| Job | Расписание | Назначение |
|-----|------------|------------|
| `check_task_deadlines` | каждые 15 мин | Уведомления о приближающихся / просроченных задачах |
| `check_tuv_reminders` | ежедневно 07:00 | Expo-напоминания TÜV/SP водителям |
| `cleanup_tokens` | каждый час | Истёкшие токены + старые reg attempts |
| `cleanup_old_vacations` | ежедневно 03:00 | Hard-delete офисных отпусков старше 2 лет |

---

## Ключевые фичи

### Склад и спецодежда

- **Inventory** (`/inventory`): категории, единицы, items; receive / consume / adjust; soft-deactivate; undo транзакций (admin).
- **Clothing** (`/clothing`): учёт по типу/размеру; receive / issue(to fahrer) / return / adjust. Миграция: `migrations/2026_create_clothing.sql`.

### Отпуска сотрудников

- Цепочка: `pending` → `hr_approved` (teamleiter/department_head) → `approved` (owner/admin); также `rejected` / `cancelled`.
- Рабочие дни + праздники HH (`app/core/holidays.py`), half-days, лимит одновременных отсутствий по отделу, AU-вложения в B2, entitlements / carryover.
- Сводные SQL: `migrations/2026_vacations_*.sql`, `2026_vacations_ALL_production.sql`.

### Отпуска водителей

- Отдельная таблица/API `/driver-vacations`.
- `pending_teamlead` → `pending_boss` → `approved` (или reject/cancel).
- Лимит пересечений (до 3 водителей в день), `/blocked-dates`.

### Dispo

- CRUD заказов с фильтром `tab` и поиском; модуль `dispo`.

### Безопасность транзакций

- Паттерн `safe_commit(db, obj)` в `app/core/database.py` с rollback при ошибках — используется в эндпоинтах и сервисах.

---

## Миграции

Каталог `migrations/` — ручные SQL (идемпотентные проверки через `information_schema` где указано) + `recalc_vacation_days.py` (`--apply` для записи).

Основные скрипты: clothing, driver_vacation, vacation approval/working days/attachments/entitlements, task checklists/history, fix empty roles.

---

## Тесты

```bash
pytest
```

Покрытие: auth, security, users, fahrer, lkw/chassi, tasks, dispo, notifications, inventory, clothing, vacation workflow, driver vacation, storage, websockets, schemas, health.

`conftest.py`: in-memory SQLite, моки Redis/B2.

---

## Замечания для разработчиков

1. Не убирайте dual mount `/api/v1` и без него — ломается один из клиентов.
2. Auth — opaque tokens в БД, не JWT (несмотря на старые формулировки).
3. Dispo `tab`: `active` | `completed` | `archived`.
4. Не задавайте одновременно `B2_PUBLIC_BASE_URL` и `UPLOADS_REQUIRE_AUTH=true` — ссылки станут вечно публичными при «защищённом» флаге (сервер логирует ошибку при старте).
5. Без настроек B2 API живёт, но upload/download файлов не работают (громкий лог при старте).
6. PUT пользователей / сущностей с полным объектом — уточняйте схемы в OpenAPI и Pydantic-моделях.
