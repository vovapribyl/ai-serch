# Реализация: текущий этап

2026-10-23. **IN_PROGRESS**. Пакет утверждён по SRC-102; команда начать —
SRC-103; Docker и временный PostgreSQL разрешены отдельно по SRC-104.

## Где продолжать

- Worktree: `/Users/v.pribylovskiy/.codex/worktrees/local-test-stand/Ai`.
- Ветка: `codex/local-test-stand`; baseline HEAD `806722654a48ceac9804b95652d1cdbcf27e67f9`.
- Исходный checkout и его изменения сохранены. Частный корпус и модели в worktree не копировались.
- Model-free tests используют исходную `.venv`; реальный профиль — отдельную private Python3.12.14. Общее окружение не менялось.

## Подтверждённый результат

| Часть | Что проверено | Что ещё не готово |
|---|---|---|
| Контракты | Immutable Selection, номера областей, order-independent fingerprint, лимиты входного фото | Реальная системная приёмка |
| Файлы | Права 700/600, immutable-публикация, SHA, безопасные refs, сохранение shared/CORPUS | Реальные эксплуатационные сбои файловой системы |
| Каталог | 22 закреплённые части; SHA/profile/source_row; StandCatalog даёт frozen metadata, source states, typed products и проверяет image scope/digest; один shard в памяти | 055/056 PASS; качество поиска и другие реальные входы не проверены |
| PostgreSQL | 9 таблиц; upgrade/ограничения/downgrade; History accept/read/save; атомарное INTERRUPTED после restart; rollback, immutable snapshots, units/assets/uses | Итоговая пользовательская приёмка |
| История результатов | Полные Match/Ranking публикуются до SQL; чтение без расчёта; потеря файла или digest mismatch дают PARTIAL; исходник и diagnostics восстанавливаются | Итоговая пользовательская приёмка |
| Jobs/runtime | POSIX adapter, независимый guardian, absolute deadline, safe MPS heartbeat/observer, lease cleanup и startup interruption;14 process probes; явная stand composition | Другие реальные входы и стресс-нагрузка |
| Численное ядро | 7 комбинаций × 2 формулы; полный порядок 542 синтетических кандидатов; tie-break, sparse ordinals, потоковое чтение | Replay055 PASS; samples RSS/MPS одного цикла056 записаны |
| Удаление | Durable PENDING/delete_plan, shared ownership, SHA/identity перед unlink, retry/restart,204 после cleanup; SQL/HTTP/UI | Приёмка владельцем |
| Сценарий | Admission до durable accept; lookup до BUSY; события worker, стадии/ошибки и сохранение результата на fake driver; COMPLETE из памяти при history FAILED | Полнота системной приёмки |
| Частичный HTTP API | POST фото, GET status/Check/results/candidate/scoped images, legacy health; no-store/MIME/nosniff; source_row и control rank1/10/18, small/full/partial и unsaved COMPLETE | Приёмка владельцем |
| UI поиска и истории | Загрузка/preview,7 комбинаций,2/4 списка, details/masks, busy/reload, partial и retry; Node и Mac browser | Пользовательская приёмка |
| Calculator | Crop policy и pinned native factories связаны с calculator; полномасштабный JSON/PNG/vector exchange; child→14 рейтингов→HTTP проверено с подменой SDK | Другие реальные входы и итоговая приёмка |

**Один реальный цикл UC-012→UC-013 подтверждён; общая приёмка стенда открыта.** UI поиска
по указанному макету реализован и проверен на синтетических данных; браузерная проверка031 выполнена. Реальный ограниченный цикл056 проверен отдельно; это не общая пользовательская приёмка. Main умеет явно выбрать stand composition; loader требует
pinned профиль и отдельное утверждение его SHA. Native pipeline, guardian,
MPS adapter и startup/recovery связаны; проверены на synthetic/fake providers.
Runtime package подготовлен; новый SHA после исправления bootstrap ожидает утверждения. Постоянная активация не выполнялась.
Пересчёт UC-013 и история UC-014 реализованы и проверены на синтетических данных.
Удаление UC-015 проверено на синтетических данных и временном PostgreSQL.
Реальная runtime-приёмка остаётся открытой.

## Выполненные проверки

Исторический полный релевантный прогон23октября: **490 PASS, 0 SKIP** — 320 stand-тестов,
125 численных/runtime регрессий и45 frontend-тестов. Включены47 SQL и14 process probes.
Python: `STAND_ALLOW_PROCESS_TESTS=1 python3 /tmp/stand_db_session.py test --basetemp=/private/tmp/stand-contract-final -o addopts= -q --tb=short tests/test_stand_*.py tests/test_nail_contracts.py tests/test_nail_matching.py tests/test_nail_image_processor.py tests/test_nail_native_bindings.py tests/test_replenishment_runtime_binding.py`.
Тестовый helper передаёт только разрешённую временную DSN, без вывода credentials.
Multipart прочитан из локального uv cache через PYTHONPATH; shared .venv не менялась.
Node: `node --experimental-default-type=module --test --test-reporter=spec tests/stand_ui_*.test.mjs`.
Это релевантный набор; весь репозиторий не объявляется зелёным (legacy-препятствие ниже).

Предыдущий этап UI:406 PASS,0 SKIP (386 Python +20 Node), включал24 SQL.
Из них 24 SQL-теста выполнялись в отдельном PostgreSQL. Проверен путь
HTTP → приложение → SQL/файлы → новый экземпляр приложения → публичный Check
и исходное изображение; отдельно SQL → GET results → потеря одного целого
ranking file → честный PARTIAL с доступным рейтингом и matches. Calculator →
application.complete → GET двух рейтингов каждой из семи комбинаций проверен
с fake ports, без повторного encoding при чтении. Все данные синтетические;
модели не запускались. Ruff check/format PASS для новых stand-модулей и тестов.
Сохранилось одно существующее предупреждение Starlette TestClient о httpx.

TDD: отказы по поведению наблюдались до GREEN для выбора/лимитов, файлов,
каталога, TX, jobs/runtime, рейтингов, сценария, SQL History и HTTP. В частности:
усечённый рейтинг, streaming, SQL NULL, отсутствующий исходник, потеря diagnostics,
неполный processing snapshot при SQL→HTTP, сохранение MEMORY_PRESSURE,
отсутствие photo и202 новой команды при немедленном сбое запуска.
22октября дополнены RED→GREEN для read views, HTTP status/results/candidate,
Catalog port, calculator и двух дефектов изображений, найденных review.
Архитектурные проверки могли сразу пройти; нарушения ради RED не вводились.

Независимый read-only reviewer один — stand_hld_review. Последовательные
расширения кода получили замечания: runtime/catalog —2 Major; application —
2 Major; SQL History —2 Major; частичный API —1 Major/1 Minor. Они исправлены
через regression RED→GREEN. Повторные review — **PASS, 0/0/0**; последнее
независимо подтвердило 25 тестов, включая два исходных воспроизведения.
22октября новое read/API/catalog review:0 Critical/2 Major/0 Minor — недоступный
оригинал получал URL; corpus image ошибочно проверялся upload pixel limit.
Оба исправлены через RED→GREEN. Повторное review исправлений и calculator:
**PASS0/0/0, независимо48 тестов PASS**.
Review проверенных частей не означает готовность всего стенда.

## Временная БД и зависимости

Использован уже работавший Colima через явный context; глобальный Docker
context не менялся. Image существовал локально, загрузки образа не было.
У одноразового owned контейнера: loopback port, tmpfs, без host volumes,
лимит памяти256 MiB. Рабочая БД и корпус не затрагивались.
**Контейнер удалён, tmpfs-данные и private credential state удалены.**
Colima и остальные контейнеры не останавливались.

Для multipart-загрузки добавлена необходимая зависимость
`python-multipart>=0.0.32,<0.1` в pyproject.toml. Это реализационное отличие
от исходного перечня зависимостей: [FastAPI требует multipart parser](https://fastapi.tiangolo.com/tutorial/request-forms-and-files/).
Версия0.0.32 проверена из отдельного `/tmp/stand-api-deps`; shared .venv
не изменялась. Утверждённый approval-baseline не переписывался.

Последний набор запускался через private DB-controller в /tmp с
`STAND_ALLOW_DB_TESTS=1`, отдельным loopback `STAND_TEST_DATABASE_URL`,
`PYTHONPATH=/tmp/stand-api-deps:src`, `PYTHONDONTWRITEBYTECODE=1`,
`PYTEST_DISABLE_PLUGIN_AUTOLOAD=1` и pytest `-p no:cacheprovider`.
Файлы: все15 `tests/test_stand_*.py` и шесть регрессионных:
nail_contracts, nail_matching, nail_image_processor, web, dependency_boundaries,
database_configuration.
DSN и пароль в документах/выводе отсутствуют. После cleanup этот DB-controller
больше не имеет credentials; будущая проверка потребует новой test DB.

## План и точка продолжения

Завершены строки tasks:001–003,008,019–022,029–031,051. Остальные45 строк остаются
неотмеченными: отдельный работающий фрагмент не закрывает полные критерии.
001: «Приступай» после согласования разрешило продолжить с12 неотмеченными
reviewer-owned пунктами contracts checklist. Сам checklist не менялся;22октября владелец повторно поручил продолжить.
003: известны source20971520 B, decoded2359296 pixels, regions10,
solver16384 и reader41943040 B. RSS/MPS/deadline/grace/pins конкретного
настоящего выполнения остаются UNKNOWN; defaults не введены.

Query masks/crops/vectors уже связаны с QueryRepresentation и asset uses в SQL.
Calculator, события job и HTTP соединены в fake worker pipeline.
Model bindings, telemetry, guardian, result exchange и startup interruption
реализованы и проверены без настоящего SDK. Для реального запуска отсутствует
конкретный stand runtime-profile с актуальными pins/пределами и доверенными
bindings; [шаблон входных данных](runtime-profile.template.json) не исполняемый.
Profile loader/main composition и базовый UI поиска реализованы. Следом —
пересчёт/история/удаление с соответствующими интерфейсами.
Старые execution packages корпуса не заменяют профиль стенда. Наличие read endpoints не закрывает
полные критерии строк026–028: полная сверка ответов с OpenAPI ещё не закрыта; остальные UC не реализованы.

Ruling22октября: pure read projections выделены в search/stand_views.py,
calculator — в search/stand_calculation.py. Так HTTP не определяет control/partial
правила, а worker host не владеет crop/ranking policy; files добавлены внутри
утверждённого scope. Цена — два небольших core-модуля вместо смешения в
application/OS adapter. Утверждённые источники22/23 сохранили hashes; единственное
известное отличие — pyproject.toml с уже зафиксированным multipart parser.
Baseline не обновлялся. SHA точного выбранного preview.html подтверждён22октября;
это проверка источника, а не визуальное QA реализации.
Рабочая БД, actual worker/process probes, модели, corpus/replay, активация,
commit/push/merge не выполнялись. Допуск SRC-104 относится только к
временному PostgreSQL, а не к этим действиям.


## Query artifacts: выполнено после поручения применить Superpowers и ponytail

Использованы существующие StandArtifacts, Pillow и SQL metadata. Новых таблиц,
библиотек и отдельных сервисов нет. Маски/кропы сохраняются как immutable PNG,
геометрия остаётся в query payload; три набора векторов — в JSON с processing ID.
Прочитанные векторы проверяются по SHA, фото, исходным ordinal, трём моделям
и размерностям. Calculator передаёт revisions; application проверяет их по
закреплённому processing snapshot до публикации query.

INITIAL получает полный Selection после успешной локализации; NO_NAILS —
явный пустой выбор и полное пустое представление без vector file. Сбой записи
query не уничтожает подтверждённые полные рейтинги в памяти: history_status
FAILED, доступность файлов не обещается. Статус доступности одинаков в Check
и results. Векторы не выдаются через endpoint изображений.

Одной SQL-транзакцией закрепляются query payload, query-owned asset uses,
результаты и состояние. Точное повторение безопасно; замена уже записанного
query отклоняется. При fault injection после регистрации query откатились
и payload, и uses, и result units. Потеря файла после записи отмечается PARTIAL;
сохраняются доступные изображения, пары и целые рейтинги.

Ruling: role original/mask/crop задаётся ссылкой в query payload, а не требует
нового файла на каждую роль. Одинаковый PNG может быть original и crop;
существующий asset kind ORIGINAL сохраняется, новые производные получают
coarse kind IMAGE. Проверяются immutable content/digest/size/scope и uses.
Это техническое отображение в утверждённые9 таблиц, без изменения DDL.

Новый сквозной тест: HTTP upload → fake localization/embedding → calculator →
finish_calculation → файлы/SQL → новый application instance → GET Check,
маски/кропы и рейтинги; затем потеря vector file → PARTIAL. Encoding был
вызван ровно три раза; восстановление и GET его не повторяли. Исправлены
synthetic dimension fixtures по существующему MODEL_DIMENSIONS.

Проверка: итоговый набор231 PASS,0 SKIP; Ruff check/format PASS. Независимый
read-only review: PASS,0 Critical/0 Major/0 Minor; отдельно72 model-free теста
и30 тестов с временным PostgreSQL, наборы перекрываются и не суммируются.
Контейнер, tmpfs и credential state после финального прогона удалены.
Это реализация query artifacts, не подтверждение готовности native worker/UI.


## Worker events: следующий шаг выполнен на fake driver

2026-10-22. StandWorkerBridge связывает StandJobs с application: стадии,
результат и разрешённые коды ошибок. run_initial вызывает переданный calculator
и выдаёт plain events; исключения с частными путями заменяются общим кодом.
Новых зависимостей, таблиц, сервисов и очереди заданий нет.

Ресурсный STOP и deadline имеют приоритет над накопленным результатом.
Проверяются привязка к check ID, порядок стадий, граница пакета событий,
отсутствие событий после terminal. Driver обязан ограничивать транспорт до
выделения памяти, подтверждать ownership и сохранять принятые события после
остановки процесса до take_events. Native реализация этого договора ещё отсутствует.

Application сохраняет фактическую стадию и ошибку, а перед публикацией проверенного
query отмечает SAVING. Полный результат использует прежний finish_calculation.
Ошибка SQL сохраняет live state; cleanup UNCONFIRMED блокирует новый admission,
но не скрывает готовый результат. Cleanup retry никогда не подтверждает прежнюю
неуспешную запись истории. Неизвестный owner не останавливается; при последующем
подтверждении ownership повторяется cleanup собственного job.

TDD: RED до реализации; отдельно RED→GREEN для завершения до чтения буфера,
ложного повышения history FAILED после cleanup, потери RESOURCE_STOP и повторной
очистки после восстановления ownership. Добавлены22 model-free worker-теста
и SQL roundtrip стадии/ошибки. Сквозной fake тест: durable accept → worker entry
point → calculator (три synthetic encodes) → события → query/files → HTTP Check.

Итог: **254 PASS,0 SKIP** (174 stand +80 регрессионных), включая21 SQL-тест;
Ruff check/format PASS. Независимый read-only reviewer: **PASS0/0/0**, отдельно
51 model-free тест PASS; этот набор входит в общий и не суммируется с ним.
Временный PostgreSQL, tmpfs и credentials удалены. Реальные native processes,
ML/corpus/replay и UI не запускались. Tasks017–019 остаются частичными: fake
bridge не заменяет process host, startup recovery и gated probes. Всего по-прежнему
7/57 строк отмечены завершёнными. Baseline/DDL/dependencies не менялись.


## POSIX driver и автоматическое чтение событий

2026-10-22. Владелец ответил «Разрешаю следующий этап» после предложения
реализовать адаптер отдельного процесса и автоматическое чтение событий.
Это разрешение применено к реализации и ограниченным process probes без SDK,
моделей и реальных фотографий. Допуск SRC-104 на временную БД сохраняется.
Режим STANDARD: исполнение утверждённого плана, без новых продуктовых требований.

StandProcessDriver переиспользует ModeLease и OwnedProcesses. Child получает
новую session и наследует lease; parent держит исходный Popen handle и owner
(run ID/token/epoch), чужие PID не принимает. argv проверяется перед Popen,
command/observation/events — явно переданные bindings. Runtime-пакет драйвера
должен совпадать с пакетом jobs. Время свежести и deadline проверяются после
наблюдения, чтобы нормальный новый sample не считался пришедшим из будущего.

StandEventReader читает private JSON snapshot: owner token/epoch/PID/check ID,
не более8 событий, неизменный уже прочитанный префикс. Каталог открыт через
NOFOLLOW и проверен по fd; файл — NONBLOCK/NOFOLLOW с fstat, regular/600/uid,
ограничением bytes до чтения. Существующий strict JSON parser переиспользован;
pickle не используется. RESULT decoder задаёт composition binding; реальная
передача большого CalculatedPhoto из ML-процесса пока не собрана.

StandWorkerLifecycle явно подключается к factory через FastAPI lifespan.
Один thread читает события без GET-запросов и без очереди заданий. Ошибка pump
закрывает admission, shutdown останавливает только собственное задание,
проверяет cleanup и закрывает lease. Ошибка Thread.start откатывает открытие.
Импорт модулей и создание объектов не запускают процессы/ML/SQL.

Ruling: использованы существующие ModeLease/OwnedProcesses без изменения их
исходников. После исчезновения исходного PGID driver закрывает только свой fd
без LOCK_UN и повторно получает ModeLease. Пока наследник в другой session
держит старую open description, cleanup UNCONFIRMED. Retry только проверяет
освобождение lease; неизвестные группы не получают сигналы. Цена — ложная
конкуренция за lease тоже закрывает admission, что безопаснее неверного CONFIRMED.

Независимое review обнаружило2 Major: FIFO блокировал чтение; setsid-потомок
не входил в исходный PGID, но продолжал держать lease после ложного cleanup.
Оба воспроизведены RED→GREEN. Minor: тест ждал terminal state и слишком рано
проверял cleanup; теперь два независимых ожидания имеют один конечный deadline.
Повторное read-only review PASS0 Critical/0 Major/0 Minor; независимо59 тестов,
включая два внешних repro (это перекрывающийся набор, не добавка к итоговому).

Итог277 PASS,0 SKIP (197 stand +80 регрессионных), включая21 SQL и10 gated
process tests; Ruff check/format PASS. Процессы только короткие Python helpers:
session/lease, natural exit, чужой ID, deadline, потеря родителя, живой потомок,
TERM→KILL и process events→lifespan→application/status. RSS/MPS observations
в этих тестах синтетические, не измерения моделей. Test PostgreSQL/tmpfs/private
credentials удалены; проверенные потомки завершились, leases освобождены.

Задача051 закрыта, всего8/57. 017–019 остаются частичными до полноценного
startup/recovery и model bindings. Настоящая сборка профилей/guardian/telemetry,
подключение ML и всего результата через IPC, UI и history/recalc/delete впереди.
Новых зависимостей/таблиц нет; source baseline не обновлялся. Commit/push,
активация, реальная БД/корпус/replay не выполнялись. Книжный набор — Clean
Architecture mini из локального book-guidance: OS/thread/JSON остаются снаружи,
core не зависит от process handles и SDK. Другие mini/full не применялись.


## Model bindings, telemetry, IPC и восстановление после restart

2026-10-22. По следующему «Разрешаю» выполнено продолжение утверждённого плана
(STANDARD). Нового подтверждения на обычную реализацию не запрашивалось.

StandModelCalculator использует существующие native_factories и NailEmbeddingAdapter:
точные3 model identities, локальные manifests, MPS и lazy imports. Конструктор
SDK не загружает. Профили decode/localization и runtime задаются явно; перед/после
декодирования, локализации и каждого encoding проверяются permit и свежий ресурсный
сигнал. Перед ranking/после него действует тот же deadline. Векторный JSON ограничен
runtime cap. SHA64 исходника разрешается через один внутренний UUID32 handle;
он не превращается в клиентский путь. JPEG/PNG/EXIF/alpha следуют старой crop policy.

StandCalculationExchange передаёт полный CalculatedPhoto через immutable refs:
PNG masks/crops, vectors JSON и bounded result manifest. Parent проверяет check,
photo SHA, processing ID, revisions, полный набор14 рейтингов и восстанавливает
plain значения; pickle нет. Чужой/неполный/повреждённый результат отклоняется.
Затем прежний finish_calculation фиксирует query/assets/uses/results. Межпроцессные
промежуточные refs не означают сохранённую историю; orphan GC остаётся частью
дальнейшего file/deletion lifecycle.

run_stand_worker требует собственную session, inherited mode.lock и абсолютный
срок от parent. Перед вычислением запускает независимый stdlib guardian с READY
handshake. Guardian проверяет ppid лидера, deadline и done-pipe; TERM→KILL получает
только его собственная группа. Другие PID не завершаются. Parent-loss и blocked
worker проверены короткими process probes. Bootstrap не начинает новое временное окно.

StandMpsPulse явно запускается внутри worker: SDK не импортирует, публикует настоящий
passed torch.mps.driver_allocated_memory после появления SDK. Bootstrap0 допустим
только до появления SDK; частичный импорт, исчезновение модуля, ошибка метода или
невалидный сигнал больше не обновляют zero. StandMacObservation переиспользует
MacResourceObserver: RSS controller/owned group, pressure, MPS pid/nonce/freshness.
После выхода child сохраняется лишь ранее проверенный timestamped sample, а не новый
нулевой расход. Startup/cleanup подтверждаются отдельно от этого sample.

Ruling: в общий MacResourceObserver добавлен только optional read_telemetry callback;
старый default сохранён. Стенд передаёт NONBLOCK/fstat/bounded strict JSON reader,
поэтому FIFO не может остановить supervisor. Это3 строки изменения общего adapter,
проверенные41 существующим model-free тестом; host sampling не дублировался.
Файл не входил в исходный source-manifest; из23 перечисленных источников22 сохранили
SHA, прежний pyproject multipart delta остался. Baseline не переписывался.

После exclusive ModeLease и до available=True native lifecycle выполняет recovery.
History одним SQL UPDATE переводит только QUEUED/RUNNING в INTERRUPTED/
RESTART_INTERRUPTED, сохраняет стадию и receipts, не меняет terminal results/assets.
Повтор idempotent, ML не возобновляется. Ошибка recovery закрывает admission и unused
lease. Работающий application с current registry не может прервать себя этим API.

Review воспроизвело обход deadline при stage persistence: batch был прочитан до
срока, SQL save задерживал обработку, поздний RESULT принимался. Regression RED→GREEN:
deadline проверяется после decode и перед каждым событием/terminal. Повторное
read-only review PASS0/0/0;75 независимых связанных тестов, включая внешний repro,
перекрываются с основным набором и не суммируются.

Итог366 PASS,0 SKIP:232 stand +134 регрессионных;23 SQL в owned temporary PostgreSQL,
13 коротких process tests. Дополнительные regressions:13 native bindings и41 общего
runtime observer. Ruff check/format40 файлов и diff-check PASS. Temporary DB/tmpfs/
credentials удалены; проверенные helper groups и leases освобождены.

Сквозной probe использует настоящий процесс и настоящий IPC/guardian, но providers
и host samples подменены. Реальный SDK, модели/корпус и реальные RSS/MPS измерения
не выполнялись. Нет готового stand execution package с6 актуальными pins, конечными
RSS/MPS/deadline/grace и trusted roots/DB/localization binding. Шаблон фиксирует лишь
известные модели/внутренние пределы; UNKNOWN оставлены null, он не запускается.
Устаревшие corpus grants не переиспользовались. Реальный запуск/активация, UI и
полный history/recalc/delete остаются открыты. Task019 закрыта, всего9/57;
остальные большие строки не закрыты отдельным работающим фрагментом.

Применены Superpowers/TDD/verification, ponytail reuse и Clean Architecture mini
из book-guidance: core не зависит от SDK/OS/JSON transport/SQL. Новых зависимостей
или DDL нет; main остаётся в прежнем режиме, commit/push/merge не выполнялись.


## Profile loader и main/worker composition — продолжение22октября

Выполнена явная сборка `MVP_MODE=stand`: Settings → pinned private profile →
preflight → SQL/files/catalog/model adapters → native driver/bridge/lifespan.
Worker запускается фиксированным Python argv с private control SHA и наследуемым
mode lease. Guardian и bootstrap heartbeat появляются до тяжёлого preflight;
затем device lease и существующий CandidateIBinding выполняют локализацию в том
же процессе, что embedding. Так один MPS pulse учитывает весь SDK. Алгоритм
локализации не менялся. Новых библиотек, DDL и автоматической активации нет.

Loader проверяет6 pins,8 ceilings, точные3 модели, совместимость processing/catalog,
частные раздельные roots и независимый grant для SHA профиля. Permit перечитывается;
отзыв не лишает controller права остановить свой child. Проверено отсутствие
соединений/процессов при построении app. На временном PostgreSQL проверены
lifespan → interrupted pending record → чтение по HTTP → idempotent повтор без child.
Полный model/environment preflight в этом сценарии подменён; настоящие manifests,
SDK, корпус и RSS/MPS измерения не запускались. SQL preflight проверяет DB/user и
колонки, не migration revision/constraints; применённая frozen migration — предпосылка.

Review выявило1 Major: внутренний catalog_profile вызывал500 публичного Check.
Regression RED→GREEN; HTTP проецирует только ProcessingSnapshot fields,
полный внутренний snapshot сохранён. Отдельно RED→GREEN для вложенных roots.
Повторное read-only review PASS0/0/0,31 PASS/1 DB skip; его прогон перекрывается
с основным и не прибавляется к итогу. Итог385 PASS,0 SKIP =251 stand +134 регрессионных,
24 SQL/14 process. Ruff check/format46 файлов, diff-check и ссылки новых фрагментов PASS.
Временные DB/tmpfs/credentials удалены после проверки.
Tasks9/57: крупные строки не закрыты отдельной реализацией composition.

Исходный source-manifest не переписан:21/23 перечисленных файлов сохранили SHA;
изменены pyproject.toml (multipart) и src/product_search/main.py (явный stand route).
Shared observer delta прежний. Новые stand файлы не входили в frozen manifest.
Реальные запуск/ML, UI и полный history/recalc/delete остаются незавершёнными.
Формат профиля и4 входные переменные описаны в [quickstart](quickstart.md);
[шаблон](runtime-profile.template.json) сохраняет UNKNOWN/null и отклоняется loader.


## UI поиска — продолжение22октября

STANDARD, существующий approved план и выбранный preview.html. Добавлены
index.html/styles.css/app.js/api.js без новой frontend-сборки или библиотек.
Компонентный CSS и системные шрифты взяты из согласованного макета; widget shell,
CDN, demo dataset и встроенные изображения в продукт не переносились.
Пустая загрузка, preview/замена, необязательная контрольная строка,7 комбинаций,
2/4 списка, фактические0/1/9 результатов, место контроля вне top-10, маски/кропы,
назначенные пары, PARTIAL/NO_NAILS/ошибки и несохранённый результат представлены.
История пока disabled с явным пояснением; пересчёт и удаление не имитируются.

UI обращается к существующему HTTP API. Потеря POST-ответа сохраняет прежний key,
SHA файла и control; байты фотографии в browser storage не пишутся. После refresh
известная запись читается без POST. Для неопределённой команды нужно вручную
выбрать прежнее фото и повторить с тем же ключом. Глобальный active ID блокирует
все окна; потеря связи не снимает уже известную блокировку. Незавершённый cleanup
оставляет просмотр, но запрещает новый запуск.

Ruling: черновик отправки и просматриваемый Check разделены. Чужой/наблюдаемый
результат получает свой оригинал и control. Черновик остаётся доступен через
«Вернуться к фото…», после чего разрешён его явный запуск/повтор. Это сохраняет
ввод после BUSY и не смешивает фотографию с другим рейтингом. Цена — одно явное
действие возврата, вместо автоматической подмены данных в форме.

Transport timeout15сек ограничивает ожидание HTTP в браузере, не ML execution
package и не срок жизни job. Ошибка/timeout не вызывают скрытый повтор команды.
Static routes отдают только4 известных файла; CSP self/blob для изображений,
no-store/nosniff, без внешних загрузок. Package-data проверены офлайн wheel:
все4 файла вошли без изменения байтов. Shared .venv/пакеты не менялись;
build backend прочитан из локального cache после обнаружения отсутствующего
setuptools в .venv. Новых зависимостей нет.

TDD: первоначально9 UI-тестов и static GET были RED; затем GREEN. Review и
самопроверка воспроизвели stale GET поверх нового фото, вечный кэш transient
ошибки, потерю черновика после BUSY, смешение preview при ambiguous POST,
невидимые сохранённые пары при потере рейтингов, порядок detail responses и
потерю control/message. Исправления закреплены Node-тестами. Браузер выявил
Shift+Tab из первого элемента dialog → BODY; regression RED→GREEN, повторно
Shift+Tab/Tab остаются внутри, Escape возвращает фокус карточке. DOM списков
не заменяется, если разметка прежняя; выбор display-комбинаций не отправляет POST.

Итог406 PASS,0 SKIP:386 Python (252 stand +134 regressions) и20 Node.
Включены24 SQL и14 коротких process probes по сохранённым допускам. Ruff47files/
format/diff-check PASS. Отдельный synthetic fixture на production HTTP/application
прошёл upload → query files →14 ratings → expected rank18, без SDK/БД/корпуса.
Независимое повторное review PASS0/0/0:22 Node (18 repo +4 repro),15 HTTP;
добавленный позже focus test проверен отдельно PASS. Эти прогоны перекрываются
с основным набором и к общему числу не прибавляются.

Browser QA: Mac viewport1280×960; исходный макет и реализация сопоставлены локально.
Для reference только в private copy переключено начальное состояние на результат/
сравнение; исходный preview.html и его SHA не менялись. Проверены выбор файла,
контроль118 → место18, processing/stage,2/4 списка, детали/overlay, reload без нового
POST, светлая и тёмная тема. Тёмная тема принудительно задана только fixture CSS;
настройки ОС/продукта не менялись. Private screenshots и browser-checks.json сохранены
в output stand-ui-20261022. Network trace и375px/reduced-motion runtime не снимались;
проверка URL/CSP не заменяет сетевой trace. Дополнительно на отдельном in-memory
busy fixture сопоставлены исходный и новый экран обработки на том же1280×960:
фактическая EMBEDDING, фон inert, Escape не закрывает окно, Tab остаётся внутри,
reload восстанавливает active ID и busy. Новых вычислений/worker/моделей в этом
fixture нет. Screenshots processing/reference-processing сохранены.031 закрыта
по выполненной Mac-проверке; pixel-perfect совпадение и mobile-приёмка не заявлены.

Закрыты029–031, всего12/57. Остальные строки не приравнены к проценту готовности.
Тестовые серверы/вкладки закрыты, viewport восстановлен; временные DB/tmpfs/
credentials удалены. Source manifest сохранён:21/23 SHA прежние, delta pyproject
теперь включает package-data в дополнение к multipart, main — явный stand route.
Реальные модели/корпус/память и активация не проверены; profile template UNKNOWN.
Применены Superpowers/TDD/verification, ponytail, ui-ux-pro-max (focus query) и
Clean Architecture mini (версия источника UNKNOWN): API transport/DOM остаются
снаружи core. Commit/push/merge не выполнялись.


## Продолжение22октября: UC-013, выбор областей и новый вариант

STANDARD, выполнение утверждённых032–037. Применены Superpowers/TDD,
ponytail и Clean Architecture mini (версия источника UNKNOWN). Новый вариант
сохраняет root/query/profile/corpus/control и ссылается на родителя. SQL транзакция
добавляет check и receipt, не дублирует query/assets; rollback не запускает worker.
Lookup прежнего key выполняется до BUSY. Неуспешная база отклоняется409
SOURCE_CHECK_NOT_READY; missing vectors/несовместимый processing —409
RECALCULATION_INPUTS_UNAVAILABLE. Пустой query запрещён; пустой candidate override
исключает фото; отсутствующий override включает все исходные области.

Worker использует сохранённые векторы и прежнее численное ядро. Векторная ветка
идёт до device lease/localization/model factories; стадии WAITING/RANKING/SAVING.
Общий guard сохраняет deadline/grant/RSS/MPS checks. Нужна capability
MASK_RECALCULATION в pinned claims дополнительно к существующему native grant;
loader/точный SHA grant не ослаблены. Template по-прежнему UNKNOWN, реального
execution package и активации нет. IPC привязан к fingerprint выбора и не
публикует query/изображения/векторы повторно.

UI сохраняет полный выбор и остальные overrides, отдельно управляет overlay.
Отмена не отправляет команду; явный отказ сохраняет черновик. При потере ответа
body/base/key остаются в sessionStorage без фото/векторов, выбор заморожен до
явного повтора; автоматического POST нет. После202 окно закрывается и UI
блокируется. Доступные MatchLink возвращаются существующим available_matches
также для COMPLETE: исключённое фото можно открыть и включить после reload,
без выдуманного места в рейтинге. Утверждённые API-контракты не расширены; новых DDL/зависимостей нет.

RED→GREEN:26 Python recalc cases (включая2 SQL),7 новых Node tests, native
composition и exchange. Независимое review выявило2 Major: неверная исходная
state и недостаточная проверка selection/result. Дополнительные negative cases
закрепили полный состав query/candidate ordinals, исключения, one-to-one pairs,
модели выбранной комбинации, finite range/mean и знаменатели формул. Повторное
backend/UI review PASS0/0/0; native review также PASS0/0/0 (55 PASS/3 SQL skip,
перекрываются с основным прогоном). Reviewer не запускал БД/SDK/браузер.

Browser synthetic fixture: исключить фото101 →17 кандидатов →reload →открыть
исключённое фото →включить →18 кандидатов и прежнее место1. Проверены отмена,
пустой query, overlay отдельно от участия, стадии без ML, фокус после edit и
Shift+Tab. Номера после sparse selection проверены backend-тестом (query №2).
Последняя UI-проверка использует обычный Mac viewport1265×712;1280×960 source
comparison относится к предыдущему031. Синтетические candidate mask/crop
добавлены в fixture; screenshots находятся только в private output. Новый сетевой
trace/реальная SDK- и ресурсная приёмка не выполнялись.

Основной результат432 PASS выше; Ruff check/format45 файлов PASS, offline
wheel4assets byte-for-byte PASS, diff-check PASS. Широкий отдельный прогон
всего tests:1348 PASS/36 SKIP/10 FAIL/1 ERROR.10 FAIL вызваны длинным AF_UNIX
путём macOS: проверка bind подтвердила AF_UNIX path too long; повтор54 связанных
тестов с коротким basetemp PASS. Оставшийся legacy HTTP ERROR: отсутствует
`tests/support/candidate_i_fake_server.py`; файла нет и в baseline HEAD, тест
ссылался на него до изменений UC-013. Он не восстановлен по догадке. Полный
репозиторный набор поэтому не объявляется зелёным; активный stand-набор зелёный.

Закрыты032–037, всего18/57; это учёт полных строк, не процент готовности продукта.
Следующий этап — UC-014: история групп и вариантов. Реальные ML/корпус/replay,
profile/активация, delete и общая приёмка053–057 остаются открытыми. Источники
21/23 SHA прежние, delta pyproject/main прежние, выбранный preview SHA совпал;
baseline/approval не переписаны. Commit/push/merge не выполнялись.

После итоговых проверок временный PostgreSQL/tmpfs и credentials удалены;
оба owned UI-сервера остановлены, тестовые вкладки закрыты. Новые Markdown-ссылки
проверены. Старые9 ссылок журнала на worktree1eaf недоступны; исторические записи
в этой задаче не переписывались. Дополнительный NO_NAILS negative на границе
application прошёл RED→GREEN: пересчёт принимает только outcome OK; повторный
read-only delta review без замечаний. Итог432 включает этот26-й recalc test.


## Продолжение23октября: UC-014, история групп и вариантов

STANDARD, реализация утверждённых038–043. Сначала проверены owning worktree,
branch/HEAD/dirty и актуальный handoff; исходный checkout сохранён. Новые требования,
DDL, зависимости и разрешения на ML не вводились. Superpowers/executing-plans/TDD,
ponytail и Clean Architecture mini применены к порту чтения и границе HTTP/SQL.
Книжный источник: локальный agent-rules-books commit893a88a6fce3a80c565bf39ac65021b43a8b2990;
прочитанный mini сверяется с source-manifest, full не применялся. UI-UX Pro Max:
проверенный targeted UX search, активный раздел и объявление ошибки через role=alert;
дизайн-система не пересоздавалась, использованы токены и композиция согласованного макета.

GET /api/photo_check поддерживает GroupPage и GroupEntriesPage. Default20/max100;
keyset cursor ограничен размером и связан с режимом/root. При равной дате ID идёт
по возрастанию; даты — от новых к старым. Это реализация устойчивого порядка из API,
без обещания снимка при изменении истории между страницами. Список групп считает
только ACTIVE записи; PENDING root помечается удалённым, оставшиеся варианты
доступны. Пустая группа скрыта, неизвестная группа404, испорченный/чужой курсор422.
Сбой чтения —500 STORAGE_ERROR с нейтральным сообщением, не пустой200.

SQL читает только сводные метаданные выбранной страницы. Рейтинги, Match и query
vectors при перечислении не открываются. Thumbnail требует valid metadata/uses,
STAND/AVAILABLE и чтения файла с SHA-проверкой; недоступное фото даёт null.
Текущий результат в памяти имеет приоритет над старой сохранённой сводкой. Открытие
использует прежние Check/results/masks/assets readers, не создаёт новое задание и
не восстанавливает отсутствующие данные вычислениями. Restart-история показывает
INTERRUPTED/RESTART_INTERRUPTED, а не автоматически возобновлённый расчёт.

UI: группы и записи имеют отдельные страницы; «Ещё записи» дочитывает одну группу.
Ошибка следующей страницы оставляет уже загруженные записи и cursor. Результат
открывается со своим фото, control, выбранными исходными ordinals, corpus/profile
и revisions, исходом и длительностью. Черновик нового фото/control не подставляется
в сохранённую проверку. Ошибки/PARTIAL/недоступный original объясняются; выбор
сохранённого результата и условия восстанавливаются после reload. Busy остаётся
общей блокировкой. Нет скрытых POST при просмотре/смене display-комбинации.

TDD:8 первоначальных backend/API cases RED→GREEN; fixture PENDING сначала исправлен
по действующему constraint delete_plan, затем RED повторён по отсутствующему поведению.
Дополнительный RED недоступного original metadata закрепил проверку принадлежности
thumbnail. Сейчас13 history Python tests, из них5 SQL.8 новых UI cases RED→GREEN;
review нашло1 Minor — поздний GET после возврата в поиск. Вместе с polling старого
savedId и восстановлением fromHistory/reload получены ещё3 RED→GREEN. Итог11 history
Node tests; прежние27 тоже PASS. Bounded malformed cursor дополнительно проверен
без изменения уже корректного поведения. Повторное read-only review PASS0/0/0;
независимые прогоны перекрываются с основными и отдельно к456 не прибавляются.

Browser QA на synthetic fixture, Mac default1265×712:20→24 группы,20→23 записи
в группе удалённого root, открытие варианта со второй страницы, control118,
ошибочный исход TIMEOUT, PARTIAL с недоступным original и сохранение условий после
reload. Подлинных фото, корпуса и SDK в fixture нет; исходный seed вычислен fake
localizer/encoder один раз, дальнейший просмотр использует копии сохранённых данных.
Постраничные ошибки, пустота и busy-навигация дополнительно покрыты Node/HTTP tests;
все эти состояния не приравнены к отдельным browser-прогонам. Светлая тема проверена
визуально; новый dark/mobile/source-side-by-side/network trace не выполнялся.
Screenshot/QA evidence — private output stand-ui-history-20261023, не Git.

Итог456PASS/0SKIP подтверждён полным указанным relevant прогоном;31 SQL/14 коротких
process probes — по прежним разрешениям. Ruff46files/check/format и offline wheel
с4 точными UI-assets PASS; source21/23 SHA прежние (pyproject/main — прежние deltas),
approved preview SHA совпал. Shared venv и исходный макет не менялись.
Широкий legacy-прогон повторно не запускался: отсутствующий baseline helper и
прежнее ограничение Unix socket paths описаны в продолжении22октября; их исправление
не подменяет выполнение UC-014. Сохранилось предупреждение Starlette/httpx.

Закрыты038–043, всего24/57; это счёт полностью проверенных строк, не процент
готовности продукта. Следующий этап — UC-015/044–050, независимое удаление и durable
cleanup. Реальные profile/ML/corpus replay/ресурсные измерения/активация и итоговая
приёмка053–057 остаются открытыми. Commit/push/merge не выполнялись.

Очистка23октября подтверждена: owned PostgreSQL/tmpfs и credentials удалены;
UI-сервер остановлен и вкладка закрыта. Colima при входе была остановлена;
после удаления своего контейнера других запущенных не осталось, поэтому VM
возвращена в исходное остановленное состояние без удаления диска/volumes.
Актуальные ссылки/маркеры,24 checkbox и diff-check PASS.


## Продолжение23октября: UC-015, независимое удаление

STANDARD, утверждённые044–050. Superpowers/executing-plans/TDD и ponytail;
Clean Architecture mini того же commit893a88a6fce3a80c565bf39ac65021b43a8b2990:
приложение определяет порядок удаления через порты, SQL и файловая система
исполняют его снаружи. Новые таблицы, зависимости и нормативные решения не вводились.

Короткая транзакция сохраняет PENDING/delete_plan, tombstone команды и освобождает
uses выбранной проверки. После коммита запись скрыта из чтения. Общие query-файлы
включаются в план только при удалении последнего ACTIVE владельца; корпус и нужные
другим проверкам файлы сохраняются. Каждый шаг очистки фиксируется в БД; повтор
и запуск после перезапуска продолжают план. Финальная транзакция удаляет metadata
только после всех шагов. HTTP204 без тела/Content-Type означает завершение;
ошибка очистки даёт500 DELETE_FAILED. GET404 сам по себе успехом удаления не является.
Start/delete используют общий guard; BUSY409 защищает активное задание. Пока есть
PENDING, readiness закрывает новые задания; просмотр и повтор удаления доступны.

UI удаляет выбранную запись после отдельного подтверждения. Ошибка и потерянный
ответ сохраняют ID для явного повтора, в том числе после reload; автоматического
DELETE при открытии страницы нет. После204 обновляется группа; после удаления
последней записи открывается список групп. Tab/Shift+Tab удерживают фокус в окне,
Escape отменяет, после закрытия фокус возвращается в навигацию истории, если
перерисованный инициатор уже отсутствует. Технические HTTP-коды в тексте ошибки
для пользователя заменены простым объяснением.

RED:6 backend и7 UI случаев до реализации. Дополнительно независимое review нашло
1 Major: потерянный ответ уже зафиксированного begin_delete оставлял устаревшего
владельца в памяти. SQL RED воспроизвёл4 оставшихся общих файла после двух DELETE.
Исправление согласует неопределённые попытки с durable deletion_state перед
проверкой ссылок: ACTIVE сохраняется, PENDING/отсутствующий исключается,
ошибка чтения останавливает очистку. Ссылки живых current-записей вычисляются один
раз на попытку; повторная сериализация всех рейтингов на каждый файл исключена.
Повторное read-only review: **PASS0 Critical/0 Major/0 Minor**, независимый repro GREEN.
Reviewer не запускал SQL параллельно исполнителю; его PASS не прибавлены к итогу.

Relevant **479 PASS/0SKIP =434 Python +45 Node**;46 SQL и14 process probes включены.
Новые16 Python cases:15 SQL +1 artifact. Проверены start/delete race, конкурентный
одинаковый key, key/check rollback, shared files двух вариантов и разных групп,
CORPUS, сбои mark/unlink/progress/final TX, commit ambiguity, restart/retry,
сохранение ACTIVE после отката и fail-closed неизвестного владельца. Отдельный
seed acceptance-only snapshot проверяет очистку известных текущему приложению
файлов после неуспешного сохранения результата; это синтетическое окно, не реальный
производственный сбой. Upgrade/ограничения/downgrade и прежние SQL failure windows
повторно пройдены. Прежний широкий legacy suite не повторялся и не объявляется зелёным.
Ruff47/check/format, offline wheel с4 точными UI-assets,21/23 baseline SHA и
approved mockup SHA PASS. Shared venv и исходный checkout не менялись.

Браузер: synthetic fixture,1280×720, светлая тема. Отмена и Escape не удаляют;
первый DELETE_FAILED не показан успехом; reload сохранил повтор того же ID;
явный retry завершён. Родитель удалён,22 варианта доступны; у открытого варианта
загрузились21 видимое изображение, control118/rank18 сохранён. Удаление единственной
записи группы вернуло список групп. BUSY и двойной клик проверены Node/HTTP,
не отдельным браузерным прогоном. Приватные screenshot/checks сохранены вне Git;
реальный корпус/SDK, network trace, мобильный viewport и новые темы не проверялись.

Закрыты044–050, всего31/57 полностью проверенных строк. Неотмеченные общие
004–018/023–028 требуют отдельной сверки полноты; наличие кода не закрывает их
автоматически. Далее — оставшиеся общие контракты, runtime execution package052,
итоговая сверка053–054 и отдельные corpus replay/ML/приёмка055–057. Template
runtime-profile сохраняет UNKNOWN; активация, commit/push/merge не выполнялись.


Очистка текущего продолжения23октября подтверждена: owned PostgreSQL/tmpfs и
временные credentials удалены, synthetic UI-сервер остановлен и вкладка закрыта.
Других работающих контейнеров не было; Colima возвращена в исходное остановленное
состояние. VM-диск/volumes не удалялись.31 отметка tasks и релевантные статические
проверки выполнены; исходный checkout и private source не редактировались.


## Продолжение23октября: общие контракты и итоговая model-free сверка

STANDARD, продолжение утверждённой реализации. Superpowers/executing-plans/TDD,
ponytail и APoSD mini: достаточны существующие immutable nail_contracts/Selection/
ranking values и plain snapshots с защитными копиями; дополнительные DTO-классы
или слои ради соответствия именам файлов не добавлены. APoSD mini реально прочитан,
SHA сверён с manifest commit893a88a6fce3a80c565bf39ac65021b43a8b2990; full не использован.

Ruling: итоговая сверка004–018/023–028 выполняется по существующему поведению,
а не повторной реализацией уже проверенных блоков. Пустой scaffold004 не создаётся
повторно поверх работающего worker: его импортная безопасность проверена. Типы
RGB/regions/vectors, Selection и Match/Ranking остаются в существующих core-модулях;
HTTP DTO — снаружи. Цена ошибочного решения — пропущенный контракт; покрытие
замыкают boundary/validation и независимые schema-response тесты.

Новый test_stand_openapi.py сверяет фактические HTTP-ответы всех11 операций с
утверждённым OpenAPI, а не со схемой из реализации. Проверены required/null/enums,
JPEG/PNG и MIME, accepted/completed replay, Check/Status/health/errors, results
COMPLETE/PARTIAL, Candidate, MaskSelection, страницы SQL history и empty204.
jsonschema>=4.23,<5 добавлен только в dev-группы. Установлен в отдельный временный
каталог /private/tmp/stand-contract-deps; shared .venv и runtime dependencies не
менялись. Начальная cache-проба не подошла по ABI rpds, она не засчитана за RED.

Поведенческий RED:3 случая дублированных scalar query и2 JSON representation.
Повтор combination раньше молча давал200, повтор limit/cursor/root мог выбирать
последний scope. Теперь неоднозначная одиночная величина даёт422 INVALID_REQUEST.
Пересчёт раньше принимал text/plain и UTF-16 как202; application/json и явный
UTF-8 теперь проверяются до acceptance. Новых операций или кодов ошибок нет.

[Карта48 Gherkin](acceptance-evidence.md) сопоставляет каждый исходный заголовок
с существующим тестом. Ссылки и имена функций проверены. Gherkin runner не
запускался, исходные @not_executed не переписаны. Реальные corpus checksums/542 READY,
модели, ресурсы и frozen replay помечены частичными/невыполненными. В частности,
общий контракт пустого назначения остаётся предметом055; проверенный EXCLUDED
с пустыми pairs/null scores не объявлен доказательством полного replay.

Итог **490 PASS/0SKIP =445 Python +45 Node**,47 SQL/14 process probes включены.
Это указанный relevant набор, а не весь legacy-репозиторий. Ruff48/check/format,
offline wheel4 точных assets,21/23 source SHA и approved preview SHA PASS;
pyproject delta теперь включает только test-dev jsonschema в дополнение к прежним
multipart/package-data; baseline не переписан. Сохранилось Starlette/httpx warning.
Новых UI-изменений/браузерного прогона не было; прежнее browser evidence сохранено.

Один независимый reviewer: предварительно86PASS/1SQLskip для foundation/API;
после итоговых дополнений10OpenAPI PASS/1SQLskip, **PASS0/0/0**. SQL/process reviewer
не запускал; его проверки перекрываются с490 и к итогу не прибавлены. Reviewer
подтвердил достаточность закрытия foundation и053/054 в границах model-free.

[README](../../README.md) и [quickstart](quickstart.md#запуск-и-штатное-завершение)
описывают MVP_MODE=stand, loopback, обязательные private Settings/profile/grant,
Ctrl+C и cleanup/restart. Реальная команда не исполнялась; выбор режима и lifecycle
проверены fake composition/process. [Входы реального запуска](execution-readiness.md)
перечисляют конкретные UNKNOWN и порядок подготовки; произвольные пределы не заданы.

Закрыты ранее частичные004–018/023–028 и053–054, всего **53/57**. Это проверка
соответствия уже написанного кода, не повтор тех же задач и не процент готовности.
Остались052 — конкретный private runtime package;055 — разрешённый corpus replay;
056 — разрешённая Mac/ML/ресурсная проба;057 — итоговое review реального evidence
и приёмка владельцем. Реальный профиль/активация, commit/push/merge не выполнялись.
Владельцу задан вопрос о частном контуре и согласованных лимитах; секреты не запрошены.


Очистка текущего продолжения23октября подтверждена: owned временный PostgreSQL,
tmpfs и credentials удалены; других работающих контейнеров не было. Colima
возвращена в исходное остановленное состояние без удаления VM-диска/volumes.
Проверены187 актуальных локальных ссылок,48 заголовков/test nodes,53 отметки
задач, таблицы/fences/маркеры и diff-check. Shared .venv не менялась; временный
каталог test-only jsonschema сохранён для повторяемости. Real runtime не запускался.


## Продолжение23октября: подготовка нового частного окружения052

Владелец выбрал новое окружение в ответе на вопрос о runtime. STANDARD:
подготовка конфигурации и dependency fix, без нормативного выбора лимитов.
Созданы private root/config/model/runtime/artifacts/corpus-assets/data/logs и
независимый Python3.12.14 с35 базовыми distributions. Конфиги600, каталоги700,
пароль случайный64hex и в чат/репозиторий не выводился. Shared .venv не менялась.
Выбраны loopback8001/54331, свободные в момент проверки; это не резервация портов.

Compose содержит отдельные target/volume, ранее использованный imageID,
pull_policy never и DB256MiB/1CPU/128pids. Реальные БД/volume/миграция не создавались.
Полная конфигурация с секретами не выводилась; docker-compose config --quiet PASS.
Docker compose plugin отсутствует, использован установленный standalone CLI.

Профиль остаётся TEMPLATE_NOT_RUNNABLE. Заполнены каталоги, database_target и
94-file code inventory с SHA; code/model identity digest вычислены по действующему
контракту. Это не проверка весов. Отдельный owner grant не создавался. Локальный
preparation-report фиксирует права, pip check, hashes/profile SHA и отсутствие
ML SDKs. Проверка реального draft environment остановилась STAND_NOT_READY до
создания SQL engine или child. Модельные вызовы/сетевой replay не выполнялись.

Новая venv выявила дефект, скрытый dev-окружением: импорт stand_composition
требовал httpx через nail_build_composition/nail_ml_adapters. Новый стандартный
unittest в base-only install сначала FAILED на невозможности достичь admission,
после переноса httpx>=0.28,<1 в runtime dependencies — PASS. Из двух dev-групп
дубликаты удалены. Test не требует pytest/ML и проверяет отсутствие SQL/child.
Связанный pytest набор20PASS/1SQLskip, Ruff нового теста/check/format PASS;
независимое review PASS0/0/0. Оно не инспектировало секреты/privatevenv; отдельная
проверка исполнителя выполнена новой venv. Предыдущие490 — исторический полный
relevant прогон, после изменения packaging SQL/process/весь набор не повторялись.

Физическая RAM16GiB подтверждена отдельной read-only системной пробой; это не
измерение расхода моделей. Лимиты и реальные corpus/model/localization/runtime
pins не придуманы. [Входы и фактическое состояние](execution-readiness.md).
Task052 частична, счёт **53/57** сохранён.055/056/057 открыты. Реальная активация,
commit/push/merge не выполнялись. Подготовка сделана один раз, новую задачу
счётчика журнала не создавали.


## Продолжение23октября: новый PostgreSQL и metadata bindings

Владелец сообщил «Разрешаю» после подготовки нового окружения. Исполнитель
ограничил действие запуском отдельной БД, DDL на ней и read-only поиском metadata;
точный ML-profile grant этим сообщением не создавался. STANDARD, реализация
допущенной инфраструктуры; нормы/лимиты/численное поведение не менялись.

Первый запуск инструментальной операции не исполнился: automatic permission
review истёк по времени. Разрешённый один повтор выполнен успешно, не обходом
отказа по риску. Создан только новый local-photo-stand project с собственным
persistent volume, loopback54331,256MiB/1CPU/128pids, pinned existing image и
pull never. Проверены ownership labels/image/port/mount, точные DB/user и пустой
public до DDL. Рабочие и прежние тестовые БД не затрагивались.

В новом base-only окружении stdlib test загрузки миграционного графа дал RED:
0005 импортирует pgvector, которого нет в декларации. Добавлен pgvector>=0.4,<1,
установлен по прежнему constraints pin0.5.0 с numpy, без ML SDKs. GREEN2unittest;
связанный pytest24PASS/2SQLskip. Пропуски относятся к прежним временным fixtures:
новая постоянная БД не подставлялась в STAND_TEST_DATABASE_URL. Независимое
packaging review PASS0/0/0; исполнитель отдельно проверил реальную новую БД.

Штатная Alembic-цепочка0001–0011 выполнена полностью, без поддельного stamp.
Head0011_local_test_stand_v1, vector extension установлен.42 таблицы всего:
9stand и33 базовых/служебных из прежней цепочки.9stand пусты; сверены columns,
types, nullable, checks/FKs и uniqueactive index. Синтетическая receipt-запись
прочитана и rollback подтверждён. Миграция не откатывалась; private volume сохраняется.

Metadata discovery ограничен собственными прежними путями и малыми JSON,
без изображений/весов/векторных частей. Обнаружен один root с3 manifest identity,
совпавшими с MODEL_PINS, он привязан без копирования и изменения файлов.
Первичный ограниченный поиск index пропустил документированное место; затем
использован точный locator approved unified-674 report. Индекс22parts/674/542
закреплён SHA, ledger хеширован потоково; проверены наличие/private modes/размеры
частей.3082regions/9246vectors — сведения индекса, не новый read-back тела корпуса.
Ни load_catalog со всеми частями, ни numeric replay/ML не выполнялись.
Исторические localization maps имеют отсутствующий runtime_profile; целиком
работоспособный профиль локализатора не восстановлен по догадке.

Статус частного окружения DATABASE_READY_ML_BLOCKED,37base distributions.
Профиль остаётся TEMPLATE_NOT_RUNNABLE; authorization отсутствует. Нужны localizer/
processing/runtime/claims, resource ceilings/time budgets и corpus assets binding.
052 остаётся частичной,53/57 отметок сохранены;055/056/057 открыты. Grant старых
запусков не заимствован. Изменён только packaging, не scoring/models/ФТ.
БД оставлена healthy для продолжения; Colima не останавливалась, volume не удалён.
Полный релевантный490 после этого изменения не повторялся; не добавлять отдельные
прогоны к тому старому итогу. Commit/push/merge не выполнялись.


## Продолжение23октября: зависимости ML и размер lock-файла

Установлены SDK в отдельную частную Python3.12.14: torch2.13.0,
torchvision0.28.0, transformers4.44.2, numpy2.2.5, lang-sam0.2.1 и sam-2 1.0.
Оба VCS revision совпали с исходным manifest. OpenCLIP3.3.0 подобран resolver
вместе с остальными зависимостями; это новый закреплённый runtime, а не прежняя
среда локализатора. Всего104 distributions. Exact versions, pip reports и VCS
commits сохранены приватно. Shared .venv не менялась.

pip check и импорты SDK прошли в subprocess с запрещёнными socket connect и
HF/Transformers offline. Конструкторы моделей и inference не вызывались;
веса, MPS и численная совместимость этим не проверены. Конфигурации DINOv2 и
SigLIP используют классы, доступные в закреплённом Transformers. Private code
inventory и SHA чернового профиля обновлены после изменения реализации.
Runtime environment привязан по SHA,2bootstrap unittest в новой среде PASS.

Обнаружен воспроизводимый дефект preflight: фактический dependency lock172505
bytes превышал общий control cap64KiB. Для lock введён отдельный предел1MiB;
config/runtime_profile сохраняют64KiB, SHA/size/fingerprint checks сохранены.
TDD: допустимый lock сначала FAIL, после исправления PASS; oversized и tampered
lock отклоняются. Связанный итог32PASS/1SQLskip. Независимое read-only review:
0Critical/0Major/0Minor, отдельные2теста PASS. Ruff/check/format и diff-check PASS.

052 остаётся частичной,53/57. Прежний runtime_profile локализатора отсутствует;
нужны новый manifest под установленный inventory, processing/claims bindings,
согласованные ресурсные лимиты и corpus assets. Профиль TEMPLATE_NOT_RUNNABLE,
точный owner grant не создан.055/056/057 открыты. Установка SDK не означает
прохождение этих этапов. Приложение/worker/ML не запускались, БД не менялась.


## Продолжение23октября: полный неподписанный профиль

052 завершена как подготовка,54/57 строк tasks. [Профиль и предложение лимитов](quickstart.md#подготовленный-профиль-23октября-ожидает-допуска).
Статические checksums моделей/локализатора и все bindings проверены; веса не
десериализованы. Кандидат SHA `aabf27a11067b0d0c71323c19459e6aa4a665d6383ece13acbfb9b548037e6b7`. Authorization отсутствует,
active environment остаётся на TEMPLATE_NOT_RUNNABLE. Лимиты только предложены
по историческому bounded package;055/056/057 не исполнялись и остаются открытыми.

Изображения найдены по каноническим относительным ссылкам frozen root:
6654 файла/326.5MiB скопированы в private root, SHA read-back PASS,542 original
input SHA совпали. Исторические checkpoint locators не использованы как источник.
Metadata-prefix проверка22 частей и их streaming SHA выполнены; численные
значения frozen shards не десериализовывались в этом шаге. В начале исследования
исполнитель ошибочно читал исходные JSON-экспорты целиком для схемы; это включило
их vector fields. После замеченной ошибки использованы только metadata prefixes.
Численный replay и ML не выполнялись. Ошибка учтена без переобозначения её
metadata-only evidence.

Обнаружены и исправлены два integration дефекта: source.catalog_photo_id не
учитывался reader; legacy image paths не подходили safe file/HTTP refs.
Преобразование image refs скрыто в catalog adapter, frozen bytes/IDs/vectors
не менялись. Общий реестр отклоняет разные refs на один token. Два основных
регрессионных теста и найденная review коллизия прошли RED→GREEN.
Related47PASS/1SQLskip, повторное review после Major PASS0/0/0 с15 catalog PASS.
Прежний полный490 не повторялся и не суммируется с этими прогонами.
APoSD mini, upstream commit893a88a6fce3a80c565bf39ac65021b43a8b2990:
решение о хранении refs остаётся в адаптере, домен/API не получают файловые пути.
Проверены Ruff/format/diff-check; исходная .venv не менялась, БД не менялась.


## Продолжение23октября:055 PASS,056 остановилась доML

FULL по SRC-105/106. [Точный ход, результаты и причина](quickstart.md#ограниченный-прогон-23октября).
055:70 полных порядков/37940 строк, scores/assignments/ordinals exact,
source pins unchanged,26.35с; без ML/SQL/network. EXCLUDED при отключении всех
кандидатов и отказ пустого assignment input проверены раздельно.055 закрыта,
55/57.056: один INITIAL FAILED/WAITING доML из-за запрета setuid /bin/ps в OS
sandbox. После stop SQLFAILED/SAVED/cleanupCONFIRMED, worker/server закрыты,
lease проверки PASS, grant отозван. Ресурсных измерений моделей нет.
Model-free исправление SB допускает только системныйps вне sandbox; sockets
Внешние sockets Python/child по-прежнему EPERM, observerOK. Тестовый runner исправлен,
3grant unittest RED→GREEN; review2Major+Minor исправлены, повторное review
Major не нашло, последнийMinor раннегоPASS самопроверен. Нативная повторная
попытка не выполнялась.19related unitPASS. Не считать056/057 выполненными.
Профиль/код приложения не менялись; повторный INITIAL требует отдельного допуска
после исчерпанной разовой попытки. Полные приватные отчёты в Git не записаны.


## Продолжение23октября: исправлен bootstrap после повтор056

По SRC-107 повторный INITIAL завершился FAILED доML; read-back
FAILED/SAVED/cleanupCONFIRMED, server/worker остановлены, leases освобождены,
grant отозван. Причина: повторный src в sys.path давал inventory105 вместо104.
Worker исправлен без ослабления точной сверки; регрессия RED→GREEN,
3unittest PASS,55related PASS/15SKIP и отдельные14process PASS. Независимое
review0/0/0. Новый профиль прошёл изолированную проверку сборки доML;
SDK/веса не загружались. [Результат, SHA и следующий допуск](quickstart.md#повтор056-и-исправление-запуска-worker-23октября).
055 PASS,55/57;056/057 открыты. Новый SHA требует отдельного утверждения,
active environment TEMPLATE_NOT_RUNNABLE, grant отсутствует. Третьей попытки нет.


## Текущий итог056 —23октября

Один реальный INITIAL и один перерасчёт завершены: обе записи
COMPLETED/OK/SAVED/cleanupCONFIRMED по SQL после stop. Проверены14 выдач каждого
результата, исходник сохранён, история содержит два связанных варианта.
Pins совпали, grant отозван, процессы/leases/порт освобождены. Первоначальный
HTTP client timeout преодолён чтением готового INITIAL без повторной обработки.
[Числа, ограничения и review](quickstart.md#успешный-цикл056-23октября).
056 закрыта,56/57;057 и пользовательская приёмка остаются открытыми.
Active environment TEMPLATE_NOT_RUNNABLE. Нового ML-допуска нет.


## Проверки перед сохранением в Git —24октября

По поручению владельца подготовлен локальный коммит реализации и документов
в codex/local-test-stand.057 остаётся открытой; commit не означает приёмку,
постоянную активацию, push или merge.

Свежий прогон:406pytest PASS/44SQL SKIP/3deselected; вынесенные3MinimalStandRuntime
прошли отдельно через private Python -I/unittest. Дополнительно45Node PASS,
Ruff check/format57файлов PASS и git diff --check PASS.14изолированных process
probes включены в pytest; ML, рабочая БД и новый SQL-прогон не запускались.

Общая .venv не содержит python_multipart, поэтому первый совместный прогон
дал1environment failure при subprocess -I (PYTHONPATH игнорируется). Повтор с
--ignore при явном shellglob не исключил файл и повторил тот же отказ. Итоговый
набор разделён по окружениям через -k 'not MinimalStandRuntime' и отдельный
unittest; исходники/ожидания не менялись, shared .venv не менялась.

Проверены104изменённых/новых файлов, около2.47MB: нет binary assets/весов/
изображений/env/частных логов. Поиск секретов указал только на синтетические
DSN в test_stand_composition.py; реальные credentials в commit не включаются.
Все94source pins профиля совпадают с текущими файлами. Данные, модели, private
profile/grant и временные launchers остаются вне Git.

Перед staged-check у новой миграции0011 удалены концевые пробелы SQL literal;
лексемыSQL до/после совпали. Миграция не входит в94runtime code pins.
Это форматирование не меняетDDL и не требует повторного применения миграции.
