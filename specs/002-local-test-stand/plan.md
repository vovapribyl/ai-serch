# План реализации: локальный тестовый стенд

**Feature:** 002-local-test-stand. **Checkout:** codex/upload-optimiz.
**Дата:** 2026-10-21. **Статус:** DRAFT / OWNER_REVIEW_PENDING.
Ветка из setup-plan JSON — контекст feature, не фактическое переключение Git.
Вход: [spec.md](spec.md), [HLD v0.2](../corpus-optimization/local-test-stand-hld.md).

## Краткое решение и план-контракт

Спецификация связывает существующие ФТ с реализацией; research обосновывает
выбор, data-model задаёт хранение, contracts — интерфейсы, tasks — порядок TDD,
quickstart — будущие проверки. Самопроверка → независимое review → утверждение
владельцем. Product code, миграции, установка и runtime в подготовку не входят.

## Технический контекст

| Область | Решение |
|---|---|
| Язык | Python3.12; HTML/CSS/ES modules без новой frontend-сборки |
| Зависимости | Существующие FastAPI, SQLAlchemy/Alembic, psycopg, Pillow, pytest; версии из pyproject/locks |
| Хранение | PostgreSQL:9 таблиц метаданных; JSONB неизменных значений; файлы под приватным root |
| Тестирование | pytest: pure core, fake ports/process/clock, HTTP contract; test DB и браузер отдельно |
| Платформа | Mac владельца,127.0.0.1, одно активное задание, без очереди и внешних сервисов |
| Производительность | SLA отсутствует; source20MiB, decoded 2359296 pixels, областей 10, solver 16384; частям каталога 40MiB |
| Scope | UC-012–015,28 FR,11 существующих маршрутов,14 рейтингов |
| Runtime | Полный проверенный execution package обязателен; без него запуск запрещён. Нет новых RSS/MPS/deadline defaults |

## Проверка принципов до и после design

- Конституция Spec Kit — шаблон; ратификация не заявлена. Применены утверждённые
  AGENTS/governance/development-method, без их изменения.
- Канонические 28 FR остаются в исходных ФТ; spec содержит ссылки и навигацию.
- Ядро определяет правила, порты принадлежат приложению; HTTP/SQL/OS/ML снаружи.
- Проверяемая логика: RED→GREEN→REFACTOR; ошибки импорта не считаются RED.
- Правила доступа, ceilings и границы данных сохранены.
- Approval исходного DRAFT-пакета/HLD и этого плана ещё ожидается. Код допускается
  только после утверждения; test DB, native/process и ML имеют отдельные допуски.
- Hooks before/after specify/plan/tasks/checklist/analyze отсутствуют.
- Локальные номера задач 001… и метки UC-012… вместо T/US/CHK — как в feature 001,
  по AGENTS. Новые нормативные пространства ID не вводятся.

## Структура будущего кода

Ниже предлагаемые пути, а не созданные файлы. Не требуется модуль на каждый порт.

```text
src/product_search/search/
  stand_contracts.py        # неизменные DTO и состояния
  stand_ports.py            # application-owned contracts
  stand_application.py      # оркестратор проверки, чтение/удаление
  stand_ranking.py          #14 полных рейтингов и исходные ordinal
src/product_search/infrastructure/
  stand_repository.py       #9 таблиц, короткие транзакции
  stand_artifacts.py        # manifest, файлы, ownership и cleanup
  stand_catalog.py          # read-only22 shards
  stand_jobs.py             # оркестратор заданий/leases/worker lifecycle
  stand_worker.py           # host процесса, сборка calculation с адаптерами
  stand_runtime.py          # профиль/ready/guard/clock adapter
src/product_search/web/
  stand_api.py              # маршруты и mapping DTO
  stand_schemas.py          # Pydantic проекция OpenAPI
  static/stand/{index.html,styles.css,app.js,api.js}
migrations/versions/local_test_stand_v1.py
```

main.py подключает режим стенда явно; существующий create_app/health совместимы.
Режим стенда не активирует новый поиск автоматически и не запускает пополнение.
Worker использует те же core-контракты; ORM/HTTP/tensor не проходят через порты.

## Этапы

1. Подтверждение входного пакета, source manifest, разрешения на тесты.
2. DTO/порты, model-free fixtures, metadata schema и fake infrastructure.
3. UC-012: приём, выполнение, рейтинги, чтение, базовый UI и ошибки.
4. UC-013: новый неизменный вариант и model-free пересчёт.
5. UC-014: группы/страницы, restart и чтение без вычислений.
6. UC-015: независимое удаление и восстановление cleanup.
7. Сквозная приёмка, actual Mac/runtime только по отдельному допуску.

Истории проверяемы на seeded данных. Поставка первой вертикали не отменяет
остальные функции. Общие данные/допуск/хранение — prerequisites, не четыре
независимые реализации одного backend.

## Конкурентность и сбои

Один admission guard защищает запуск и удаление на экземпляре; file lease
согласован с existing coordinator/device locks. PostgreSQL partial unique
index не допускает две записи QUEUED/RUNNING, но не заменяет cleanup/readiness.
Квитанция и начальная запись фиксируются короткой транзакцией до worker.
После освобождения fd при аварии нельзя считать оставшийся worker завершённым:
startup проверяет владельца/живые процессы, иначе сохраняет запрет запуска.

Файл пишется/проверяется/публикуется до ссылки метаданных. Match/Ranking
становится доступным только как целая проверенная единица. Наличие полного
результата в памяти не доказывает его сохранение. Удаление имеет служебную
отметку; повтор продолжает очистку, не подтверждает 204 по одному GET404.

## Готовность и ограничения

Пакет можно утвердить для model-free реализации после review. Шаги с реальными
БД/процессами/ML выполняются по своим допускам из quickstart. Изменение численных
пределов, библиотек или моделей не входит в план. Простые HTML/JS и адаптация
существующих портов предпочтительнее новых сервисов и framework.
