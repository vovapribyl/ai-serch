# Задачи реализации стенда

2026-10-23. План утверждён по SRC-102; [подтверждение](approval.md). Реализация IN_PROGRESS.
Отметка [x] означает полностью проверенную строку; evidence — в [прогрессе](implementation-progress.md).
Входы: [spec](spec.md), [plan](plan.md), [data-model](data-model.md),
[контракты](contracts/application.md), [OpenAPI](contracts/openapi.json).

Номера 001… — локальные строки, не новое пространство T-*. Метки UC-012…
переиспользуют канонические UC вместо US*. Это адаптация Spec Kit к AGENTS,
как в feature 001. [P] касается независимых файлов после prerequisite004;
он не разрешает дополнительных агентов или одновременные правки shared modules.
Пути модулей заданы относительно корня; карта компонентов — в plan.md.

Каждая логика следует RED→GREEN→REFACTOR. RED подтверждает отсутствие поведения,
не ошибку импорта. Проверки архитектурных границ могут сразу пройти:
искусственное нарушение ради RED не требуется. Можно подготовить plain сигнатуры для теста, но нельзя
реализовать поведение до нужного RED. Test DB/process/ML steps отдельно gated.


## Фаза 1. Входы и безопасный старт

- [x] 001 Сверить source-manifest.json и SHA выбранного preview.html; зафиксировать утверждение исходных ФТ/HLD/plan и право на реализацию в specs/002-local-test-stand/README.md. Без него остановиться до продуктового кода.

- [x] 002 Проверить checkout/worktrees/dirty и выбрать изоляцию, сохранив чужие изменения; записать рабочую ветку и baseline в specs/002-local-test-stand/README.md. Новая ветка только при начале реализации, prefix codex/.

- [x] 003 Подготовить перечень test DB/fake-process/ML допусков и подтверждённые существующие runtime-limits в specs/002-local-test-stand/quickstart.md; неизвестные значения не превращать в defaults. Основание: FR-109, FR-110, FR-111, FR-112.

- [x] 004 Подготовить только согласованные сигнатуры plain DTO/портов без поведения в src/product_search/search/stand_contracts.py и src/product_search/search/stand_ports.py, чтобы RED не был ошибкой импорта; fixtures синтетические в tests/helpers/stand_fixtures.py. Для будущих import-проверок подготовить пустой import-safe scaffold src/product_search/infrastructure/stand_worker.py без запуска и поведения.

## Фаза 2. Общие контракты и инфраструктура

- [x] 005 [P] RED — написать tests/test_stand_contracts.py: один вход JPEG/PNG<=20971520 байт, decoded<=2359296 pixels, <=10 областей, finite vectors/scores, immutable Selection, обязательные nullable поля; наблюдать отказ по поведению. Основание: FR-091, FR-094, FR-095, FR-102, FR-114.

- [x] 006 GREEN — реализовать в src/product_search/search/stand_contracts.py DTO/валидацию, enum/state и Selection: уникальные ordinal>0, >=1 query region для recalc, пустой override допустим. Не менять контракты ради теста. Основание: FR-091, FR-094, FR-095, FR-102, FR-114.

- [x] 007 REFACTOR — упростить src/product_search/search/stand_contracts.py при проходе tests/test_stand_contracts.py. Основание: FR-091, FR-114.

- [x] 008 [P] Проверка границ — tests/test_stand_boundaries.py: core не импортирует src/product_search/web/infrastructure/FastAPI/ORM/SDK, порты принадлежат приложению, main/worker импорт не запускает ML/БД/процессы. Основание: FR-110.

- [x] 009 GREEN — закрепить роли в src/product_search/search/stand_ports.py; plain snapshots/results/ошибки без ORM/tensor/PID; сборку оставить src/product_search/main.py и будущему src/product_search/infrastructure/stand_worker.py. Основание: FR-110.

- [x] 010 REFACTOR — проверить src/product_search/search/stand_ports.py и tests/test_stand_boundaries.py с минимальными зависимостями. Основание: FR-110.

- [x] 011 [P] RED — tests/test_stand_catalog.py и tests/test_stand_artifacts.py: read-only22 shards<=41943040 байт каждый, duplicate source_row/profile/digest отказ, shared uses, атомарная публикация file-before-metadata. Основание: FR-090, FR-100, FR-101, FR-111.

- [x] 012 GREEN — src/product_search/infrastructure/stand_catalog.py и src/product_search/infrastructure/stand_artifacts.py: frozen manifest, scope CORPUS read-only, safe refs, файлы 600/директории 700, источник source_row по manifest/digest; без raw paths в API. Основание: FR-090, FR-100, FR-101, FR-111.

- [x] 013 REFACTOR — src/product_search/infrastructure/stand_catalog.py, src/product_search/infrastructure/stand_artifacts.py; повторить tests/test_stand_catalog.py и tests/test_stand_artifacts.py без реальных фото. Основание: FR-090, FR-111.

- [x] 014 RED — tests/test_stand_repository.py (fake TX): keys/FKs и 9 таблиц data-model.md, global idempotency, неизменные group snapshots, parent без FK, rollback при failed accept, durable delete_plan до снятия uses и restart между шагами cleanup; интеграционную часть только по test DB допуску. Основание: FR-105, FR-106, FR-108, FR-117.

- [x] 015 GREEN — src/product_search/infrastructure/stand_repository.py и проект миграции migrations/versions/local_test_stand_v1.py:9 stand_* таблиц, короткие TX, единичный QUEUED/RUNNING, asset uses XOR check/query. Не применять миграцию без отдельного DB допуска. Основание: FR-105, FR-106, FR-108, FR-117.

- [x] 016 REFACTOR — src/product_search/infrastructure/stand_repository.py и migrations/versions/local_test_stand_v1.py; после допуска доказать upgrade/rollback на выделенной test DB. Основание: FR-106, FR-108.

- [x] 017 RED — написать tests/test_stand_jobs.py и gated tests/test_stand_jobs_process.py (051 запускает уже подготовленный набор): один active job, BUSY, cleanup UNCONFIRMED закрывает старт, monotonic deadlines, неизвестный owner/stale observations, restart без auto-resume; fake clock/process. Проверить missing/nonfinite/неположительные limits, превышение ceilings и неверные pins до запуска; отсутствие import side effects у worker scaffold. Основание: FR-102, FR-104, FR-105, FR-109, FR-110, FR-112.

- [x] 018 GREEN — src/product_search/infrastructure/stand_jobs.py, src/product_search/infrastructure/stand_worker.py, src/product_search/infrastructure/stand_runtime.py: process host, общий guard start/delete, owner checks и фазы lifecycle.md; валидировать полноту/пределы runtime package и pins по RED 017, неизвестный допуск закрыт. Основание: FR-102, FR-104, FR-105, FR-109, FR-110, FR-112.

- [x] 019 REFACTOR — src/product_search/infrastructure/stand_jobs.py, src/product_search/infrastructure/stand_runtime.py: не подменять факт освобождения ресурсов state=COMPLETED; повторить tests/test_stand_jobs.py. Основание: FR-104, FR-109, FR-112.

## Фаза 3. UC-012 — новое фото / P1

Независимая проверка: один fake-запрос →14 полных рейтингов →2 выдачи и control.

- [x] 020 [UC-012] RED — tests/test_stand_ranking.py:7 комбинаций×2 формулы, одно назначение, полный порядок 542, >=1 source region, empty assignment по старому контракту, tie-break, frozen old ordinals после sparse selection. Основание: FR-093, FR-094, FR-095, FR-097, FR-098.

- [x] 021 [UC-012] GREEN — src/product_search/search/stand_ranking.py: reuse проверенного численного ядра без перенормализации; полный список, finite score, место control отдельно; не восстанавливать полный ранг из старого top-10. Основание: FR-093, FR-094, FR-095, FR-097, FR-098.

- [x] 022 [UC-012] REFACTOR — src/product_search/search/stand_ranking.py при parity tests/test_stand_ranking.py; сохранить обе формулы и предыдущий service API. Основание: FR-095.

- [x] 023 [UC-012] RED — tests/test_stand_application.py: validation/admission/receipt до worker, invalid control не меняет ranking, accept/save failures, COMPLETE+history FAILED, PARTIAL/NO_NAILS, ошибки/cleanup отдельно. Основание: FR-091, FR-092, FR-094, FR-099, FR-102, FR-104, FR-105, FR-106, FR-109.

- [x] 024 [UC-012] GREEN — src/product_search/search/stand_application.py: оркестратор проверки и immutable current result registry; атомарная фиксация выбора, Match/Ranking целиком, current data раньше persisted истории. Основание: FR-091, FR-092, FR-094, FR-099, FR-102, FR-104, FR-105, FR-106, FR-109.

- [x] 025 [UC-012] REFACTOR — src/product_search/search/stand_application.py без переноса правил в SQL/HTTP; повторить tests/test_stand_application.py и boundary tests. Основание: FR-105, FR-106.

- [x] 026 [UC-012] RED — tests/test_stand_api.py: status, POST/check/results/candidate/assets, health legacy, no-store/MIME, 400/413/415/422, чужой asset404, control rank1/10/18 и full0/1/9, partial vs unsaved COMPLETE. Основание: FR-090, FR-091, FR-092, FR-093, FR-094, FR-095, FR-097, FR-098, FR-099, FR-100, FR-101, FR-102, FR-104, FR-105, FR-106, FR-109, FR-110.

- [x] 027 [UC-012] GREEN — src/product_search/web/stand_api.py и src/product_search/web/stand_schemas.py, src/product_search/main.py: HTTP mapping по contracts/openapi.json; фото bytes проверяются до ML; MVP_MODE=stand явно, только 127.0.0.1, никакого автоматического cutover. Основание: FR-090, FR-091, FR-092, FR-093, FR-094, FR-095, FR-097, FR-098, FR-099, FR-100, FR-101, FR-102, FR-104, FR-105, FR-106, FR-109, FR-110.

- [x] 028 [UC-012] REFACTOR — src/product_search/web/stand_api.py, src/product_search/web/stand_schemas.py при проходе tests/test_stand_api.py; параметры response nullable согласованы с OpenAPI. Основание: FR-102, FR-106.

- [x] 029 [UC-012] RED — tests/stand_ui_search.test.mjs: логика пустого/загруженного фото,1/2 комбинаций,2/4 списков, busy/refresh/UNCONFIRMED; helper tests/helpers/run_stand_fixture.py только с fake backend. Основание: FR-091, FR-093, FR-096, FR-097, FR-098, FR-099, FR-100, FR-101, FR-103, FR-104, FR-105.

- [x] 030 [UC-012] GREEN — src/product_search/web/static/stand/index.html, src/product_search/web/static/stand/styles.css, src/product_search/web/static/stand/app.js, src/product_search/web/static/stand/api.js: перенести композицию/токены выбранного preview.html по contracts/ui.md, данные из API; не копировать widget shell, demo фото и CDN. Основание: FR-091, FR-093, FR-096, FR-097, FR-098, FR-099, FR-100, FR-101, FR-103, FR-104, FR-105.

- [x] 031 [UC-012] REFACTOR/визуальная проверка — src/product_search/web/static/stand/app.js, styles.css и index.html; открыть fake-сборку и сравнить с исходным preview.html на одном viewport/теме, сохранить screenshots/trace в private output; обход фокуса и модальные окна. Основание: FR-096, FR-100, FR-101, FR-103.

## Фаза 4. UC-013 — выбор и пересчёт / P2

Независимая проверка: seeded vectors →новый вариант;0 model/crop calls.

- [x] 032 [UC-013] RED — tests/test_stand_recalculation.py: full selection, query>=1, unique photo IDs/ordinals, [] override исключает, отсутствие override включает все; key fingerprint order-independent, base/kind конфликт. Основание: FR-113, FR-114, FR-115, FR-116.

- [x] 033 [UC-013] GREEN — src/product_search/search/stand_application.py, src/product_search/search/stand_contracts.py и src/product_search/web/stand_api.py: новый вариант с parent/root, прежние frozen inputs/control, >=1 включённый query region; 409 при missing vectors, никаких model/crop calls. Основание: FR-113, FR-114, FR-115, FR-116.

- [x] 034 [UC-013] REFACTOR — те же src/product_search/search/stand_application.py и src/product_search/web/stand_api.py; tests/test_stand_recalculation.py подтверждает исходные рейтинги после возврата полного выбора. Основание: FR-115, FR-116.

- [x] 035 [UC-013] RED — tests/stand_ui_masks.test.mjs: черновик/отмена, checkbox≠overlay, отказ до 202 сохраняет выбор, потеря ответа использует прежний key, EXCLUDED доступен для включения. Основание: FR-100, FR-101, FR-103, FR-113, FR-114, FR-115.

- [x] 036 [UC-013] GREEN — src/product_search/web/static/stand/app.js, src/product_search/web/static/stand/api.js: окна выбора и recalc по карте v0.3; после 202 закрыть окно/заблокировать приложение, поле control и список старых вариантов не мутировать. Основание: FR-100, FR-101, FR-103, FR-113, FR-114, FR-115.

- [x] 037 [UC-013] REFACTOR/браузер — src/product_search/web/static/stand/app.js и tests/stand_ui_masks.test.mjs; проверить исходные номера и повторное включение без ML. Основание: FR-113, FR-116.

## Фаза 5. UC-014 — история / P2

Независимая проверка: seeded группы/ошибки/restart читаются без вычислений.

- [x] 038 [UC-014] RED — tests/test_stand_history.py: группы/записи по 20,max100, cursor mode/root, удалённый root, missing files/части, ошибка чтения, завершённый и прерванный restart без вычислений. Основание: FR-107, FR-112, FR-117.

- [x] 039 [UC-014] GREEN — src/product_search/infrastructure/stand_repository.py, src/product_search/search/stand_application.py, src/product_search/web/stand_api.py: два режима GET /api/photo_check, current registry precedence, persisted fallback, доступность variants без live parent; незавершённое после restart INTERRUPTED. Основание: FR-107, FR-112, FR-117.

- [x] 040 [UC-014] REFACTOR — src/product_search/infrastructure/stand_repository.py и tests/test_stand_history.py; границы страниц не скрывают варианты, GET не вызывает ranking/ML. Основание: FR-107, FR-112, FR-117.

- [x] 041 [UC-014] RED — tests/stand_ui_history.test.mjs: группа больше страницы, root_deleted,0 groups, PARTIAL/FAILED и отсутствие файла без ложного успеха. Основание: FR-107, FR-112, FR-117.

- [x] 042 [UC-014] GREEN — src/product_search/web/static/stand/app.js, src/product_search/web/static/stand/api.js: группы/страницы, открытие record и восстановление конкретного выбора/условий без новых computations. Основание: FR-107, FR-112, FR-117.

- [x] 043 [UC-014] REFACTOR/браузер — src/product_search/web/static/stand/app.js и tests/stand_ui_history.test.mjs на seeded сохранённых группах. Основание: FR-107, FR-117.

## Фаза 6. UC-015 — удаление / P3

Независимая проверка: seeded родитель/варианты/общие файлы и retry cleanup.

- [x] 044 [UC-015] RED — tests/test_stand_delete.py: delete/start race, два варианта и common assets, last group cleanup, GET404≠delete complete, retry after failure/restart с сохранённым delete_plan, old key tombstone. Основание: FR-108, FR-111, FR-117, FR-105.

- [x] 045 [UC-015] GREEN — src/product_search/search/stand_application.py, src/product_search/infrastructure/stand_repository.py, src/product_search/infrastructure/stand_artifacts.py и src/product_search/web/stand_api.py: pending cleanup, check hides before cleanup, refs сохраняются до безопасного release,204 только по завершении,500 при повторном сбое. Основание: FR-108, FR-111, FR-117.

- [x] 046 [UC-015] REFACTOR — src/product_search/search/stand_application.py и tests/test_stand_delete.py; corpus/read-only и файлы остальных проверок прежние. Основание: FR-108, FR-111, FR-117.

- [x] 047 [UC-015] RED — tests/stand_ui_delete.test.mjs: подтверждение, BUSY, DELETE_FAILED, безопасный повтор, варианты после удаления root. Основание: FR-108, FR-117.

- [x] 048 [UC-015] GREEN — src/product_search/web/static/stand/app.js, src/product_search/web/static/stand/api.js: удалить только выбранную запись, честный результат и обновление страниц; не объявлять успех по одному GET404. Основание: FR-108, FR-117.

- [x] 049 [UC-015] REFACTOR/браузер — src/product_search/web/static/stand/app.js и tests/stand_ui_delete.test.mjs; сверить карту состояний и не потерять фокус после закрытия окна. Основание: FR-108, FR-117.

## Фаза 7. Интеграция и допуски

- [x] 050 После отдельного test DB допуска выполнить tests/test_stand_repository.py integration: migration upgrade/rollback, concurrent idempotency, key+check TX и file/metadata failure windows; evidence в specs/002-local-test-stand/quickstart.md. Основание: FR-105, FR-106, FR-108, FR-117.

- [x] 051 После fake-process допуска выполнить подготовленные в 017 tests/test_stand_jobs_process.py; любой выявленный дефект исправлять RED→GREEN→REFACTOR: потеря родителя, живой child, owner identity, timeout/stop/cleanup без SDK; evidence в specs/002-local-test-stand/quickstart.md. Основание: FR-104, FR-109, FR-110, FR-112.

- [x] 052 Проверить уже реализованную в 017–019 валидацию src/product_search/infrastructure/stand_runtime.py; подготовить конкретный execution package/модельные pins и описать профиль в specs/002-local-test-stand/quickstart.md; реальный запуск только после отдельного owner допуска. Основание: FR-090, FR-109, FR-110.

- [x] 053 Сверить реализацию с contracts/openapi.json и запустить весь model-free stand/regression suite, сверить 48 Gherkin с evidence в specs/002-local-test-stand/coverage.md; не отмечать NOT_EXECUTED выполненным по наличию файлов. Основание: FR-090, FR-091, FR-092, FR-093, FR-094, FR-095, FR-096, FR-097, FR-098, FR-099, FR-100, FR-101, FR-102, FR-103, FR-104, FR-105, FR-106, FR-107, FR-108, FR-109, FR-110, FR-111, FR-112, FR-113, FR-114, FR-115, FR-116, FR-117.

- [x] 054 Документировать команды запуска/штатного завершения MVP_MODE=stand в README.md и specs/002-local-test-stand/quickstart.md; проверить только на разрешённом режиме, health не заменяет readiness. Основание: FR-110.

- [x] 055 После отдельного model-free corpus/replay допуска сравнить tests/test_stand_ranking.py с frozen5 baseline по всем 14 рейтингам и ordinal, записать parity в specs/002-local-test-stand/coverage.md; это не независимая оценка качества. Основание: FR-090, FR-095, FR-111.

- [x] 056 После отдельного real ML допуска выполнить UC-012/013 на Mac, подтвердить limits/guards/cleanup, локальность/отсутствие внешнего network и read-back; записать фактические результаты в specs/002-local-test-stand/quickstart.md, без выдуманного SLA. Основание: FR-090, FR-094, FR-109, FR-110, FR-111, FR-112, FR-116.

- [ ] 057 Провести финальное независимое review/evidence и предъявить приёмку владельцу в specs/002-local-test-stand/README.md; SQL/ML/активация/push/merge не следуют автоматически из пройденного unit suite. Основание: FR-090, FR-091, FR-092, FR-093, FR-094, FR-095, FR-096, FR-097, FR-098, FR-099, FR-100, FR-101, FR-102, FR-103, FR-104, FR-105, FR-106, FR-107, FR-108, FR-109, FR-110, FR-111, FR-112, FR-113, FR-114, FR-115, FR-116, FR-117.

## Зависимости и стратегия

001→002→003→004. Общие блоки 005–019 завершить до интеграции историй.
Внутри каждого блока RED перед GREEN перед REFACTOR. Истории:020–031,
032–037,038–043,044–049; общий код изменяется последовательно в этом порядке.
Истории можно тестировать независимо на fixtures после foundation; создание
реального родителя не требуется для seeded UC-013/014/015.

После 004 можно параллельно писать только 005/008/011 (разные тестовые файлы);
их implementation шаги остаются упорядоченными. Примеры: contract tests005
и boundary tests008; catalog/artifact tests011. Для историй параллельная
реализация не объявлена: они разделяют application/repository/app.js.
Первый демонстрируемый инкремент — UC-012; полный scope включает все четыре UC.
050–057 выполняются по указанным допускам после нужных историй.
