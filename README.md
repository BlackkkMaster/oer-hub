# OER Hub — Кафедральный репозиторий образовательных ресурсов

Платформа для централизованного хранения, версионирования и публикации учебных материалов кафедры с интеграцией локального Git-сервера (Gitea).

## Возможности

- Каталог курсов с фильтрацией по семестрам, дисциплинам и сортировкой.
- Полнотекстовый поиск по курсам и учебным материалам (`/catalog/search/`).
- Ролевая модель доступа (`student`, `teacher`, `admin`): редактирование курсов, загрузка материалов и выпуск релизов доступны только владельцу курса или администратору.
- Интеграция с Gitea REST API: автоматическое создание репозиториев в организации кафедры, управление правами доступа, загрузка файлов через веб-интерфейс, выпуск релизов и скачивание ZIP-архивов.
- Приём вебхуков от Gitea (`/gitea/webhook/`) с проверкой HMAC-подписи и периодическая сверка командой `sync_gitea`.
- Адаптивный интерфейс на локальном Bootstrap 5.

## Быстрый запуск

### 1. Настройка переменных окружения

```bash
cp .env.example .env
```

При необходимости укажите `GITEA_ADMIN_USERNAME`, `GITEA_ADMIN_PASSWORD` / `GITEA_ADMIN_TOKEN` и `GITEA_WEBHOOK_SECRET`.

### 2. Запуск через Docker Compose

#### Секция разработки (dev: SQLite + hot-reload + DjDT + Gitea + Redis):
```bash
docker compose --profile dev up --build
```

#### Продакшн секция (prod: PostgreSQL + Gunicorn + Gitea + Redis):
```bash
docker compose --profile prod up --build
```

### 3. Локальный запуск через `uv`

```bash
uv sync --all-groups
cd oer_hub
uv run python manage.py migrate
uv run python manage.py init_superuser
uv run python manage.py seed_pilot
uv run python manage.py runserver
```

## Полезные команды

- `uv run python manage.py init_superuser` — создание администратора из `.env`.
- `uv run python manage.py seed_pilot` — наполнение 2 пилотными курсами кафедры (повторный запуск безопасен).
- `uv run python manage.py sync_gitea` — сверка курсов и релизов с Gitea API.

## Линтинг и тесты

```bash
uv run ruff check .
uv run ruff format --check .
cd oer_hub && uv run python manage.py makemigrations --check --dry-run
cd oer_hub && uv run python manage.py test
```
