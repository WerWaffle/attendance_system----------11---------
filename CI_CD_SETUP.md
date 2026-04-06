# Лабораторная 3: CI/CD через GitHub Actions

## Что уже реализовано
- CI job `ci-tests`: ставит зависимости и запускает функциональный тест `tests/test_health.py`.
- CD job `cd-artifact`: после успешного CI на `main/master` собирает и публикует артефакт проекта.

## Какие переменные вынесены в GitHub
Используй `Settings -> Secrets and variables -> Actions`.

### Variables
- `CALENDAR_API_BASE` (например: `https://calendar.kuzyak.in/api/calendar`)

### Secrets
- `DATABASE_URL` (например: `sqlite:///./server/data/attendance.db` или строка подключения к боевой БД)

## Дополнительные переменные (опционально)
- `SQLALCHEMY_ECHO` = `false`
- `SYNC_ON_STARTUP` = `false` (для CI)

## Где лежит pipeline
- `.github/workflows/ci-cd.yml`
