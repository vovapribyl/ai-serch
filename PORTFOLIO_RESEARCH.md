# Исследование проекта поиска товаров по фотографии для портфолио

Дата исследования: **14 октября 2026 года**. Назначение: доказательная база для дальнейшего анализа и подготовки портфолио системного аналитика. Это исследование существующих материалов, а не новая спецификация, приёмка продукта или разрешение на его запуск.

## Границы исследования и чтение статусов

Проверены документы, конфигурация, выбранные исходники и тесты текущей рабочей папки, история локальных веток и необходимые исходники других рабочих копий. Корпус, коммерческие строки, фотографии, веса моделей, приватные runtime-пакеты и секреты не открывались. Сервисы, БД, миграции, тесты и ML во время исследования не запускались. Все результаты запусков ниже — **сведения из сохранённых отчётов**, а не новые измерения. Статическая проверка кода подтверждает наличие реализации, но не успешность её выполнения.

Рабочая папка — корень этого репозитория; ветка `codex/upload-optimiz`, HEAD `b38f07ee4e465efdce02eae6d3a89ba9c7658cf0`. Существенная новая реализация находится в изменённых и неотслеживаемых файлах. Поэтому один `git show HEAD` не воспроизводит текущее состояние. Историческая ветка Gate 4 и ветка `codex/corpus-optimization` указывают на `ba495046c80d25190a1745cb9f63384d00a42dd4`; их рабочие копии различаются. Основания: проверенные `git status`, `git branch -avv`, `git worktree list --porcelain`; [описание переноса baseline](specs/001-corpus-replenishment/baseline-transfer-report.md).

В таблицах используются четыре запрошенных статуса:

- **Реализовано** — найден исполняемый код функции; границы проверки указаны отдельно.
- **Частично реализовано** — есть код или ограниченная проверка, но не подтверждён весь пользовательский путь, охват или рабочая активация.
- **Запланировано** — описано в требованиях/планах; реализация в исследованном контуре не подтверждена.
- **Неизвестно** — достаточного подтверждения нет. Это не равнозначно отсутствию функции.

`APPROVED_BY_OWNER` означает принятие конкретного документа или результата в его scope. `DRAFT`, `PENDING_OWNER_APPROVAL`, чекбокс задачи и положительный отзыв не заменяют техническую либо бизнес-приёмку. Источники исследованы по правилам [governance, §4](docs/analysis/governance.md#4-источники-и-доказательность).

Ссылки на текущие файлы относительные. Ссылки в `.codex/worktrees` доступны в текущем локальном окружении, но не переносимы на другой компьютер. Для исторического материала дополнительно указан Git-locator вида `git show <commit>:<path>`. Коммит, имеющийся локально, не обязательно опубликован на GitHub.

## 1. Описание проекта

### Пользовательская проблема

Продукт помогает проверить, рассматривался ли найденный товар ранее, и найти визуально близкие позиции в подготовленном каталоге. Исходная проблема шире сравнения файлов: один товар может появиться с другой ссылкой, внешним идентификатором, фотографией или ракурсом. Сравнение ссылок в таблице не обеспечивает распознавание такого совпадения, а сотрудники используют визуальный просмотр и собственную память. Это зафиксированная позиция участников; размер экономического ущерба и исходные затраты времени не измерены. Источник: [ART-03, §4–5](docs/analysis/03-as-is.md), [ART-01, бизнес-цели](docs/analysis/01-vision-and-scope.md).

### Пользователи и граница продукта

В утверждённом базовом MVP существует одна продуктовая роль — `CHECK`: передать фотографию, получить кандидатов и изучить доступную историю. Менеджер ассортимента и руководитель участвуют во внешнем процессе рассмотрения товара. Поисковое приложение не создаёт карточку товара, не назначает жизненный статус и не пишет в Google Sheets. После проверки пользователь может вручную продолжить работу во внешней таблице. Источники: [ART-04, §2](docs/analysis/04-to-be.md), [ART-06, §1–4](docs/analysis/06-user-scenarios-and-functional-requirements.md), `DEC-053` в [реестре решений](docs/analysis/registers/decisions.md).

Первая специализированная итерация рассматривает категорию «Накладные ногти». Гипотеза — искать по отдельным выделенным ногтям, уменьшая влияние упаковки и фона. Это гипотеза улучшения качества, а не доказанный результат для любых фотографий. Источники: [scope nail-search](docs/analysis/nail-search-v1/01-scope.md), [исследовательская сводка](specs/corpus-optimization/research-summary.md).

### Что получает пользователь

Подтверждённое в поисковом ядре поведение — ранжированный список до десяти товаров и объяснимые технические исходы. В новом алгоритме оценка выражает сходство, а не вероятность тождества. При отсутствии локализованных областей пользователь должен предоставить другое фото; техническая ошибка не должна превращаться в `NEW`. Человек проверяет кандидатов и определяет совпадение. Источники: [NailSearchService](src/product_search/search/nail_service.py), [дополнение к ART-06](docs/analysis/nail-search-v1/06-functions.md).

В базовом аналитическом пакете присутствуют две отдельные оси: итог запроса `NEW / SAME_PRODUCT / UNCERTAIN` и отношение к отличающемуся кандидату `VARIANT / UNRELATED`, с `N/A` для того же товара. Их нельзя выдавать за автоматически доказанную способность нового ML-поиска. В частности, числовой similarity score не является бизнес-решением. Источники: [ART-01, §3](docs/analysis/01-vision-and-scope.md), [ART-05](docs/analysis/05-business-rules.md), [функции nail-search](docs/analysis/nail-search-v1/06-functions.md).

### Отличие от текстового поиска

Исследованные алгоритмы кодируют изображение или его области в числовые векторы и сравнивают визуальные представления. Они не требуют одинакового названия или ссылки. При этом наличие OpenCLIP/SigLIP не доказывает реализацию поиска по текстовому запросу: в текущем специализированном пути используются image encoders. Обычный текстовый поиск, OCR и семантическое сопоставление описаний как готовые функции не подтверждены. Источники: [embedding-адаптер](src/product_search/infrastructure/nail_ml_adapters.py), [OpenCLIP provider](src/product_search/search/openclip_provider.py), [Transformers provider](src/product_search/search/transformers_provider.py).

## 2. Функциональные возможности

| Возможность | Описание и граница подтверждения | Статус | Подтверждающий источник |
|---|---|---|---|
| Локальный HTTP-каркас | Корневой экран и проверка доступности БД. Текущий штатный экран содержит отключённую загрузку | Реализовано | [web/app.py](src/product_search/web/app.py), [main.py](src/product_search/main.py) |
| Первоначальный импорт XLSX | Проверка строк, staging фото, регистрация операции, активация и технический отчёт. Сохранённое evidence: 674 принятых и 861 отклонённая строка | Реализовано | [import_service.py](src/product_search/corpus/import_service.py), [Gate 2](docs/gate-2.md) |
| Восстановление импорта | Reconciliation сохранённой операции без нового чтения всего XLSX; разделены активация, cleanup и отчёт | Реализовано | [import_service.py: reconcile_operation](src/product_search/corpus/import_service.py), [corpus_repository.py](src/product_search/infrastructure/corpus_repository.py) |
| Поиск по целому изображению | Три модели, точный cosine-поиск в PostgreSQL, RRF, до десяти кандидатов. Код сохранён в исторической ветке | Реализовано | `ff5529b:src/product_search/search/fused_service.py`; [сохранённый source](../../../.codex/worktrees/1eaf/Ai/src/product_search/search/fused_service.py) |
| Дополнительные ракурсы и ручная разметка | Исторический Web поддерживает накопление фото, повтор поиска и оценку кандидатов. Текущий штатный Web эти маршруты не содержит | Частично реализовано | `60e31f2`; [Web другой рабочей копии](../../../.codex/worktrees/candidate-i-http/Ai/src/product_search/web/app.py) |
| Локализация ногтей через HTTP | Строгие request/response, injected binding, readiness и ограничение одновременной работы | Реализовано | [Candidate I app](services/candidate_i/app.py), [wire codecs](src/product_search/infrastructure/nail_wire.py), [runtime-проба](specs/001-corpus-replenishment/runtime-probe-report.md) |
| Маски и crops на белом фоне | Единый процесс подготовки каталога и запроса, без дорисовки и скрытого фильтра качества | Реализовано | [NailImageProcessor](src/product_search/search/nail_image_processor.py), [image store](src/product_search/infrastructure/nail_image_store.py) |
| Три embeddings на каждую область | OpenCLIP 512, DINOv2 768, SigLIP2 768; профили и размерности проверяются | Реализовано | [контракты](src/product_search/search/nail_contracts.py), [адаптеры](src/product_search/infrastructure/nail_ml_adapters.py), [проба050](specs/001-corpus-replenishment/runtime-probe-report.md) |
| Сопоставление областей и ranking | Однозначное назначение без повторного использования каталожной области; лучшая пара фото; top-10 | Реализовано | [matching](src/product_search/search/nail_matching.py), [service](src/product_search/search/nail_service.py) |
| Ручной стенд subset20 | Сохранённый отчёт описывает реальный поиск по подготовленным 20 товарам и положительный отзыв владельца; текущая доступность стенда не проверялась | Частично реализовано | [manual-quality20](specs/candidate-i-http/manual-quality20-report.md) |
| Полный специализированный каталог | 674 фото инвентаризированы; попытки build100 остались неполными. Приёмка полного корпуса и рабочая активация не подтверждены | Частично реализовано | [Candidate I tasks, T050–T055](specs/candidate-i-http/tasks.md), [сводка](specs/corpus-optimization/research-summary.md) |
| Пополнение по стадиям | До пяти выбранных фото на запуск; последовательные процессы, durable progress и ограниченные ресурсы. Реальный полный цикл подтверждён только для одного фото на прежней версии кода | Частично реализовано | [controller](src/product_search/search/corpus_replenishment.py), [runtime-проба](specs/001-corpus-replenishment/runtime-probe-report.md), [итоговое review](specs/001-corpus-replenishment/final-code-review.md) |
| Resume и ручные повторы | Отдельные операции для незавершённой работы, ошибочного фото и публикации; есть код и synthetic/native проверки. Real-ML fault/resume не подтверждён | Частично реализовано | [application](src/product_search/infrastructure/replenishment_application.py), [retry-report](specs/001-corpus-replenishment/retry-report.md), [resume-report](specs/001-corpus-replenishment/resume-recovery-report.md) |
| Публикация редакции товара | Immutable snapshot, active pointer и receipt. Проверено на synthetic DB и в однофотографической временной БД; рабочий cutover не выполнялся | Частично реализовано | [repository](src/product_search/infrastructure/replenishment_repository.py), [publication-report](specs/001-corpus-replenishment/publication-report.md), [runtime-проба](specs/001-corpus-replenishment/runtime-probe-report.md) |
| Image-only providers | Source удерживает image tower вместо полного text/image model; есть малая runtime-проверка, но общая экономия RAM не измерена | Реализовано | [providers](src/product_search/search/openclip_provider.py), [отчёт](specs/candidate-i-http/image-only-load-report.md) |
| Выбор меньшего числа моделей | Эксперимент с семью комбинациями проведён, ни одна модель в рабочем контракте не отключена | Запланировано | [ablation-report](specs/corpus-optimization/model-ablation-report.md) |
| Автоматическая классификация SAME/NEW/VARIANT с целевым качеством | Требования есть; достижение официальных метрик и автоматическое решение не доказаны | Частично реализовано | [ART-08](docs/analysis/08-non-functional-requirements.md), [функции nail-search](docs/analysis/nail-search-v1/06-functions.md) |
| Google Sheets API, регулярная синхронизация | Отложены за текущую границу. Работа с XLSX не является live-интеграцией Sheets | Запланировано | [ART-07](docs/analysis/07-data-requirements.md), `DEC-053`, `DEC-059` |
| Авторизация, VM, новые категории | Локальный MVP без авторизации; расширения требуют отдельных решений | Запланировано | [ART-08](docs/analysis/08-non-functional-requirements.md), [scope](docs/analysis/01-vision-and-scope.md), [HLD пополнения](specs/corpus-optimization/hld.md) |
| Production SLA и бизнес-эффект | Нет подтверждения промышленной эксплуатации, экономии времени сотрудников или достижения всех NFR | Неизвестно | [ART-01, §8](docs/analysis/01-vision-and-scope.md), [ART-08](docs/analysis/08-non-functional-requirements.md) |

## 3. Архитектура системы

### Три архитектурных состояния

1. **Базовый MVP Gate 1/2:** FastAPI-каркас, PostgreSQL, внешний private data directory, импорт XLSX. В текущем `main.py` search service не подключён.
2. **Gate 3/4:** поиск по целым изображениям, pgvector, несколько моделей, RRF, сессии ракурсов и ручная оценка. Это отдельная Git-линия `ba49504`, а не содержимое `main`.
3. **Nail-search и пополнение:** ядро поиска по областям, HTTP Candidate I, порты/адаптеры, поэтапные процессы и immutable snapshots. Часть этого кода перенесена в текущую рабочую папку по baseline-manifest, но не закоммичена и не активирована в штатном Web.

Источники: [текущий composition root](src/product_search/main.py), [HLD поиска, §2](docs/architecture/nail-search-hld.md), [baseline-transfer](specs/001-corpus-replenishment/baseline-transfer-report.md), [план пополнения](specs/001-corpus-replenishment/plan.md).

### Компоненты и границы

| Компонент | Назначение и фактическая граница | Источник |
|---|---|---|
| Web-адаптер | HTTP-вход, отображение и перевод ошибок. Полный search UI находится в другой рабочей копии | [текущий Web](src/product_search/web/app.py), [расширенный Web](../../../.codex/worktrees/candidate-i-http/Ai/src/product_search/web/app.py) |
| NailSearchService | Оркестрация обработки запроса, чтение закреплённого каталога, ranking | [nail_service.py](src/product_search/search/nail_service.py) |
| NailImageProcessor | Загрузка RGB через порт, локализация, маски и crops по единой политике | [nail_image_processor.py](src/product_search/search/nail_image_processor.py) |
| Application ports и DTO | Договор ядра с хранилищем, локализацией, encoder и каталогом; plain immutable data | [nail_ports.py](src/product_search/search/nail_ports.py), [replenishment_ports.py](src/product_search/search/replenishment_ports.py), [контракты](src/product_search/search/nail_contracts.py) |
| Candidate I | Отдельный FastAPI HTTP-сервис локализации, Grounding DINO/SAM через LangSAM binding | [app](services/candidate_i/app.py), [binding](services/candidate_i/binding.py), [LangSAM adapter](experiments/nail_localization/langsam_adapter.py) |
| ML-адаптеры | HTTP-клиент I и локальные image encoders; transport и SDK остаются снаружи ядра | [nail_ml_adapters.py](src/product_search/infrastructure/nail_ml_adapters.py) |
| Контроллер пополнения | Выбор партии, стадии, checkpoints, готовность товара, STOP и publication | [corpus_replenishment.py](src/product_search/search/corpus_replenishment.py) |
| Supervisor/host/workers | Владение режимом, собственные процессы, ресурсные guards, IPC и teardown | [supervisor](src/product_search/infrastructure/replenishment_supervisor.py), [host](src/product_search/infrastructure/replenishment_host.py), [workers](src/product_search/infrastructure/replenishment_workers.py) |
| Репозитории | SQL, транзакции, epochs/CAS, активный snapshot и streaming read | [nail repository](src/product_search/infrastructure/nail_repository.py), [replenishment repository](src/product_search/infrastructure/replenishment_repository.py) |
| Private artifacts | Исходные фото, маски/crops, manifest и промежуточные vectors; hashes и ownership | [artifact adapter](src/product_search/infrastructure/replenishment_artifacts.py), [checkpoint contract](specs/001-corpus-replenishment/contracts/checkpoint.md) |
| CLI владельца | `start`, `resume`, `retry-photo`, `retry-publication`, `status` через единственного supervisor | [CLI](src/product_search/infrastructure/replenishment_cli.py), [CLI contract](specs/001-corpus-replenishment/contracts/cli.md) |

### Технологии и причины выбора

| Технология | Подтверждённое применение | Что известно о выборе |
|---|---|---|
| Python 3.12 | `>=3.12,<3.13` в pyproject; код controllers/adapters | Мотивация первоначального выбора языка отдельно не восстановлена |
| FastAPI/Uvicorn | Локальный Web и HTTP I | Повторное использование существующего стека зафиксировано в [плане](specs/001-corpus-replenishment/plan.md); сравнение с Django/Flask не найдено |
| PostgreSQL 16/pgvector | Compose image, таблицы прогресса и embeddings | Новое решение сохраняет существующее хранилище. Выбор вместо иной vector DB как исходный ADR не найден |
| psycopg, SQLAlchemy, Alembic | SQL-репозитории, базовая инфраструктура и миграции | Задекларированы в [pyproject](pyproject.toml); низкоуровневые транзакционные инварианты видны в repository |
| Pillow/openpyxl | Decode/PNG/masks и чтение XLSX | Реальное применение в image store и [xlsx_reader](src/product_search/corpus/xlsx_reader.py) |
| HTTPX | Async transport Candidate I | Выбор записан в [research HTTP](specs/candidate-i-http/research.md); в текущем pyproject указан только как dev dependency — расхождение описано ниже |
| PyTorch/OpenCLIP/Transformers/LangSAM | ML adapters и отдельные environments | Существующие окружения/веса сохраняются по pins; это не единое воспроизводимое окружение из текущего pyproject |
| JSON и SHA-256 | DTO wire, checkpoint-векторы, fingerprints и manifests | JSON вместо нового сериализатора/исполняемого pickle обоснован в [research пополнения](specs/001-corpus-replenishment/research.md) |
| POSIX flock/Unix socket/process groups | Межпроцессные leases, mode ownership и IPC на Mac | Lifecycle и inherited FD выбраны для контроля orphan-процессов; [контракт](specs/001-corpus-replenishment/contracts/lifecycle.md) |

Источники конфигурации: [pyproject.toml](pyproject.toml), [docker-compose.yml](docker-compose.yml), [Settings](src/product_search/core/settings.py).

### Протоколы, синхронность и отказоустойчивость

Пользовательский HTTP-запрос логически ждёт результат поиска. I выполняет ML в `ThreadPoolExecutor(max_workers=1)` и использует async HTTP-handler. Это поддерживает responsiveness HTTP-слоя, но не превращает поиск в надёжную фоновую очередь заданий. Один inference допускается без очереди; при занятости возвращается `BUSY`. `asyncio.shield` сохраняет владение actual worker после отмены ожидания клиентом. Источник: [Candidate I create_app](services/candidate_i/app.py).

Backend обращается к I по loopback HTTP; изображение передаётся PNG в multipart, metadata — JSON, маски — Base64 PNG в JSON. Клиент имеет отдельные connect/write/read и общий deadline, запрещает redirects и не повторяет POST автоматически. Timeout означает технический отказ, а не отсутствие ногтей. Источники: [HTTP-контракт](docs/architecture/candidate-i-http-contract.md), [адаптер](src/product_search/infrastructure/nail_ml_adapters.py).

Пополнение выполняется последовательными native workers. Постоянная очередь — записи PostgreSQL, отдельного RabbitMQ/Redis/Celery-брокера в выбранном решении нет. Mode lease покрывает весь срок ML-резидентности, device lease — конкретные model operations. `epoch`/owner token препятствуют записи позднего результата старого запуска. Есть ручные resume/retry, атомарная публикация и отдельный исход `UNKNOWN` при неопределённости commit. Источники: [research](specs/001-corpus-replenishment/research.md), [lifecycle](specs/001-corpus-replenishment/contracts/lifecycle.md), [catalog contract](specs/001-corpus-replenishment/contracts/catalog.md), [repository](src/product_search/infrastructure/replenishment_repository.py).

### Развёртывание

База в Docker Compose привязана к `127.0.0.1`, использует persistent volume и `pg_isready`. Само приложение запускается Python/Uvicorn на host; I и encoders имеют отдельные окружения и частные runtime inputs. `Settings` запрещает внешний host и требует абсолютный data directory вне репозитория с безопасными правами и владельцем. Это локальная однопользовательская система, без подтверждения Kubernetes, облачного deployment или CI/CD. Источники: [Compose](docker-compose.yml), [Settings](src/product_search/core/settings.py), [runtime safety](src/product_search/core/runtime_safety.py), [plan](specs/001-corpus-replenishment/plan.md).

### Существующие схемы

- [C4 Components — Structurizr DSL](docs/architecture/diagrams/nail-search-components.dsl): границы ядра и adapters.
- [Запрос поиска — PlantUML](docs/architecture/diagrams/nail-search-query.puml), [подготовка каталога](docs/architecture/diagrams/nail-search-catalog.puml), [локализация](docs/architecture/diagrams/nail-search-localization.puml).
- [Компоненты пополнения — SVG](specs/corpus-optimization/hld-diagrams/components.svg), [исходник](specs/corpus-optimization/hld-diagrams/components.puml).
- [Порты и адаптеры — SVG](specs/corpus-optimization/hld-diagrams/ports-adapters.svg), [публикация — SVG](specs/corpus-optimization/hld-diagrams/publication.svg).
- [AS-IS sequence](specs/corpus-optimization/diagrams/as-is-sequence.svg), [TO-BE sequence](specs/corpus-optimization/diagrams/to-be-sequence.svg), [resume](specs/corpus-optimization/diagrams/to-be-resume.svg).

SVG пополнения созданы собственным layout-генератором из `descriptions.json`; они не подтверждают успешную компиляцию PlantUML. В README схем явно сказано, что `.puml` проверялись структурно, Java/PlantUML отсутствовали. Источники: [README схем](specs/corpus-optimization/diagrams/README.md), [README HLD-схем](specs/corpus-optimization/hld-diagrams/README.md).

## 4. Основной пользовательский сценарий

### Условия и предел восстановления

Ниже восстановлен путь специализированного поиска по source и retained manual reports. В текущем штатном `build_application` он **не подключён**. Полный Web-вход найден в [другой рабочей копии](../../../.codex/worktrees/candidate-i-http/Ai/src/product_search/web/app.py); ядро и адаптеры — в текущей. Live-поиск этим исследованием не воспроизводился.

Предусловия: согласованный runtime/profile, подготовленный совместимый каталог, разрешённый локальный контур; все фото запроса относятся к одному товару. Пустой/неполный каталог не даёт права объявить товар новым. Источники: [search service](src/product_search/search/nail_service.py), [пользовательский контракт](docs/analysis/nail-search-v1/06-functions.md).

| Шаг | Инициатор и компоненты | Операция, вход → выход | Ошибки / особенности | Источники |
|---|---|---|---|---|
| 1. Передать фото | CHECK → Web | Multipart upload → проверенные bytes/временный файл | Неподдерживаемый формат, повреждение, превышение размера | [расширенный Web](../../../.codex/worktrees/candidate-i-http/Ai/src/product_search/web/app.py), [upload validation](../../../.codex/worktrees/candidate-i-http/Ai/src/product_search/web/upload_validation.py) |
| 2. Зафиксировать запрос | Web/session → runner | Token, input revision/SHA, photo ordinals → execution request | BUSY, устаревшая session, concurrent change | [run_nail в Web](../../../.codex/worktrees/candidate-i-http/Ai/src/product_search/web/app.py), [NailQueryRunner](src/product_search/infrastructure/nail_query_runner.py) |
| 3. Закрепить каталог | Service → catalog port | Representation/runtime либо VerifiedCatalogBinding → профиль и immutable descriptor | PROFILE_MISMATCH, INDEX_EMPTY; snapshot backend отделён от legacy | [execute_many/execute_snapshot](src/product_search/search/nail_service.py) |
| 4. Нормализовать изображение | Processor → image store | Original bytes + SHA/decode profile → RGB | Checksum/path/image/decoded-pixel ошибки; EXIF/alpha обрабатываются adapter | [image store](src/product_search/infrastructure/nail_image_store.py) |
| 5. Выделить области | Localization adapter → HTTP I → binding | PNG + metadata → OK с масками либо NO_NAILS | Неизвестная/некорректная identity, BUSY, MODEL_ERROR, timeout; ошибка не становится NO_NAILS | [HTTP adapter](src/product_search/infrastructure/nail_ml_adapters.py), [I app](services/candidate_i/app.py) |
| 6. Создать crops | NailImageProcessor | Full-frame binary masks + RGB → отдельные белофонные crops | Invalid mask/box, region limit. Без фильтра пригодности и дорисовки | [processor](src/product_search/search/nail_image_processor.py) |
| 7. Получить embeddings | Service → embedding port/providers | Crops → векторы каждой из трёх моделей | Размерности, finite values, профиль, SDK/model errors | [NailEmbeddingAdapter](src/product_search/infrastructure/nail_ml_adapters.py), [DTO](src/product_search/search/nail_contracts.py) |
| 8. Сопоставить фото | Service → pure matching | Query/catalog vectors → assignment, model diagnostics и score | INVALID_EMBEDDING, RESOURCE_LIMIT; solver budget проверяется до allocation | [match_photos](src/product_search/search/nail_matching.py) |
| 9. Ранжировать товары | NailSearchService | Все пары ракурсов товара → лучшая пара → top-10 товаров | Детерминированный tie-break; все NO_NAILS → NEED_MORE_PHOTOS | [service._rank](src/product_search/search/nail_service.py) |
| 10. Принять результат сессии | Web → session/evaluation | Ответ с той же input identity → новая выдача | Late/stale response не заменяет актуальное состояние; ошибка сохраняет прежнюю выдачу | [validate_nail_commit](src/product_search/search/nail_service.py), [расширенный Web](../../../.codex/worktrees/candidate-i-http/Ai/src/product_search/web/app.py) |
| 11. Проверить кандидатов | CHECK → UI | Фото/ранг/score → ручная оценка либо дополнительное фото | Нельзя называть similarity вероятностью. Финализация stale результата запрещена | [manual20 report](specs/candidate-i-http/manual-quality20-report.md), [validate_nail_finalization](src/product_search/search/nail_service.py) |

Для каталога аналогичная подготовка выполняется заранее. В новой модели пополнения стадии сохраняются отдельно: localization → OpenCLIP → DINOv2 → SigLIP2, затем проверка полноты редакции и publication. Пользовательский запрос не запускает импорт корпуса. Источники: [controller](src/product_search/search/corpus_replenishment.py), [каталожный контракт](specs/001-corpus-replenishment/contracts/catalog.md).

### Алгоритм исторического поиска по целому фото

Каждая модель кодирует целое изображение. PostgreSQL/pgvector вычисляет cosine distance оператором `<=>`, возвращает до 50 результатов на модель. Затем Reciprocal Rank Fusion объединяет ранги: вклад модели `1 / (60 + rank)`, итоговая выдача ограничена десятью товарами. В multiphoto каждый товар использует лучший ранг соответствующей модели по ракурсам. Это объединение рангов, а не среднее несовместимых raw scores. Источники: `ba49504:src/product_search/search/exact_search.py`, `ba49504:src/product_search/search/rrf.py`; [exact source](../../../.codex/worktrees/1eaf/Ai/src/product_search/search/exact_search.py), [RRF source](../../../.codex/worktrees/1eaf/Ai/src/product_search/search/rrf.py).

### Алгоритм поиска по отдельным ногтям

1. Каждая локализованная область получает три вектора размерностей 512/768/768. В matching значения приводятся к float32-представлению и L2-нормализуются.
2. Для каждой пары query/catalog regions считается cosine по каждой модели; значение ограничивается `[-1,1]` и переводится в `[0,1]` формулой `(cosine + 1) / 2`.
3. Итог пары областей — арифметическое среднее трёх оценок.
4. Solver находит максимальную сумму при запрете использовать одну каталожную область дважды. Реализация — динамическое программирование по подмножествам меньшего множества. Budget ограничивает число состояний выражением `(large + 1) × 2^small`.
5. Сумма назначенных совпадений делится на число query regions. Для query region без пары вклад равен нулю; лишние catalog regions не штрафуются отдельно.
6. Для товара выбирается лучшая пара query/catalog photos. Добавление ракурсов не даёт бонуса количеством. Tie-break сначала по ракурсам, затем ranking по product record ID.
7. Service сохраняет только top-10 товаров при обходе каталога; чтение групп завершается/закрывается и при отказе.

Все пункты подтверждаются [nail_matching.py](src/product_search/search/nail_matching.py) и [nail_service.py](src/product_search/search/nail_service.py). Этот режим читает группы каталожных векторов и считает соответствия в Python; переносить на него утверждение о SQL shortlist50 нельзя. Наличие pgvector не означает ANN/HNSW: в исследованных миграциях не найдены HNSW/IVFFlat индексы, а исторический SQL прямо реализует exact search. Источники: [migration0005](migrations/versions/0005_gate3_search.py), [nail repository](src/product_search/infrastructure/nail_repository.py), [snapshot reader](src/product_search/infrastructure/replenishment_repository.py).

## 5. API и интеграции

### Пользовательский HTTP API: разный объём в разных деревьях

В текущем [web/app.py](src/product_search/web/app.py) имеются только `GET /health` и `GET /`. `/health` проверяет БД и возвращает 503 при отказе. Корневой экран при переданном `search_available` может вернуть 503, но текущий [main.py](src/product_search/main.py) этот callback не передаёт и search runner не собирает.

В расширенной рабочей копии реализованы `POST /search`, `POST /search/additional`, `POST /search/rerun`, `GET /candidate-image/{product_record_id}`, `POST /evaluation/action` и операции разметки. Основной upload передаёт binary `image`, дополнительные фото — `token` и `images`, повтор — JSON с token. Ограничения source multiphoto: не более четырёх фото, 20 MiB на фото, 80 MiB на сессию, TTL два часа. Это лимиты именно этого контура; их нельзя путать с пятью фото партии пополнения. Источники: [расширенный Web](../../../.codex/worktrees/candidate-i-http/Ai/src/product_search/web/app.py), [multiphoto](../../../.codex/worktrees/candidate-i-http/Ai/src/product_search/search/multiphoto.py), [upload validation](../../../.codex/worktrees/candidate-i-http/Ai/src/product_search/web/upload_validation.py).

Manual20 получил отдельное расширение JPEG/PNG/WebP и finite pixel cap; это не подтверждает изменение базового HTTP-контракта I, где передаётся только нормализованный PNG. Источник: [manual-quality20, исправление новых запросных фото](specs/candidate-i-http/manual-quality20-report.md).

### Внутренний контракт Candidate I v0.1.0

Канонические источники: [описание контракта](docs/architecture/candidate-i-http-contract.md), [OpenAPI JSON](docs/architecture/candidate-i-http.openapi.json). Принятие записано на 2026-10-07. Операции действительно присутствуют в [I app](services/candidate_i/app.py), wire validation — в [nail_wire.py](src/product_search/infrastructure/nail_wire.py).

| Элемент | Контракт / реализация |
|---|---|
| `POST /v1/localizations` | Multipart ровно с image и metadata; image/png; одна нормализованная RGB-картинка |
| Metadata | `api_version`, UUID `request_id`, `expected_extractor_fingerprint`, SHA-256 переданного PNG, `width`, `height` |
| Wire caps | PNG 20 MiB, metadata 8 KiB; body limit в коде — PNG cap плюс 64 KiB. Decoded pixels, regions и response bytes — отдельные positive finite runtime inputs |
| Успешный ответ | Identity запроса/фото/extractor, image dimensions, `status`, `regions`; OK непустой, NO_NAILS пустой |
| Region | `ordinal`, label/confidence, detector box, full-frame binary mask как `mask_png_base64`; маски 0/255 |
| `GET /health/ready` | Ready/busy/fingerprint, без inference; readiness строится на injected verification |
| Ошибки | `application/problem+json`: type/title/status/detail/code/request_id; readiness может включать ready |
| Client transport | Loopback endpoint, `trust_env=False`, redirects off, bounded stream read, один POST без auto retry |
| Конкуренция | Non-blocking admission и device lease; одна native ML-задача, executor вне HTTP event loop |

HTTP/code mapping: 400 `INVALID_REQUEST`; 413 `PAYLOAD_TOO_LARGE`; 415 `UNSUPPORTED_MEDIA_TYPE`; 422 `INVALID_IMAGE / INVALID_METADATA`; 409 `PROFILE_MISMATCH`; 503 `BUSY / MODEL_NOT_READY / RESOURCE_ERROR / REGION_COUNT_LIMIT / RESPONSE_SIZE_LIMIT`; 500 `MODEL_ERROR / INVALID_MODEL_OUTPUT / SEGMENTER_EMPTY`. Неверная пара code/status, unknown fields, duplicate JSON keys и non-finite значения не принимаются как корректный результат. Источник: [PROBLEM_CODES и codecs](src/product_search/infrastructure/nail_wire.py), [HTTP adapter tests](tests/test_candidate_i_http_adapter.py), [service tests](tests/test_candidate_i_http_service.py).

Connect/write/read/overall deadlines задаются profile, универсальное production число не восстановлено. Read timeout не гарантирует остановку native inference. Worker освобождает device/admission lease после фактического завершения, а не после потери клиента. Наличие `request_id` не означает persistent job store или идемпотентное повторение запроса. Источники: [ClientSettings и adapter](src/product_search/infrastructure/nail_ml_adapters.py), [I executor](services/candidate_i/app.py), [контракт, §7](docs/architecture/candidate-i-http-contract.md#7-занятость-deadline-и-общий-ресурс-mac).

### Другие интеграции

XLSX импортируется локально через openpyxl; Google Sheets API как работающая интеграция не подтверждён. CLI пополнения использует частный Unix socket и JSON/plain commands; БД — psycopg/SQL, ML — local-only weights и SDK. Внешние модели нельзя описывать как удалённый inference API: вычисления в исследованном дизайне локальные. Источники: [xlsx_reader](src/product_search/corpus/xlsx_reader.py), [CLI](src/product_search/infrastructure/replenishment_cli.py), [providers](src/product_search/search/transformers_provider.py), [ART-07](docs/analysis/07-data-requirements.md).

## 6. Модель данных

### Базовый корпус и поиск

| Сущность | Связь и назначение | Источник |
|---|---|---|
| `corpus_versions` | Версия исходного снимка, флаг активности | [migration0002](migrations/versions/0002_corpus_versions.py), [0003](migrations/versions/0003_import_safety.py) |
| `product_records` | Принадлежит версии корпуса; внутренний ID отделён от внешнего `product_id`; source row/category/image path; unique(version, product_id) | [migration0002](migrations/versions/0002_corpus_versions.py) |
| `import_operations` | Состояние импорта, активации, cleanup/report; восстановление по operation identity | [migration0004](migrations/versions/0004_import_operations.py), [import service](src/product_search/corpus/import_service.py) |
| `product_embeddings` | Whole-image vector товара/модели/версии корпуса | [migration0005](migrations/versions/0005_gate3_search.py) |
| Search/evaluation tables | Снимки выдачи, две оси результата, оценки кандидатов и multiphoto evidence | [0006](migrations/versions/0006_gate4_result_axes.py), [0007](migrations/versions/0007_gate4_candidate_annotations.py), [0008](migrations/versions/0008_gate4_multiphoto_v3.py) |

### Per-nail representation: migration0009

`search_representations` связывает corpus version с immutable profile/fingerprint/inventory SHA и состоянием `BUILDING / READY / FAILED`. `representation_models` закрепляет revision/manifest/dimension каждой модели. `catalog_photos` связывает товар с несколькими фото и исходами `PENDING / OK / NO_NAILS / ERROR`. `nail_regions` принадлежит фото и representation, хранит порядковый номер, boxes, mask/crop locators и crop SHA. `nail_embeddings` содержит vector области конкретной модели. `search_active_representations` выбирает активное представление режима. Источник: [nail_search_v1.py](migrations/versions/nail_search_v1.py), revision `0009_nail_search_v1`.

Составные FK не дают привязать область/embedding к чужому representation. Размерность проверяется и через model identity, и `vector_dims`. Triggers ограничивают мутации фазой BUILDING и защищают READY. Это важнее простого наличия таблицы vector: модель закрепляет единицу индексирования «область фото товара» и происхождение результата. Источники: [migration0009](migrations/versions/nail_search_v1.py), [PostgresNailCatalog](src/product_search/infrastructure/nail_repository.py).

### Пополнение: migration0010

| Сущность | Назначение / инвариант |
|---|---|
| `processing_profiles` | Immutable смысловой профиль, canonical payload и SHA |
| `product_revisions` | Фиксированный набор фото товара и профиль; `OPEN / PREPARED / READY / NOT_PUBLISHABLE` |
| `replenishment_product_heads` | Единственная текущая редакция товара и version для CAS |
| `revision_photos` | Фото редакции с source SHA/bytes и исходом; reuse через `reused_from` |
| `stage_attempts` | Попытка localization или конкретного encoder, связанная с run/epoch |
| `stage_checkpoints` | Immutable завершённый manifest с identity/profile SHA и region count |
| `revision_regions / revision_vectors` | Результаты новой редакции; FK области и dimension constraints модели |
| `catalog_snapshots / catalog_snapshot_members` | Неизменяемый состав каталога: product → готовая revision |
| `active_catalog_snapshots` | Отдельный указатель режима и version; не переиспользует legacy pointer |
| `publication_attempts / revision_publications` | Попытка, UNKNOWN/FAILED/SUCCEEDED и durable receipt; публикация revision единственна |
| `replenishment_owner / replenishment_runs` | Singleton режима, epoch/token, scope package и сохранённая история запуска |

Источник всей таблицы: [физическая migration0010](migrations/versions/corpus_replenishment_v1.py), [логическая модель](specs/001-corpus-replenishment/data-model.md). По source runs ограничены пятью selected photo IDs; COMPLETE attempt защищается partial unique index. Immutable/transition triggers и repository дополняют проверки DTO. Наличие миграции не означает её применение в рабочей БД.

### Хранение и транзакции

Полные фото, masks/crops и промежуточные vectors находятся в private filesystem; в БД — locators, hashes, прогресс и конечные vector values. Checkpoint сначала записывается/проверяется и синхронизируется в filesystem, затем fenced transaction фиксирует его в БД. Между файловой системой и PostgreSQL нет общей атомарной транзакции: контракт явно предусматривает orphan detection/reconciliation. Источники: [checkpoint contract](specs/001-corpus-replenishment/contracts/checkpoint.md), [artifact adapter](src/product_search/infrastructure/replenishment_artifacts.py).

Публикация создаёт новый snapshot состава, сохраняет revision receipt и переключает active pointer в транзакционной границе. Она не копирует vectors всех остальных товаров. Search привязывается к одному descriptor/profile, а snapshot reader выдаёт прежние CatalogProduct/PhotoEmbeddings. Старый результат остаётся доступным по своему snapshot, пока retention отдельно не меняет правила. Источники: [catalog contract](specs/001-corpus-replenishment/contracts/catalog.md), [publish_revision/_activate_publication/read_snapshot](src/product_search/infrastructure/replenishment_repository.py).

Особенности для обсуждения на интервью: immutable snapshots; разделение product ID и revision identity; composite FK ownership; fencing старого writer; CAS текущей редакции; отдельный исход неопределённого commit; несовпадение атомарности файла и SQL; возможность изменить состав без пересчёта всех embeddings. Отдельный завершённый ERD-файл для всей совокупности таблиц в исследованном активном наборе не найден; модель представлена таблицами и миграциями.

## 7. История развития проекта

Хронология ниже объединяет даты Git-коммитов и даты документов. Они не всегда совпадают: сохранение материалов в одном checkpoint не означает, что вся работа выполнена в день коммита. В частности, `b38f07e` от 12 октября сохраняет документы более ранних этапов. Подробные сведения после него остаются незакоммиченными.

| Дата / период | Событие и доказательство | Что нельзя заключать |
|---|---|---|
| 17–18 августа 2026 | Первичный AS-IS и утверждённый анализ до ART-03. Git `fa52703` от 18 августа; [ART-03](docs/analysis/03-as-is.md) | Это не доказательство готового поискового сервиса |
| До 1 сентября | Базовый scope уточнён до CHECK-only, подготовленной копии и локального MVP. `DEC-053`, `DEC-057–059` в [реестре](docs/analysis/registers/decisions.md) | Прежние идеи ролей/создания карточек не являются действующим MVP |
| 1 сентября | Recovery каркаса Gate 1 (`d5efb52`), импорта Gate 2 (`32287fb`), recoverable imports (`eb8bcd6`), handoff (`2fc59ff`) | Recovery-коммит не восстанавливает неизвестную исходную мотивацию каждой библиотеки |
| 4 сентября | Gate 2 утверждён, `813dd11`, [dossier](docs/gate-2.md). Сохранённые агрегаты: 674 accepted, 861 rejected без основного фото | Импорт фото не равен индексации и качеству поиска |
| 6–7 сентября | Gate 3 specification `1ebc74e`, search foundation `8bfccec`, smoke/regression checkpoint `ff5529b`, closure `edbce6f` | Текущая main-line осталась на Gate 2; наличие другой ветки не означает merge |
| 9 сентября | Gate 4: multiphoto/labeling `60e31f2`, lifecycle fixes `164b9d4`, review `7f8776b`, audit approval `aa44a46` | Ручная разметка не подтверждает весь официальный benchmark |
| 17–18 сентября | Patch-wise эксперимент: план `d2b5913`, отмена/архив `c064137` | Архив содержит реализацию и отчёт, но не успешное внедрение |
| 20–30 сентября | Governed nail localization (`96d3194`), ROI (`a3522c7`, `4079d39`), frozen evaluation (`067adb8`), completion (`7aba6e1`), owner grades (`56eb2b2`) | Успех локализации не автоматически доказывает улучшение retrieval |
| 1–4 октября | Candidate J, image/text runtime, calibration, MPS stop и CPU smoke; `3738476`, `037fa1b`, `6b189c6`, `2740685`, `a7a541e`, `ba49504` | Candidate J не является активным обязательным фильтром нового per-nail поиска |
| 4–9 октября | Пакет nail-search, HLD/LLD, принятый HTTP I, fake/synthetic implementation и отдельные real probes. [HTTP tasks](specs/candidate-i-http/tasks.md), [runtime report](specs/candidate-i-http/runtime-report.md) | Нельзя объявить весь HLD принятым по утверждению одного API-контракта |
| 9 октября | Инвентаризация 674 фото: read/hash evidence; T050 отмечен выполненным в [tasks](specs/candidate-i-http/tasks.md) | Не разрешает автоматически build/publish; это не ML-проверка 674 фото |
| 11 октября | Build100 остановился: 20 OK, 1 NO_NAILS, 1 ERROR, 78 PENDING; manual20 и отзыв владельца. [skip-photo report](specs/candidate-i-http/skip-photo-build-report.md), [manual20](specs/candidate-i-http/manual-quality20-report.md) | 20 не предел ёмкости, 100 не число готовых товаров, отзыв не формальный Recall |
| 12 октября | Image-only и ablation; три подтверждённых запроса, семь комбинаций; TO-BE/ФТ/HLD пополнения утверждены. [сводка](specs/corpus-optimization/research-summary.md), [HLD](specs/corpus-optimization/hld.md) | Нет измеренной экономии всей RAM или решения удалить модель |
| 13 октября | Согласованный baseline-manifest и перенос выбранных source/tests. [baseline-transfer](specs/001-corpus-replenishment/baseline-transfer-report.md) | Это не перенос всей функциональности всех веток и не новый Git-коммит |
| 13–14 октября | Реализация правил, lifecycle, storage/publication, snapshots, CLI, resume/retry и трассировка. [tasks](specs/001-corpus-replenishment/tasks.md), [acceptance report](specs/001-corpus-replenishment/acceptance-verification-report.md) | Отметки задач не дают права рабочей активации |
| 14 октября | После четырёх неуспешных проб пятая прошла I→три модели→4 checkpoints→READY→publication одного фото во временной БД за 49,690 с вместе с setup/cleanup. [runtime report](specs/001-corpus-replenishment/runtime-probe-report.md) | Это не время пользовательского поиска и не доказательство SLA/партии из пяти фото |
| 14 октября, после пробы | Независимое review: 0 Critical / 5 Important / 0 Minor; пять исправлений через TDD, 194 выбранных integration/native checks и отдельно 300 немодельных checks по отчёту. [final review](specs/001-corpus-replenishment/final-code-review.md) | Выборки пересекаются; нет повторного независимого PASS и real-ML проверки исправленной версии |

Git-источники воспроизводятся read-only: `git show <commit> --stat`, `git show <commit>:<path>`, `git log --all --date=short`. Исторические Gate 3/4 документы доступны, например, как `git show ba49504:docs/gate-3.md` и `git show ba49504:docs/gate-4.md`.

Текущее состояние корректнее описывать как **локальный исследовательский проект с реализованным ядром и отдельными подтверждёнными техническими контурами**. В наличии импорт, старый search pipeline, новый per-nail алгоритм и поэтапное пополнение. Полная рабочая сборка каталога, обновлённый штатный Web, независимая приёмка последнего diff и формальное качество не установлены. Основания: [main](src/product_search/main.py), [старые задачи build/activation](specs/candidate-i-http/tasks.md), [итоговое review](specs/001-corpus-replenishment/final-code-review.md).

Следующие планы уже обозначены в источниках: новые сложные запросы для качества; отдельный operational cutover/rollback; проверка нескольких товаров/партий, real crash/resume и вместимости. VM, новые категории, интеграция Sheets и retention/GC не входят автоматически в текущий пакет. Источники: [ablation-report, вывод](specs/corpus-optimization/model-ablation-report.md), [final review, границы](specs/001-corpus-replenishment/final-code-review.md), [план](specs/001-corpus-replenishment/plan.md).

## 8. Ключевые технические и архитектурные решения

### Сужение MVP до CHECK-only

**Проблема:** первоначальные представления о рассмотрении товаров включали роли, создание карточек и изменение статусов, увеличивая scope до полноценного workflow.

**Ограничения:** локальный прототип; подготовленный корпус; неизвестные детали ролей, обновлений и источника истины.

**Варианты:** более широкий ролевой MVP действительно существовал в `DEC-044–046`; CHECK-only принят позднее в `DEC-053`.

**Решение:** поиск/просмотр внутри продукта, внесение и рассмотрение вне него; live Sheets integration отложена.

**Обоснование:** выбор владельца зафиксирован. Количественная оценка стоимости альтернатив неизвестна.

**Компромиссы:** сотрудник продолжает работать в двух системах; актуальность prepared corpus зависит от отдельного процесса.

**Результат:** канонические ART-01/04/06 отделяют поиск от записи. Нет подтверждённого автоматического назначения ассортимента. **Источники:** [реестр, DEC-044–046 и DEC-053](docs/analysis/registers/decisions.md), [ART-06](docs/analysis/06-user-scenarios-and-functional-requirements.md).

### Recoverable import вместо предположения об успешном commit

**Проблема:** SQL-активация, публикация отчёта и cleanup файлов могут завершаться неодновременно; потерянный ответ не доказывает rollback.

**Ограничения:** filesystem и БД не имеют общей транзакции; restricted source нельзя бесконтрольно повторно импортировать.

**Варианты:** обычная линейная цепочка импорта сохранена в recovery `32287fb`, durable operation/reconciliation добавлены `eb8bcd6`. Полное документированное сравнение альтернатив неизвестно.

**Решение:** сохранять operation identity и отдельные состояния activation/cleanup/report; reconciliation читает операцию без новой загрузки XLSX.

**Обоснование:** необходимость восстановить подтверждённый исход видна в `ACTIVATION_OUTCOME_UNKNOWN` и коде reconciliation; историю всех первоначальных обсуждений восстановить нельзя.

**Компромиссы:** больше служебных состояний; требуется правильная классификация cleanup pending и неопределённости.

**Результат:** source реализует восстановление; первоначальный импорт принят владельцем. **Источники:** `eb8bcd6`, [import service](src/product_search/corpus/import_service.py), [migration0004](migrations/versions/0004_import_operations.py), [Gate 2](docs/gate-2.md).

### RRF для исторического ансамбля моделей

**Проблема:** независимые embedding models дают разные raw similarity scores, которые нельзя без обоснования считать одной вероятностной шкалой.

**Ограничения:** три модели, небольшой локальный корпус и понятный top-10.

**Варианты:** код явно не смешивает raw scores; документированная оценка weighted fusion/calibration как альтернатив не установлена.

**Решение:** exact top50 на модель и RRF `sum(1/(60+rank))`; multiphoto берёт лучший ранг модели.

**Обоснование:** комментарий `without mixing raw similarity scores` и реализация. Почему выбран параметр 60 именно для этих данных — неизвестно.

**Компромиссы:** теряется величина расстояния между соседними результатами; разные модели могут использовать разные лучшие ракурсы.

**Результат:** исторический pipeline и детерминированные tie-break реализованы; качество для официальной выборки не подтверждено. **Источники:** `ba49504:src/product_search/search/rrf.py`, [RRF](../../../.codex/worktrees/1eaf/Ai/src/product_search/search/rrf.py), [HLD, описание AS-IS](docs/architecture/nail-search-hld.md).

### Поиск по отдельным областям и assignment без повторов

**Проблема:** целое фото включает руки, упаковку и фон; несколько ногтей имеют разные рисунки, а одна каталожная область не должна многократно подтверждать запрос.

**Ограничения:** одинаковая обработка каталога/запроса, все корректные области, одинаковый вес, три модели, ограниченный solver budget.

**Варианты:** whole-image search — реализованный предшественник; patch-wise — отдельно испытанный и отменённый эксперимент. Слабые области, коллажи, дорисовка и автоматический mask-quality filter исключены из первой итерации.

**Решение:** белофонные crops, три вектора, среднее cosine-derived scores, максимальное однозначное matching, missing0/query denominator и лучшая пара ракурсов.

**Обоснование:** поведение выбрано владельцем; эффект на retrieval остаётся гипотезой. Numeric реализации нельзя обосновать только принятием общих правил.

**Компромиссы:** зависимость от ошибок локализации; exponential solver по меньшему множеству; отказ по budget; лучшая пара может игнорировать слабые ракурсы.

**Результат:** pure matching/service реализованы; малая ablation даёт удачные примеры, но не сравнимый официальный benchmark. **Источники:** [функции](docs/analysis/nail-search-v1/06-functions.md), [matching](src/product_search/search/nail_matching.py), [ablation](specs/corpus-optimization/model-ablation-report.md), Git `c064137`.

### Отдельный HTTP Candidate I с application-owned ports

**Проблема:** ML-модуль локализации и backend имеют отдельные окружения; transport/SDK не должны определять структуру поискового ядра.

**Ограничения:** один Mac, сохранение существующего I runtime, ограниченные wire/resources, отдельные разрешения на установки и модели.

**Варианты:** общий процесс — прежний вариант HLD; отдельный HTTP I/direct POST — выбор владельца. Merged I/backend environment в исследовании отклонён; VM и интернет отложены.

**Решение:** synchronous semantic `localize` port и transport adapter, отдельный loopback сервис со строгим PNG/JSON/OpenAPI-контрактом.

**Обоснование:** явно записанный owner choice и изоляция HTTP/модельных библиотек за адаптерами.

**Компромиссы:** serializing PNG/масок, управление двумя процессами и identity; timeout клиента не останавливает native computation автоматически.

**Результат:** HTTP edges и contract tests существуют, реальный I участвовал в однофотографической пробе. Целый HLD по старому заголовку не принят. **Источники:** [HLD](docs/architecture/nail-search-hld.md), [HTTP contract](docs/architecture/candidate-i-http-contract.md), [ports](src/product_search/search/nail_ports.py), [runtime report](specs/001-corpus-replenishment/runtime-probe-report.md).

### Долговечные checkpoints на границе filesystem/SQL

**Проблема:** прежний build сохранял только итог после localization и трёх encoders; остановка теряла промежуточную тяжёлую работу.

**Ограничения:** один private volume, restricted artifacts, finite bytes и crash recovery; отсутствие общей транзакции файла и SQL.

**Варианты:** RAM-only результаты; crops в БД; недоступная общая транзакция. Эти альтернативы перечислены в research.

**Решение:** immutable artifact directory попытки, strict JSON vectors, write/verify/sync/rename, затем fenced DB commit.

**Обоснование:** восстановление стадий и использование стандартного JSON без новой зависимости/исполняемого pickle.

**Компромиссы:** orphan files и необходимость reconciliation; атомарность rename не равна устойчивости при потере питания.

**Результат:** artifact/repository code и synthetic fault checks; четыре реальных checkpoints в отдельной пробе. **Источники:** [research](specs/001-corpus-replenishment/research.md), [checkpoint contract](specs/001-corpus-replenishment/contracts/checkpoint.md), [artifact adapter](src/product_search/infrastructure/replenishment_artifacts.py), [runtime report](specs/001-corpus-replenishment/runtime-probe-report.md).

### Последовательные ML-процессы и владение режимом

**Проблема:** сериализация model calls сама по себе не выгружает model weights; живой child после гибели supervisor может сохранить память и конфликтовать с новым запуском.

**Ограничения:** unified memory Mac, конечное окно, resource pressure, один владелец и запрет присваивать чужие процессы.

**Варианты:** lock только вокруг вызова, флаг БД, управление по одному PID — рассмотрены и признаны недостаточными.

**Решение:** mode lease на весь срок резидентности, inherited FD, собственные process groups, отдельная device lease, epoch/token fencing и последовательный teardown стадий.

**Обоснование:** реальное освобождение моделей и защита orphan-сценария; native fake probe нужен отдельно от допущений об OS.

**Компромиссы:** поиск временно недоступен во время build; зависимость от macOS/POSIX; сложная recovery-семантика.

**Результат:** lifecycle source, native synthetic tests и последовательный one-photo real cycle. Real parent crash/resume после поздних исправлений не проверен. **Источники:** [research](specs/001-corpus-replenishment/research.md), [lifecycle contract](specs/001-corpus-replenishment/contracts/lifecycle.md), [supervisor](src/product_search/infrastructure/replenishment_supervisor.py), [runtime report](specs/001-corpus-replenishment/runtime-probe-report.md).

### Immutable редакции и snapshot состава вместо полного пересчёта

**Проблема:** добавление готового товара не должно копировать или перекодировать весь каталог; поисковый запрос должен видеть один согласованный состав.

**Ограничения:** совместимый semantic profile, текущая редакция товара, частичные фото и ручные повторы, concurrent/late writers.

**Варианты:** копировать все vectors после каждого товара; мутировать активные строки; immutable revisions + membership snapshots. Альтернативы действительно записаны.

**Решение:** product head с CAS, неизменяемая READY revision, snapshot product→revision, atomic pointer/receipt и descriptor-bound read adapter.

**Обоснование:** повторное использование vectors и согласованность запроса/rollback. Snapshot identity отделена от model/profile identity.

**Компромиссы:** больше таблиц и проверок; GC/retention отложены; old legacy backend может не видеть новые товары после rollback.

**Результат:** migration0010, repository и synthetic publication/parity checks; публикация одного товара во временной БД. Working cutover не выполнен. **Источники:** [data model](specs/001-corpus-replenishment/data-model.md), [catalog contract](specs/001-corpus-replenishment/contracts/catalog.md), [repository](src/product_search/infrastructure/replenishment_repository.py).

### Разделение known failure и неизвестного исхода publication

**Проблема:** после потери ответа commit мог уже состояться; слепой retry может создать неверное повторное действие. Ошибка отдельного фото — другой уровень.

**Ограничения:** durable receipt, terminal photo outcomes, current owner и finite authorization.

**Варианты:** автоматический повтор отклонён контрактом; отдельная reconciliation и ручной retry приняты.

**Решение:** publication attempts `RUNNING / SUCCEEDED / FAILED / UNKNOWN`, receipt lookup; retry-photo создаёт новую редакцию только для выбранного ERROR, retry-publication не требует новых ML stages.

**Обоснование:** не выдавать предположение о rollback за факт и не терять успешную тяжёлую работу.

**Компромиссы:** требуется явная recovery-ветка; successful command/status не гарантирует отсутствие ошибочных фото.

**Результат:** source и synthetic tests; review нашёл дефект consume grant у retry-publication, позднее исправленный автором. **Источники:** [CLI contract](specs/001-corpus-replenishment/contracts/cli.md), [retry report](specs/001-corpus-replenishment/retry-report.md), [final review](specs/001-corpus-replenishment/final-code-review.md).

### Image-only optimization и отказ от преждевременного удаления модели

**Проблема:** image search удерживал неиспользуемые text parameters; одновременно возник вопрос, нужны ли три модели.

**Ограничения:** сохранить принятый model/preprocessing contract, проверить числовой parity, не переносить full-image результаты на per-nail.

**Варианты:** image-only towers; сокращение ансамбля до одной/двух моделей. Для ансамбля исследованы все семь непустых комбинаций.

**Решение:** providers удерживают image tower; удаление модели не принято, потому что три запроса не различили варианты по рангу.

**Обоснование:** устранение неиспользуемой части model и сохранение evidence boundary. Payload параметров нельзя выдавать за экономию всей RAM.

**Компромиссы:** CPU transient при чтении полного checkpoint остаётся; различия вектора не строго побитовые; малая выборка не даёт качества/скорости каждой комбинации.

**Результат:** малая image-only probe и source change; ablation дала rank1 во всех семи вариантах на трёх owner-confirmed примерах. **Источники:** [image-only report](specs/candidate-i-http/image-only-load-report.md), [ablation](specs/corpus-optimization/model-ablation-report.md), [research summary](specs/corpus-optimization/research-summary.md).

## 9. Артефакты системного анализа

Оценка ниже — оценка содержательности для портфолио, а не новое formal review. Авторство каждого текста и долю ручной/LLM работы следует уточнить у автора.

| Артефакт | Расположение | Актуальность и качество проработки |
|---|---|---|
| Цель, проблема, scope, роли | [ART-01](docs/analysis/01-vision-and-scope.md), [ART-02](docs/analysis/02-stakeholders-and-glossary.md) | Утверждённая базовая семантика; явно отделены бизнес-эффект и неустановленные показатели |
| AS-IS и TO-BE бизнеса | [ART-03](docs/analysis/03-as-is.md), [ART-04](docs/analysis/04-to-be.md) | Есть интервью/evidence и пределы выводов; AS-IS не представлен как полный наблюдённый workflow |
| Бизнес-правила | [ART-05](docs/analysis/05-business-rules.md) | Разделены тождество, вариант, результат поиска и жизненный статус; важная аналитическая дисциплина |
| UC/FR базового MVP | [ART-06](docs/analysis/06-user-scenarios-and-functional-requirements.md) | Единственный CHECK-сценарий и индекс дополнительных пакетов; есть альтернативные исходы |
| UC/FR пополнения | [functional requirements](specs/corpus-optimization/functional-requirements.md) | Утверждённый пакет, UC-007–010 и 52 FR; готовность/STOP/retry/publication описаны отдельно |
| Данные и NFR | [ART-07](docs/analysis/07-data-requirements.md), [ART-08](docs/analysis/08-non-functional-requirements.md) | Есть ограничения данных и числовые критерии; для новой итерации остаётся разрыв с достигнутыми результатами |
| Traceability/acceptance | [ART-09](docs/analysis/09-acceptance-criteria-and-traceability.md), [acceptance report](specs/001-corpus-replenishment/acceptance-verification-report.md) | FR связаны с exact tests; различаются synthetic/partial/real evidence. Не все сценарии стали runtime PASSED |
| Источники, решения и gaps | [ART-00](docs/analysis/00-source-and-decision-register.md), [decisions](docs/analysis/registers/decisions.md), [gaps](docs/analysis/registers/gaps-and-package.md) | Есть ACCEPTED/SUPERSEDED и происхождение; ранние решения не переписываются задним числом |
| Архитектура HLD/LLD | [nail HLD](docs/architecture/nail-search-hld.md), [nail LLD](docs/architecture/nail-search-lld.md), [HLD пополнения](specs/corpus-optimization/hld.md) | Детальны, но разного статуса и даты; старые NOT_RUN/предложения требуют пояснения при передаче |
| C4 | [Structurizr DSL](docs/architecture/diagrams/nail-search-components.dsl) | Существующий исходник компонентных представлений; не подтверждена новая compiler/render validation |
| Sequence diagrams | [query](docs/architecture/diagrams/nail-search-query.puml), [catalog](docs/architecture/diagrams/nail-search-catalog.puml), [publication](specs/corpus-optimization/hld-diagrams/publication.svg) | Показывают вызовы и транзакционные границы; ограничения визуальной генерации описаны в README |
| Логическая и физическая модель | [data-model](specs/001-corpus-replenishment/data-model.md), [migration0009](migrations/versions/nail_search_v1.py), [0010](migrations/versions/corpus_replenishment_v1.py) | Хорошо выражены identity/ownership/immutability; самостоятельный полный ERD не найден |
| OpenAPI и ошибки | [OpenAPI](docs/architecture/candidate-i-http.openapi.json), [HTTP contract](docs/architecture/candidate-i-http-contract.md) | Wire fields/caps/Problem codes проработаны; заголовок NOT_RUN устарел относительно поздних отчётов |
| ADR-подобные карточки | [research пополнения](specs/001-corpus-replenishment/research.md), [research HTTP](specs/candidate-i-http/research.md) | Реальные alternatives/rationale/constraints. Формат не следует объявлять полноценной отдельной ADR-системой для каждого решения |
| State/lifecycle contracts | [lifecycle](specs/001-corpus-replenishment/contracts/lifecycle.md), [checkpoint](specs/001-corpus-replenishment/contracts/checkpoint.md), [catalog](specs/001-corpus-replenishment/contracts/catalog.md) | Наиболее сильные материалы о сбоях, ownership, commit uncertainty и восстановлении |
| Spec-driven пакет | [spec](specs/001-corpus-replenishment/spec.md), [plan](specs/001-corpus-replenishment/plan.md), [tasks](specs/001-corpus-replenishment/tasks.md) | Согласованные документы, provenance baseline и выполнение по этапам; заполненный tasks не означает deployment |
| Проверки и дефекты | [final-code-review](specs/001-corpus-replenishment/final-code-review.md), [runtime probes](specs/001-corpus-replenishment/runtime-probe-report.md), [journal](docs/task-quality-journal.md) | Неудачные попытки и review findings сохраняются; тестовые количества нельзя складывать без учёта пересечения |

## 10. Инженерные практики

| Практика | Намерение и фактическое применение | Ограничение доказательства |
|---|---|---|
| Modular architecture | `core/corpus/search/infrastructure/web`, самостоятельные controllers и adapters | Названия каталогов сами по себе не доказывают чистые границы всего legacy-кода |
| Hexagonal architecture | Application-owned Protocol ports, immutable DTO; внешние SDK/SQL/HTTP снаружи | Подтверждено для нового nail/replenishment ядра, не всего проекта |
| Clean Architecture principles | Dependency direction проверяется AST-тестами | Не найдено основание называть каждый исторический модуль полностью Clean Architecture |
| Spec-driven development | Spec Kit, spec→plan→tasks, нормативные ART и scoped implementation | `.specify` constitution остаётся шаблоном по plan; нельзя называть её принятой конституцией |
| Contract-first | HTTP v0.1 принят до implementation, есть OpenAPI и wire tests | Production cutover контрактом не подтверждён |
| TDD | Метод утверждён 4 октября; baseline/DTO/review reports содержат поведенческие RED→GREEN | Исторический отчёт не подтверждает отдельный RED каждого параметризованного теста |
| Unit/contract testing | Pure matching, DTO, fake clock, ASGI/MockTransport и injected model bindings | Успех doubles не означает real SDK/inference success |
| Integration/native testing | Owned synthetic PostgreSQL, migration downgrade/upgrade, leases, Unix socket и process lifecycle | Working DB и real fault recovery остаются отдельными проверками |
| Controlled ML experiments | Freeze input/model/code/profile identity, finite budgets и restricted evidence | Один happy path либо три queries не являются endurance/quality benchmark |
| Source manifests | Baseline code hashes, model manifests, fingerprints и profile SHA | Hash подтверждает identity; не подтверждает смысл/качество данных |
| Docker | PostgreSQL и отдельные owned test DB | Приложение не показано как полностью контейнеризированная система |
| CI/CD | Локальные scripts и test/lint evidence присутствуют | `.github` в текущем дереве отсутствует; иной CI не установлен исследованием. Automated deployment не подтверждён |
| Безопасность данных | Loopback, private directories, manifests, секреты/данные вне Git, delivery check | Это не external security audit и не enterprise IAM |
| Code review | Независимые read-only reviewers и записи исправлений | Последнее review сохранило REWORK; повторного independent PASS нет |

Источники: [метод разработки](docs/development-method.md), [nail dependency tests](tests/test_nail_dependency_boundaries.py), [replenishment boundary tests](tests/test_replenishment_boundaries.py), [baseline report](specs/001-corpus-replenishment/baseline-transfer-report.md), [final review](specs/001-corpus-replenishment/final-code-review.md), [check_delivery.sh](scripts/check_delivery.sh), [plan](specs/001-corpus-replenishment/plan.md).

### Что известно о тестировании без новых запусков

- Baseline transfer report: 229 selected model-free checks после корректного PYTHONPATH; DTO checks отдельно. Это сохранённый отчёт, не текущий full suite.
- Acceptance report: 175 passed / 1 setup error в общем B1, отдельный diagnostic pass и 443 unit/Web checks. Первичная DB-readiness причина осталась UNKNOWN; отказ не скрыт.
- Поздний final review report: 194 passed в выбранном общем integration/native наборе и отдельно 300 passed в немодельном наборе; выборки пересекаются, full repository suite не запускался.
- Real runtime report: один полный цикл прежней frozen версии, временная БД удалена, старый grant consumed. Поздние исправления этот ML-run не покрывает.

Источники каждой строки: [baseline-transfer](specs/001-corpus-replenishment/baseline-transfer-report.md), [acceptance](specs/001-corpus-replenishment/acceptance-verification-report.md), [final review](specs/001-corpus-replenishment/final-code-review.md), [runtime probe](specs/001-corpus-replenishment/runtime-probe-report.md).

## 11. Сильные стороны для портфолио

| Особенность | Какую компетенцию показывает | Чем доказать и где ограничить утверждение |
|---|---|---|
| Разделение поиска и бизнес-решения | Предметное моделирование: similarity, тождество, вариант, жизненный статус — разные понятия | ART-01/05/06 и DEC-053; не заявлять автоматическое принятие товара |
| Превращение проблемы памяти в контракт поведения | Работа с ограничениями/NFR: warning/STOP, режимы, deadline, ручной retry, готовность | [ФТ пополнения](specs/corpus-optimization/functional-requirements.md), [HLD](specs/corpus-optimization/hld.md); не заявлять измеренную экономию RAM |
| Полноценный HTTP-contract boundary | API-анализ: схемы, identity, caps, errors, timeout/cancel, readiness | [OpenAPI](docs/architecture/candidate-i-http.openapi.json) + adapter/service tests; не смешивать внутренний API и public product API |
| Модель публикации каталога | DB/transaction design: revisions, snapshots, CAS, fencing, receipt и UNKNOWN | [data-model](specs/001-corpus-replenishment/data-model.md), [catalog contract](specs/001-corpus-replenishment/contracts/catalog.md), migration0010 |
| Трассировка требований к проверкам | Acceptance design: 52 FR, exact tests, partial/real evidence | [ART-09](docs/analysis/09-acceptance-criteria-and-traceability.md); не превращать mapping в passed всех scenarios |
| Обоснованные alternatives и честные ограничения | Архитектурная аргументация, отказ от неподтверждённого вывода | [research](specs/001-corpus-replenishment/research.md), [ablation](specs/corpus-optimization/model-ablation-report.md), [memory diagnosis](specs/candidate-i-http/memory-pressure-diagnosis.md) |
| Управление разработкой с LLM и review | Проверяемый процесс: owner choices, manifests, RED/GREEN, ошибки и независимый review | [development method](docs/development-method.md), [journal](docs/task-quality-journal.md), [final review](specs/001-corpus-replenishment/final-code-review.md); уточнить личный вклад автора |

Эти особенности подтверждают наличие аналитических и инженерных артефактов. Для утверждения «я спроектировал/разработал» требуется подтвердить собственное участие автора, а не только наличие файлов и Git author. Тексты явно описывают разработку с LLM; портфолио следует честно объяснить, что автор определял, проверял и принимал лично.

## 12. Слабые места и открытые вопросы

### Подтверждённые расхождения и ограничения

| Наблюдение | Источники и фактическое состояние | Значение для портфолио |
|---|---|---|
| README/current-context описывают только Gate 2 | [README](README.md) и [current-context](docs/analysis/current-context.md): Gate 3 не начат. Git `59087af/ba49504` и новые source показывают более позднюю работу | Это состояние конкретной ветки/устаревшего router, а не доказательство отсутствия последующих этапов во всём проекте |
| Штатный Web не связан с новым ядром | [main](src/product_search/main.py) собирает только DB/image storage; [Web](src/product_search/web/app.py) показывает disabled upload. Full search routes в другой worktree | Нельзя передать текущий checkout как готовое demo поиска без отдельной интеграции |
| Документы сохраняют ранние NOT_RUN | HLD/API/data-model/plan содержат предложения/неприменённую схему; поздние [runtime](specs/001-corpus-replenishment/runtime-probe-report.md) и [review](specs/001-corpus-replenishment/final-code-review.md) описывают выполненное | Нужна дата и scope каждого утверждения; код подтверждает наличие, отчёт — конкретную проверку |
| Чекбоксы 050/051 не равны independent PASS | [tasks](specs/001-corpus-replenishment/tasks.md) завершены; final-review сохраняет 5 Important и отсутствие повторного независимого review | Возможный разрыв процедуры: применимость требования повторного review к шкале Important нужно уточнить, а не объявить всё принятым |
| Исправления после real probe | Последняя real success относится к старому frozen package, затем изменены authorization/socket/SQL deadline/hash paths | Свежая версия не наследует прежнее real runtime evidence |
| HTTPX declaration не совпадает с поздним планом | [adapter](src/product_search/infrastructure/nail_ml_adapters.py) требует HTTPX; текущий [pyproject](pyproject.toml) содержит HTTPX только в dev. T044 в [HTTP tasks](specs/candidate-i-http/tasks.md) отмечает runtime declaration как выполненное | Разные checkout/config snapshots; clean production install из одного pyproject не подтверждён |
| Нет полной сборки специализированного корпуса | [T051–T055](specs/candidate-i-http/tasks.md) не закрыты; build100 частичный, manual20 test-only | Нельзя заявлять готовый поиск по всем 674 фото или working publication100 |
| Формальные NFR не проверены | [ART-08](docs/analysis/08-non-functional-requirements.md): 80% запросов≤5с, Recall thresholds и 300 размеченных examples. Ablation — 3 queries, а 49,690с — build probe с setup/cleanup | Условия и разные операции не сравниваются напрямую; достижение метрик UNKNOWN |
| Малый и неоднородный subset | [manual20](specs/candidate-i-http/manual-quality20-report.md): 19 nail products и 1 temporary tattoo; ablation inputs отличаются по SHA, но независимость ракурсов не доказана | Нужны сложные примеры, coverage и категоризация, прежде чем переносить вывод на весь бизнес |
| Источник memory pressure не установлен | [diagnosis](specs/candidate-i-http/memory-pressure-diagnosis.md), [summary](specs/corpus-optimization/research-summary.md) отделяют RSS/MPS/host pressure | Не заявлять «утечка устранена» или «память снижена на 1,288 GiB» |
| Matching плохо масштабируется без отдельного исследования | [assignment](src/product_search/search/nail_matching.py) exponential по smaller region set; [service](src/product_search/search/nail_service.py) перебирает пары фото каталога | Resource cap защищает запуск, но не доказывает требуемую скорость/полноту на большом каталоге |
| Deployment/retention/GC незавершены | [final review](specs/001-corpus-replenishment/final-code-review.md) оставляет cutover/working DB/GC вне scope | Постоянное накопление revisions/artifacts и operational rollback требуют отдельной проработки |
| Локальные внешние ссылки и незакоммиченная работа | HLD содержит worktree links, новые source untracked; baseline перенесён выборочно | Для другого ИИ нужен согласованный source bundle, а не только branch name |
| Фактические данные корпуса минимальнее бизнес-модели | [product_records migration](migrations/versions/0002_corpus_versions.py) явно содержит ID/category/source row/image path; ART требуют доступную историю/статусы | Полный путь получения прошлых бизнес-решений/описаний для всех кандидатов не доказан одной этой таблицей; не путать evaluation labels с историей ассортимента |

### Вопросы, которые вероятны на интервью

Почему не достаточно одной модели? Как работает сравнение разного числа ногтей? Почему выбирается лучшая пара ракурсов? Чем техническое `NO_NAILS` отличается от `NEW`? Что случится при crash между файловой записью и commit? Как узнать, была ли publication успешной при потере ответа? Какой snapshot увидит concurrent query? Что не покрывает one-photo probe? Где работает текущее demo? Как отделён личный вклад от генерации LLM?

Ответы на часть вопросов уже присутствуют в matching/HTTP/lifecycle/catalog contracts. На качество ансамбля, реальный масштаб, весь business-effect и авторство доказательства недостаточны. Эти ограничения следует сохранять в рассказе, а не скрывать за числом тестов.

## 13. Материалы для портфолио

Здесь перечислены **существующие** материалы. Презентация, сайт, screenshots или новые диаграммы в рамках исследования не создаются.

| Материал | Что показывает | Условие использования |
|---|---|---|
| [ART-03 AS-IS](docs/analysis/03-as-is.md) и [ART-04 TO-BE](docs/analysis/04-to-be.md) | Переход от ручной проблемы к границе продукта | Выбрать компактные разделы; интервью/observations не называть measured business outcomes |
| [ART-05](docs/analysis/05-business-rules.md), [ART-06](docs/analysis/06-user-scenarios-and-functional-requirements.md) | Семантика статусов, actor и UC/FR | Пояснить отличие baseline от нового per-nail этапа |
| [Components SVG](specs/corpus-optimization/hld-diagrams/components.svg) | Процессы, управление и хранилища | Подписать как архитектуру пополнения; наличие схемы не доказывает активацию |
| [Ports/adapters SVG](specs/corpus-optimization/hld-diagrams/ports-adapters.svg) | Границы ядра и direction of dependencies | Приложить [ports source](src/product_search/search/replenishment_ports.py) как подтверждение |
| [Publication SVG](specs/corpus-optimization/hld-diagrams/publication.svg) | Transaction boundary и чтение immutable snapshot | Совместить с моделью данных и источником publication contract |
| [Resume SVG](specs/corpus-optimization/diagrams/to-be-resume.svg) | STOP, сохранение прогресса и отдельный resume | Не утверждать real crash/resume на моделях |
| [C4 DSL](docs/architecture/diagrams/nail-search-components.dsl) и [query sequence](docs/architecture/diagrams/nail-search-query.puml) | C4/sequence как инженерные исходники | Объяснить дату/status и отсутствие новой compiler validation |
| [OpenAPI](docs/architecture/candidate-i-http.openapi.json) + [HTTP contract](docs/architecture/candidate-i-http-contract.md) | DTO, wire/error matrix, identity, timeouts | Удалить из будущего публичного bundle restricted inputs; контрактные поля безопасны |
| [Data-model](specs/001-corpus-replenishment/data-model.md) + [migration0010](migrations/versions/corpus_replenishment_v1.py) | FK, states, revisions и receipts | Это логическая таблица и SQL, а не готовый полный ERD |
| [FR](specs/corpus-optimization/functional-requirements.md) + [ART-09](docs/analysis/09-acceptance-criteria-and-traceability.md) | Трассировка и ошибки/альтернативы | Показывать одну цельную цепочку FR→contract→test→evidence вместо всех 52 строк |
| [Research](specs/001-corpus-replenishment/research.md) | Реальные alternatives и tradeoffs | Не дописывать историю выбора из общих знаний |
| [Runtime report](specs/001-corpus-replenishment/runtime-probe-report.md) + [final review](specs/001-corpus-replenishment/final-code-review.md) | Реальная проба, диагностика и исправления | Сохранить четыре failed attempts, scope одного фото и отсутствие повторного real run |
| [Ablation report](specs/corpus-optimization/model-ablation-report.md) | Проверяемый эксперимент и отказ от преждевременного вывода | 3/3 только на трёх примерах; не «100% точность» |
| [Manual20 report](specs/candidate-i-http/manual-quality20-report.md) | Наличие UI, feedback и workflow ручной оценки | Новый screenshot в исследовании не получен; существующие фото товаров не публиковать без классификации/разрешения |

Публичные screenshots найденного manual UI нельзя восстановить из одного HTML и объявить реальным screenshot. Исходники интерфейса доступны в [расширенном Web](../../../.codex/worktrees/candidate-i-http/Ai/src/product_search/web/app.py); browser evidence описан в reports. Входные фотографии и изображения кандидатов restricted, поэтому в будущие материалы следует брать только согласованные безопасные примеры. Источник ограничения: [governance](docs/analysis/governance.md), [Gate 2](docs/gate-2.md).

## 14. Executive Summary

Проект исследует поиск ранее рассмотренных товаров по фотографии. Его бизнес-контекст — работа с ассортиментом, где одна позиция встречается по разным ссылкам и изображениям, а сотрудники сверяют её с таблицей и собственной памятью. Приложение должно возвращать вероятных кандидатов и доступную историю, помогая человеку проверить совпадение. Оно не принимает решение о включении товара в ассортимент. В базовом MVP оставлена одна роль CHECK; создание карточек, изменение статусов и дальнейшее рассмотрение происходят вне продукта. Это документированная граница, а не ограничение, придуманное для портфолио. Измеренная экономия времени сотрудников пока отсутствует. [ART-01](docs/analysis/01-vision-and-scope.md), [ART-03](docs/analysis/03-as-is.md), [ART-06](docs/analysis/06-user-scenarios-and-functional-requirements.md).

В проекте существуют несколько архитектурных этапов. Базовый локальный сервис использует Python, FastAPI, PostgreSQL и файловое хранилище вне Git. Первоначальный импорт XLSX принят владельцем: сохранённый отчёт содержит 674 включённые и 861 отклонённую строку. Импорт учитывает критические ошибки и отдельно восстанавливает незавершённые операции. Следующий этап добавил поиск по целым изображениям: embeddings трёх моделей, точное сравнение в pgvector, объединение рангов через RRF и выдачу до десяти кандидатов. Его реализация сохранена в отдельной Git-линии и не объединена с основной веткой. [Gate 2](docs/gate-2.md), [исторический search source](../../../.codex/worktrees/1eaf/Ai/src/product_search/search/fused_service.py).

Специализированный поиск накладных ногтей меняет единицу сравнения. Модуль локализации выделяет области, backend создаёт отдельные обрезки на белом фоне, а OpenCLIP, DINOv2 и SigLIP2 формируют векторы каждой области. Алгоритм ищет наилучшее однозначное соответствие между областями запроса и каталожного фото. Одну каталожную область нельзя использовать дважды; отсутствующее соответствие даёт нулевой вклад. Для товара выбирается лучшая пара ракурсов. Сходство не является вероятностью тождества, отсутствие обнаруженных ногтей не означает новый товар, а ошибка модели остаётся технической ошибкой. Ядро и эти правила представлены в коде. [Matching](src/product_search/search/nail_matching.py), [service](src/product_search/search/nail_service.py).

Отдельный HTTP-сервис Candidate I отделяет окружение локализации от backend. Контракт описывает PNG и JSON metadata, fingerprints, полноразмерные маски, лимиты, readiness и согласованные коды ошибок. Клиент не повторяет POST автоматически; потеря клиента не освобождает занятую модель до завершения actual worker. Application-owned ports и immutable DTO отделяют алгоритмы от HTTP, SQL, файловой системы и ML-библиотек. Это конкретный пример контрактного проектирования, а не только декларация архитектурного стиля. При этом текущий штатный Web-вход ещё не подключает новый поиск; более полный интерфейс найден в другой рабочей копии. [HTTP contract](docs/architecture/candidate-i-http-contract.md), [ports](src/product_search/search/nail_ports.py), [main](src/product_search/main.py).

Проблемы памяти привели к отдельному решению пополнения каталога. Вместо длинного монолитного прохода вводятся последовательные тяжёлые стадии, durable checkpoints и неизменяемые редакции товаров. Снимок состава каталога ссылается на готовые редакции, поэтому публикация одного товара не требует пересчёта остальных vectors. Владение режимом, fencing epoch, CAS, transaction receipt и различение FAILED/UNKNOWN защищают от поздних результатов и неопределённости commit. Контракты описывают остановки, ручной повтор, восстановление и границу файловой системы с БД. [Research](specs/001-corpus-replenishment/research.md), [data-model](specs/001-corpus-replenishment/data-model.md), [catalog contract](specs/001-corpus-replenishment/contracts/catalog.md).

Сохранённая проба подтверждает полный реальный цикл для одного фото: локализация, десять crops, три encoder, тридцать vectors, четыре checkpoints и публикация во временную БД. Время 49,690 секунды включает подготовку и очистку, поэтому это не скорость пользовательского поиска. После пробы независимое review нашло пять важных дефектов. Исполнитель исправил их и провёл выбранные немодельные и интеграционные проверки; повторный независимый PASS и новый real-ML запуск исправленной версии не зафиксированы. Большие партии, working cutover и качество поиска остаются отдельными неподтверждёнными областями. [Runtime report](specs/001-corpus-replenishment/runtime-probe-report.md), [final review](specs/001-corpus-replenishment/final-code-review.md).

Для портфолио наиболее сильны предметная семантика, управляемый scope, API-contract, модель snapshots и traceability требований к проверкам. Проект содержит ART, HLD/LLD, C4 и sequence sources, OpenAPI, физические ограничения БД и документированные alternatives. Ограничения существенны: официальные Recall/SLA не подтверждены, полный специализированный корпус не собран, многие файлы не закоммичены, некоторые статусы устарели. Три удачных запроса в ablation не дают общей точности и не обосновывают удаление модели. Автору важно объяснить личный вклад и участие LLM. Достоверный рассказ здесь — о продуманной локальной системе и проверяемом процессе исследования, с явными пределами достигнутого результата. [ART-09](docs/analysis/09-acceptance-criteria-and-traceability.md), [ablation](specs/corpus-optimization/model-ablation-report.md), [development method](docs/development-method.md).

## 15. Десять наиболее интересных фактов

| Факт | Почему интересен | Источник и предел |
|---|---|---|
| MVP ограничен CHECK и не меняет товарные записи | Разделяет поиск и бизнес-workflow | [ART-06](docs/analysis/06-user-scenarios-and-functional-requirements.md), DEC-053 |
| Первоначальный импорт принят для 674 записей | Реальная связь требований к данным с evidence импорта | [Gate 2](docs/gate-2.md); это не 674 успешно проиндексированных фото |
| В проекте два разных алгоритма fusion | Эволюция от RRF целых фото к assignment областей | [исторический RRF](../../../.codex/worktrees/1eaf/Ai/src/product_search/search/rrf.py), [matching](src/product_search/search/nail_matching.py) |
| Одна каталожная область используется не более одного раза | Предметное правило отражено в оптимизационном алгоритме | [assignment](src/product_search/search/nail_matching.py); budget ограничивает сложность |
| HTTP timeout не освобождает native inference | Проработана важная граница транспортной отмены и ресурса | [I app](services/candidate_i/app.py), [HTTP contract](docs/architecture/candidate-i-http-contract.md) |
| Snapshots хранят состав, а не копию всех vectors | Инкрементальная публикация без полного пересчёта | [catalog contract](specs/001-corpus-replenishment/contracts/catalog.md), [migration0010](migrations/versions/corpus_replenishment_v1.py) |
| Commit uncertainty выделена в UNKNOWN | Защита от ложного повторного действия | [publication repository](src/product_search/infrastructure/replenishment_repository.py), [retry-report](specs/001-corpus-replenishment/retry-report.md) |
| Один real цикл сохранил 10 областей и 30 vectors | Подтверждён полный технический путь ограниченного объёма | [runtime report, пятая проба](specs/001-corpus-replenishment/runtime-probe-report.md); временная БД, прежний frozen code |
| Семь комбинаций моделей дали одинаковый rank1 на трёх запросах | Отрицательный результат исследования: набор не различает варианты | [ablation-report](specs/corpus-optimization/model-ablation-report.md); не официальный benchmark |
| 52 FR связаны с конкретными проверками | Демонстрирует acceptance/traceability работу аналитика | [ART-09](docs/analysis/09-acceptance-criteria-and-traceability.md); mapping не равен runtime PASS всех FR |

## 16. Вопросы автору, на которые нет достаточного ответа

1. **Каков ваш личный вклад?** Какие интервью, требования, модели, решения, review и проверки выполнены вами; какие подготовлены LLM и как вы их проверяли? Git author и готовый файл этого не устанавливают.
2. **Какую версию показывать как итоговую?** Текущий checkout с новым core, отдельный manual20 или исторический Gate 4? Одной ветки, воспроизводящей весь пользовательский путь, исследование не установило.
3. **Есть ли разрешение на публичные материалы?** Какие business diagrams, sanitized interface images и названия участников/источников допустимы в портфолио? Исходные данные пока restricted.
4. **Какой эффект нужен бизнесу и как измерять baseline?** Частота повторных находок, время проверки, ошибки и стоимость пока не измерены.
5. **Где канонически хранится история решений по товару?** Как она доставляется в кандидаты, насколько заполнена, как связана с evaluation labels и кто отвечает за конфликты?
6. **Какие критерии качества действуют для нового алгоритма?** Нужно ли применять baseline ART-08 целиком или отдельную утверждённую методику для per-nail? Принятие новой автоматической SAME/NEW/VARIANT классификации не доказано.
7. **Как будет построена независимая контрольная выборка?** Другие ракурсы, близкие дизайны, отрицательные примеры, источники фото, правила owner labels и coverage категорий ещё не закрыты официальным benchmark.
8. **Почему выбраны именно эти три модели и fusion parameters?** Есть фактические эксперименты, но полного первичного rationale выбора ensemble/RRF60 нет.
9. **Нужно ли менять состав моделей?** Сокращение не принято; малая ablation не различает качество и не измеряет память/скорость каждого варианта.
10. **Когда и как подтвердить масштаб?** Пять фото — принятое ограничение запуска, а не доказанная вместимость; нет real evidence нескольких товаров/партий и большого каталога.
11. **Что считать окончательным review последнего diff?** Как шкала Important соотносится с Major, нужен ли повторный независимый review после пяти исправлений и owner acceptance?
12. **Как воспроизвести окружение на другом Mac?** Какие source snapshots, service locks, ML environments и private inputs входят в согласованный bundle? Текущий pyproject недостаточен для полной сборки.
13. **Каков operational cutover/rollback?** Кто применяет working migration, переключает search backend и подтверждает корректный состав каталога? Эти операции не выполнены исследованием.
14. **Каковы retention и GC для нового механизма?** Когда удалять старые snapshots/revisions, orphan artifacts и private evidence, сохраняя действующие запросы и возможность восстановления?
15. **Что действительно работало с реальными пользователями?** Количество проверок manual20, сохранённые final labels и полнота отзывов неизвестны. Положительная реплика не заменяет статистику.

## 17. Что приложить к отчёту для следующего анализа

Минимальный комплект должен показывать одну непрерывную цепочку: проблема → scope → требования → контракт → модель/код → проверка → ограничения. Сам отчёт не содержит restricted inputs и не заменяет исходники.

### Бизнес и требования

- [ART-01](docs/analysis/01-vision-and-scope.md), [ART-03](docs/analysis/03-as-is.md), [ART-04](docs/analysis/04-to-be.md), [ART-05](docs/analysis/05-business-rules.md), [ART-06](docs/analysis/06-user-scenarios-and-functional-requirements.md).
- [ART-07](docs/analysis/07-data-requirements.md), [ART-08](docs/analysis/08-non-functional-requirements.md), [ART-09](docs/analysis/09-acceptance-criteria-and-traceability.md), [решения](docs/analysis/registers/decisions.md).
- [Nail-search functions](docs/analysis/nail-search-v1/06-functions.md), [open issues](docs/analysis/nail-search-v1/10-open-items.md).
- [TO-BE пополнения](specs/corpus-optimization/to-be.md), [ФТ](specs/corpus-optimization/functional-requirements.md), [HLD](specs/corpus-optimization/hld.md).

### Архитектура и контракты

- [Nail HLD](docs/architecture/nail-search-hld.md), [LLD](docs/architecture/nail-search-lld.md), [OpenAPI](docs/architecture/candidate-i-http.openapi.json), [HTTP contract](docs/architecture/candidate-i-http-contract.md).
- [Spec](specs/001-corpus-replenishment/spec.md), [plan](specs/001-corpus-replenishment/plan.md), [research](specs/001-corpus-replenishment/research.md), [data-model](specs/001-corpus-replenishment/data-model.md), [tasks](specs/001-corpus-replenishment/tasks.md).
- Контракты [application](specs/001-corpus-replenishment/contracts/application.md), [checkpoint](specs/001-corpus-replenishment/contracts/checkpoint.md), [lifecycle](specs/001-corpus-replenishment/contracts/lifecycle.md), [catalog](specs/001-corpus-replenishment/contracts/catalog.md), [CLI](specs/001-corpus-replenishment/contracts/cli.md).
- Существующие схемы из [architecture/diagrams](docs/architecture/diagrams/nail-search-components.dsl), [HLD-diagrams](specs/corpus-optimization/hld-diagrams/README.md), [AS-IS/TO-BE diagrams](specs/corpus-optimization/diagrams/README.md), включая `descriptions.json` и README о способе генерации.

### Код и доказательства

- Поисковое ядро: [nail_contracts](src/product_search/search/nail_contracts.py), [nail_ports](src/product_search/search/nail_ports.py), [nail_image_processor](src/product_search/search/nail_image_processor.py), [nail_matching](src/product_search/search/nail_matching.py), [nail_service](src/product_search/search/nail_service.py).
- Пополнение: [controller](src/product_search/search/corpus_replenishment.py), [replenishment contracts](src/product_search/search/replenishment_contracts.py), [ports](src/product_search/search/replenishment_ports.py), [application](src/product_search/infrastructure/replenishment_application.py), [repository](src/product_search/infrastructure/replenishment_repository.py), [supervisor](src/product_search/infrastructure/replenishment_supervisor.py), [artifacts](src/product_search/infrastructure/replenishment_artifacts.py).
- HTTP/runtime: [I app](services/candidate_i/app.py), [binding](services/candidate_i/binding.py), [wire](src/product_search/infrastructure/nail_wire.py), [ML adapters](src/product_search/infrastructure/nail_ml_adapters.py), [host](src/product_search/infrastructure/replenishment_host.py), [workers](src/product_search/infrastructure/replenishment_workers.py), [runtime binding](src/product_search/infrastructure/replenishment_runtime_binding.py).
- Миграции [0002](migrations/versions/0002_corpus_versions.py), [0004](migrations/versions/0004_import_operations.py), [0005](migrations/versions/0005_gate3_search.py), [0009](migrations/versions/nail_search_v1.py), [0010](migrations/versions/corpus_replenishment_v1.py); [pyproject](pyproject.toml), [Compose](docker-compose.yml), [main](src/product_search/main.py).
- Проверки: [matching tests](tests/test_nail_matching.py), [HTTP adapter tests](tests/test_candidate_i_http_adapter.py), [service tests](tests/test_candidate_i_http_service.py), [publication tests](tests/test_replenishment_publication.py), [lifecycle tests](tests/test_replenishment_lifecycle.py), [resume tests](tests/test_replenishment_resume.py), [review fixes](tests/test_replenishment_review_fixes.py).
- Evidence: [baseline transfer](specs/001-corpus-replenishment/baseline-transfer-report.md), [acceptance](specs/001-corpus-replenishment/acceptance-verification-report.md), [runtime](specs/001-corpus-replenishment/runtime-probe-report.md), [final review](specs/001-corpus-replenishment/final-code-review.md), [manual20](specs/candidate-i-http/manual-quality20-report.md), [ablation](specs/corpus-optimization/model-ablation-report.md), [research summary](specs/corpus-optimization/research-summary.md).
- Исторический bundle из `ba49504`: `src/product_search/search/fused_service.py`, `exact_search.py`, `rrf.py`, `multiphoto.py`, `evaluation.py`, `src/product_search/web/app.py`, `docs/gate-3.md`, `docs/gate-4.md`. Для patch-wise — `c064137:docs/patchwise-retrieval-experiment-report.md` и соответствующий source. Получать через read-only Git; не считать опубликованными на GitHub автоматически.

Не прикладывать без отдельного решения исходный XLSX, product IDs/row values, фотографии, model weights, private manifests с локаторами, query vectors/owner labels, runtime-env, grants и полные execution logs. Новый bundle должен явно назвать ветку/commit, незакоммиченные файлы и даты reports, чтобы следующий исследователь не спутал историческую проверку с текущей реализацией.
