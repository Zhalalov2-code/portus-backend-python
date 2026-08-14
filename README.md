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
│   ├── services/                    # Expo Push & Redis Broadcaster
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
