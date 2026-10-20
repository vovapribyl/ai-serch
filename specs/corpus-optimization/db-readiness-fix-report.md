# Готовность временной PostgreSQL и сохранение диагностики

2026-10-20. STANDARD. **FIX_VERIFIED_WITH_DISPOSABLE_DB**.
Основание — поручение владельца после DB_READINESS_FAILED добавить диагностику
до удаления контейнера и проверить механизм ожидания готовности. Корпус/ML
в этой задаче не запускались, результаты прежних прогонов не менялись.

## Что выяснено

Исходная15-секундная политика проверена на трёх новых собственных контейнерах
с прежним pinned PostgreSQL image,512MiB RAM/1 CPU/128pids/256MiB tmpfs.
Все три стали доступны примерно за секунду; cleanup подтверждён.
Это не воспроизведение прежнего отказа G02. Его последняя connection error
и server logs не сохранились, поэтому точная первопричина остаётся UNKNOWN.
Оснований объяснять сбой коротким тайм-аутом или увеличивать его не получено.

При реальном нормальном запуске кратковременный отказ соединения до готовности
наблюдался; повторение соединения в пределах бюджета оправдано. Постоянный
отказ авторизации и завершённый контейнер требуют отдельного результата,
а не ожидания всего интервала.

## Реализация

[OwnedPostgresStartup](../../src/product_search/infrastructure/replenishment_postgres_startup.py)
принимает только один известный disposable target. До подключения/чтения логов
проверяет container ID/image/маркер, loopback port и ожидаемые user/database.
Не создаёт и не удаляет контейнер, не принимает env/порт целевого приложения.

- Сохраняются последние32 ошибки соединения с категорией,SQLSTATE и ограниченным
  сообщением; password/user/database редактируются до JSON serialization.
- На startup и перед cleanup сохраняются выбранные поля состояния контейнера
  и последние100 строк server log, не более64KiB текста. Полный inspect/Env
  не сохраняется. На JSON действует cap128KiB; root700/files600, atomic publish.
- Ожидание по умолчанию15с, connection timeout1с, короткие readiness SELECT
  с statement/lock timeout250ms. Неготовое соединение повторяется в пределах
  окна, дополнительные операции Docker и capture также ограничены по времени.
- Завершившийся container, отказ авторизации, отсутствие ожидаемой БД,
  несовпадение identity/непустая новая схема завершаются различимыми причинами.
  Сбой обязательного capture не считается успешной готовностью.
- Монитор объясняет DB_READINESS_FAILED и остальные предусмотренные DB-коды,
  включая RuntimeError-префикс из внешнего runner, вместо UNKNOWN.

Подготовлен новый private `db-readiness-fix-20261020/run_series-template.py`:
вызывает helper вместо старого цикла, сохраняет before-cleanup диагностику
после остановки owned workers и до архивирования/удаления БД, копирует
`database-diagnostics` в постоянный архив. Первичная причина не заменяется
ошибкой дополнительного capture. Старый consumed runner не редактировался.

Для следующего finite package нужно брать этот template вместо старого
`remaining23-preparation-20261017/prepared/run_series.py` и закрепить его SHA
и новый code inventory. Генератор сохраняет исходную структуру EXPECTED/root,
поэтому существующая подстановка новых фаз/roots остаётся применимой.
Это шаблон следующего запуска, не возобновление старого consumed package.

## Проверка

212 выбранных model-free тестов PASS; Ruff/format/diff-check PASS.
Проверены transient→ready, timeout с последней ошибкой, authorization failure
с SQLSTATE и без него, exited/foreign container, capture failure, JSON-escaped
secret redaction, private files и объяснение причин в monitor.

Три дополнительных реальных disposable-DB сценария нового helper:

| Сценарий | Наблюдение |
|---|---|
| Обычный startup | READY,0,731с до cleanup; transient ошибки соединения записаны |
| Намеренно неверный пароль | DB_AUTH_FAILED,0,614с; дальнейшее ожидание прекращено |
| Неверный startup-параметр PostgreSQL | DB_CONTAINER_EXITED,0,394с; состояние и server log сохранены |

Во всех трёх state/logs сохранены до удаления. Всего создано и удалено6
собственных тестовых контейнеров; финальная проверка own probe containers0.
Шаблон проверен AST и порядком stop workers → capture → archive → own cleanup.
Полный ML runner и новый конечный пакет309 в этой задаче не исполнялись.

Private evidence: artifacts/corpus-replenishment/db-readiness-fix-20261020/:
original-probes.json,updated-probes.json,template-verification.json,
verification.json и ограниченные результаты/логи отдельных тестов.
Корпус остаётся на STOP после25 исходов последнего334;309 NOT_ATTEMPTED.
