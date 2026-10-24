# Будущая проверка и запуск

2026-10-21. План полного запуска; отдельные части уже проверены.
Фактические результаты, test DB cleanup и ограничения — в
[отчёте реализации](implementation-progress.md). Команды ниже не означают,
что все перечисленные файлы уже готовы к запуску.

## До реализации

Утвердить исходный DRAFT-пакет, HLD и этот план; выбрать рабочий checkout
после проверки branch/worktrees/dirty. Подготовка не разрешает reset, push,
миграции или запуск моделей. Конституция-шаблон не является новым правилом.
Активный Spec Kit feature — specs/002-local-test-stand; Git-ветка прежняя.

## Model-free разработка после утверждения

Тесты создаются до поведения. Для каждого блока: наблюдаемый RED по нужному
требованию → минимальный GREEN → REFACTOR. Предполагаемые команды:

```bash
PYTHONPATH=src .venv/bin/python -m pytest tests/test_stand_contracts.py tests/test_stand_boundaries.py
PYTHONPATH=src .venv/bin/python -m pytest tests/test_stand_application.py tests/test_stand_ranking.py
PYTHONPATH=src .venv/bin/python -m pytest tests/test_stand_api.py tests/test_stand_recalculation.py tests/test_stand_history.py tests/test_stand_delete.py
```

Использовать синтетические RGB/vectors/fake clock/process/storage. Никакого
подключения к рабочему DSN, SDK или реальным фото по умолчанию. Импорт main
не должен создавать приложение или загружать модели как побочный эффект.
Существующие функции не запускаются автоматически вслед за успешными тестами.

## PostgreSQL и процессы — отдельные допуски

До integration tests предоставить явно выделенную временную test DB
с проверяемой идентичностью/владением. Не угадывать DSN из рабочего environment.
Миграция новой схемы и rollback проверяются только на ней; при сомнении STOP.
Для fake subprocess probe использовать тестовый executable без SDK, конечный
deadline, известного owner, закрытые временные директории и teardown.

Предполагаемые проверки после такого допуска:

```bash
PYTHONPATH=src .venv/bin/python -m pytest -m integration tests/test_stand_repository.py
PYTHONPATH=src .venv/bin/python -m pytest tests/test_stand_jobs_process.py
```

Ни одна из этих команд не выдаёт новый допуск сама по себе. Быстрые unit-версии
тестов используют подмены; native/process smoke помечается и включается явно.

## Браузер

После реализации тестового helper: tests/helpers/run_stand_fixture.py поднимает
только fake-сборку на 127.0.0.1, с временными синтетическими данными.
Не добавлять UI-переключатель «реальный/fake» в продуктовый поток.
Сравнить со ссылкой владельца по [UI-контракту](contracts/ui.md): загрузка,
2/4 выдачи, окна областей, busy; дополнительно новые состояния v0.3.
Проверить network: фото/маски/vectors не отправляются наружу, CDN отсутствуют.
Сохранить screenshots/trace в private test-output, не копировать реальные фото в Git.

## Реальная Mac-проверка — после отдельного разрешения

Нужны: проверенный manifest корпуса/моделей, owner execution package с конечными
пределами, совместимый профиль, отсутствие чужого worker, права private roots,
подтверждённая test/working DB идентичность. Приложение без профиля can_start false.
Предполагаемый запуск после реализации:

```bash
MVP_MODE=stand MVP_STAND_PROFILE=/absolute/private/approved-stand-profile.json .venv/bin/python -m product_search.main
```

Путь — обозначение входа, не существующий разрешённый файл. MVP_DATA_DIR и
настройки БД задаются пользователем безопасно, без вывода secrets. Слушать строго
127.0.0.1; завершение командой процесса, не кнопкой отмены задания.

## Контрольные исходы

| Проверка | Ожидаемое свидетельство |
|---|---|
| Одно новое фото | Одна локализация, vectors3 моделей,14 полных рейтингов, status/cleanup/read-back |
| Повтор/вторая вкладка/timeout ответа | Один ID и одно вычисление, восстановленная блокировка |
| Пересчёт |0 model/crop calls, новый ID/полный выбор, неизменные родитель и corpus digest |
| История/restart | Завершённое доступно; незавершённое INTERRUPTED; нет автоматического ML |
| Ошибка записи | COMPLETE из памяти и FAILED с предупреждением либо честный PARTIAL |
| Удаление | Другие варианты/общие файлы сохранены, pending cleanup повторяем,204 только после конца |
| Numerics | Те же frozen5 запросов/14 рейтингов/tie-break по baseline; не holdout и не SLA |

Фактические команды, данные и результаты записываются только после выполнения.


## Полученный test DB допуск

2026-10-21, SRC-104: владелец разрешил Docker и временный PostgreSQL.
Проверки выполняются с отдельным STAND_TEST_DATABASE_URL на loopback,
именем базы stand_test_* и STAND_ALLOW_DB_TESTS=1; credentials не печатать.
Для миграции и StandHistory подготовлены tests/test_stand_repository.py и
tests/test_stand_history_repository.py. Реальные schema/DDL проверки идут
только в одноразовом owned контейнере; никаких автоматических рабочих миграций.
Это разрешение не включает ML, корпус/replay или actual worker probes.


## Подтверждённый synthetic инкремент — 22октября

213 PASS,0 SKIP; включает16 тестов в отдельном PostgreSQL и чтение full/partial
результатов через HTTP. Temporary container/tmpfs/credential state удалены.
Новые model-free наборы: tests/test_stand_views.py, tests/test_stand_read_api.py,
tests/test_stand_calculation.py. Во время выполнения использовался отдельный
multipart parser из /tmp/stand-api-deps, shared .venv не менялась.
Результаты и незавершённые зависимости — в [отчёте](implementation-progress.md).
Это не команда запуска готового стенда: worker wiring и UI ещё отсутствуют.
Сохранение query artifacts реализовано в следующем инкременте ниже.


## Query artifacts: подтверждённое продолжение

231 PASS,0 SKIP, включая20 SQL-тестов. Новые наборы:
`tests/test_stand_query_artifacts.py`, `tests/test_stand_query_completion.py`;
SQL cases дополнены в `tests/test_stand_history_repository.py`.
Проверены PNG/geometry/vector roundtrip, profile/source mismatch, immutable retry,
rollback query+uses+units, общий original/crop и восстановление через HTTP.
Временный PostgreSQL и credentials удалены. Подробности и точка продолжения —
в [отчёте реализации](implementation-progress.md).


## Worker events: актуальное продолжение

254 PASS,0 SKIP, включая21 SQL-тест. Добавлены tests/test_stand_worker.py
(22 synthetic/fake cases) и SQL roundtrip стадии/ошибки. Worker entry point
соединён с calculator через injected callable; bridge проверяет события,
учитывает supervisor STOP/cleanup и передаёт результат в query pipeline.
Тестовая БД и credentials удалены. Независимый read-only review PASS0/0/0,
51 тест PASS. Native process driver и lifecycle/event pump ещё не реализованы;
это не инструкция запуска готового стенда. [Точка продолжения](implementation-progress.md).


## POSIX adapter/lifespan: разрешённый model-free этап

2026-10-22: «Разрешаю следующий этап» относится к представленному этапу
process adapter/event pump. Выполнены10 коротких process probes без SDK/фото;
конечные deadlines, приватные каталоги, known owner и teardown проверены.
Повторный запуск такого набора остаётся явным, без автоматического ML-продолжения:

```bash
STAND_ALLOW_PROCESS_TESTS=1 PYTHONPATH=src .venv/bin/python -m pytest tests/test_stand_jobs_process.py
```

Фактическое окружение проверки: Python из исходного checkout, multipart parser
из /tmp/stand-api-deps; shared .venv не менялась. Полный релевантный набор:
277 PASS,0 SKIP, включая21 SQL и10 process tests. Независимое повторное review
PASS0/0/0 после2 Major и1 Minor;59 связанных тестов PASS. Temporary PostgreSQL,
credentials и проверенные процессы очищены; leases освобождены.

FastAPI factory принимает optional worker_lifecycle. Driver/reader/pump уже
проверены; command factory, истинная RSS/MPS telemetry, child guardian и decoder
полного ML-result остаются обязательной явной сборкой. Нулевые RSS/MPS в probes
— synthetic sample, не измерение SDK. Реальные model pins/ceilings UNKNOWN;
stand/main не активирован. [Актуальный прогресс](implementation-progress.md).


## Model binding/recovery: актуальное продолжение

366 PASS,0 SKIP:232 stand +134 регрессии, включая23 SQL и13 коротких process probes.
Проверены pinned native factories с intercepted SDK, MPS publisher/observer/pulse,
bounded CalculationExchange, independent guardian, child→14 ratings→HTTP и
startup INTERRUPTED без повторного encoding. Реальных SDK/МPS measurements нет.
Независимое повторное review PASS0/0/0,75 связанных тестов. DB/tmpfs/credentials
удалены; shared .venv не менялась.

[Шаблон runtime-профиля](runtime-profile.template.json) не исполняемый:
модели/manifest SHAs и intrinsic limits взяты из текущего кода;6 execution pins,
RSS/MPS/deadline/grace, trusted roots/DB и localization runtime остаются UNKNOWN.
Ни один null не имеет default. Profile loader/main composition добавлены в следующем инкременте ниже.
Старый grant корпуса не разрешает запуск стенда. Следующие fake-проверки можно
выполнять в рамках сохранённого допуска; реальные ML-пробы требуют конкретного
проверенного execution package. [Подробности и точка продолжения](implementation-progress.md).


## Явная сборка режима stand — 22октября

Режим выбирается только через `MVP_MODE=stand`. Main передаёт управление
`stand_composition`; без четырёх переменных ниже сборка завершается
`STAND_NOT_READY`, до соединения с БД и запуска worker. Импорт ничего не запускает.

| Переменная | Содержимое |
|---|---|
| `MVP_STAND_PROFILE` | Абсолютный путь к частному JSON профиля |
| `MVP_STAND_PROFILE_SHA256` | SHA256 точных байтов этого файла |
| `MVP_STAND_AUTHORIZATION` | Абсолютный путь к отдельному утверждению владельца |
| `MVP_STAND_AUTHORIZATION_SHA256` | SHA256 точных байтов утверждения |

Это описание интерфейса, а не заполненная команда запуска: готового профиля
пока нет. Credentials задаются существующим способом Settings/database_url;
в профиль, control JSON, argv, Git и журнал они не записываются.

Профиль содержит `status=CONFIGURED`, три точных model pins, `device=mps`,
ExecutionPackage, восемь явных ceilings и bindings. Null/default не допускаются.
Для db_seconds нужен минимум1сек: это точность connect_timeout libpq.
Четыре абсолютных каталога model_root/shared_runtime_root/stand_artifact_root/
corpus_assets_root должны существовать, принадлежать текущему пользователю,
иметь права700 и не совпадать/не вкладываться друг в друга. Частные данные
хранятся вне Git. JSON refs читаются с правами600, ограничением64KiB,
NOFOLLOW/NONBLOCK, проверкой SHA и строгим JSON; FIFO и symlink отклоняются.

| Binding | Что закреплено |
|---|---|
| `corpus_manifest_ref` | path/sha256 индекса22 частей; дополнительно ledger_sha256 и version |
| `processing_snapshot_ref` | path/sha256 полного processing, включая внутренний catalog_profile, равный profile индекса |
| `localization_runtime_ref` | path/sha256 документа с manifest и files: те же роли/файлы, что в Candidate I bootstrap; значения files — абсолютные пути |
| `code_inventory_ref` | path/sha256 карты относительный Python-файл → SHA256; все .py в src/product_search, services/candidate_i, experiments/nail_localization и оба run_stand_*.py обязательны |
| `runtime_environment_ref` | path/sha256 Python/machine/packages/vcs/device/dtype/operator_fallback; точное совпадение с установленным окружением |
| `claims_ref` | path/sha256 объекта actions, включающего PHOTO_CHECK_INITIAL |
| `database_target_ref` | path/sha256 host=127.0.0.1, port, database, user, schema; без пароля |

Шесть execution pins: input_set_sha = SHA байтов corpus index;
semantic_profile_sha = SHA байтов processing JSON; code_sha = SHA канонического
JSON inventory; model_sha = SHA канонического JSON списка models;
runtime_sha/claims_sha = SHA байтов соответствующих refs. Канонизация:
UTF-8 `json.dumps(sort_keys=True,separators=(",",":"),allow_nan=False)`
с обычным ASCII escaping. SHA файла и SHA канонического JSON могут различаться.

Независимый grant содержит `status=APPROVED_BY_OWNER`,
`action=PHOTO_CHECK_INITIAL`, `profile_sha256` и конечный `expires_at`
(Unix seconds). Он не входит в профиль и проверяется заново при admission
и работе; исчезновение/изменение/истечение закрывает допуск. Ownership сохраняется
для остановки собственного процесса. Тестовые grants не разрешают реальную ML-пробу.

Preflight сверяет исходники, manifests моделей, конфигурацию/файлы локализации,
окружение и индекс каталога без десериализации весов. Lifespan получает mode lease,
проверяет DB/user и доступность колонок9 таблиц, переводит незавершённые записи в
INTERRUPTED, затем открывает admission. Эта SQL-проверка не подтверждает migration
revision/constraints: frozen migration должна быть применена отдельно по допуску.
Ни DDL, ни автоматического запуска ML на startup нет.

Worker получает private control ref с SHA, inherited mode lease и абсолютным
сроком. Guardian/heartbeat запускаются до тяжёлой проверки; parent передаёт
проверенное наблюдение. Локализация через тот же CandidateIBinding выполняется
внутри worker вместе с тремя моделями; их MPS-память учитывается одним наблюдением.
Device lease удерживается до выхода процесса. Внешний localization HTTP-сервис
для этой сборки не нужен. Публичный processing не раскрывает catalog_profile.

Проверено385 PASS,0 SKIP:251 stand +134 регрессионных,24 SQL и14 process probes.
Сквозной startup/recovery/idempotent retry проверен на временной БД без SDK/child;
проверка реальных model/environment manifests в этом тесте подменена. Другие
process/IPC пробы используют synthetic providers. Повторное независимое review
PASS0/0/0,31 PASS/1 DB skip; это пересекающийся набор. Реальные SDK/корпус/память
и заполненный runtime package не проверены. UI/history/recalc/delete остаются
в работе. [Текущий прогресс](implementation-progress.md).


## UI поиска: проверка без моделей

Режим stand раздаёт страницу `/` и3 локальных ресурса `/stand/app.js`, api.js,
styles.css. Browser обращается к тому же API; внешних CDN нет. Вход runtime
по-прежнему требует заполненного pinned профиля; нижеследующий fixture его не заменяет.

```bash
node --experimental-default-type=module --test tests/stand_ui_search.test.mjs
STAND_ALLOW_UI_FIXTURE=1 PYTHONPATH=/tmp/stand-api-deps:src:. /Users/v.pribylovskiy/Documents/ChatGPT/Ai/.venv/bin/python tests/helpers/run_stand_fixture.py
```

Fixture слушает только127.0.0.1:8767, использует память и временные synthetic PNG/
vectors, никогда SDK/корпус/БД. Для интеграции с Python tests нужен установленный
multipart parser; фактическая проверка использовала прежний /tmp/stand-api-deps.
Путь к сгенерированному PNG печатается только локально для picker. Ctrl+C штатно
завершает сервер и удаляет его temporary directory. Прототип отдельно можно
передать через STAND_UI_REFERENCE для fixture-only reference route; без этой
переменной route не нужен. STAND_UI_SEED=1 создаёт только synthetic проверку.
Тёмная тема проверяется только fixture route `/__fixture__/dark`; в production
этих routes и seed нет. Не использовать helper как настоящий стенд.

Проверено386 Python +20 Node =406 PASS,0 SKIP. Отдельно synthetic upload→14рейтингов
и браузер: file picker, processing/stage, rank18,2/4 списка, детали, Tab/Shift+Tab/
Escape, reload, light/dark. Повторное review PASS0/0/0. Офлайн wheel содержит
точные4UI-файла; пакеты в общей .venv не устанавливались. Временные БД и UI server
удалены/остановлены. Mac-визуальная проверка031 закрыта после дополнительной сверки busy/refresh/keyboard;
остальные UC и реальный ML-запуск ещё не закрыты.


## Проверенный UC-013,22октября

Выбор читается GET `/api/photo_check/{id}/mask-selection`, полный новый выбор
передаётся POST `/api/photo_check/{id}/recalculate` с Idempotency-Key.
База должна быть COMPLETED/OK, saved query/vectors и frozen processing доступны.
Отсутствующий candidate override означает все области; [] исключает фото.
Чужие ordinals и пустой query отклоняются. Смена display/overlay не вызывает POST.
Для потерянного ответа UI сохраняет прежние body/base/key и предлагает явный повтор.

В native profile нужна capability MASK_RECALCULATION; существующая проверка
PHOTO_CHECK_INITIAL и точного SHA grant остаётся. Этот раздел не заполняет
UNKNOWN pins/ceilings и не разрешает реальный ML/корпус. На synthetic/fake ports
выполнено432 PASS (405 Python +27 Node),26 SQL/14 process; подробности и граница
общего репозиторного прогона — в [прогрессе](implementation-progress.md).
На macOS Unix socket probes требуют короткий --basetemp; длинный путь pytest
может превысить AF_UNIX limit. Не менять код ради ограничения временного пути.


## Проверенная история UC-014,23октября

GET /api/photo_check?limit=20 возвращает группы. Для записей выбранной группы:
GET /api/photo_check?root_photo_check_id=...&limit=20. Next cursor передавать только
в том же режиме и для того же root; limit1..100. Страницы группы независимы от
списка групп. Удалённый root не мешает открыть оставшийся вариант.

Relevant tests:418 Python +38 Node PASS,0SKIP; команда и границы в
[прогрессе](implementation-progress.md). История не вызывает ranking/ML.
Synthetic browser fixture: STAND_ALLOW_UI_FIXTURE=1 STAND_UI_HISTORY_SEED=1,
PYTHONPATH должен включать src и корень проекта; tests/helpers/run_stand_fixture.py
служит только loopback8767 с временными данными. В этой проверке Multipart
загружен из локального uv cache; пакеты в общей .venv не устанавливались.
Runtime profile и corpus/ML допуск этот раздел не создаёт.


## Проверенное удаление UC-015,23октября

DELETE /api/photo_check/{id} удаляет одну проверку.204 без тела подтверждает
завершённую очистку;500 DELETE_FAILED требует повтора того же DELETE.409 BUSY
означает активное задание. GET404 не подтверждает очистку. После сбоя PENDING
план хранится в БД, повтор/startup recovery продолжает его; новые задания до
завершения очистки не принимаются. Варианты и нужные им файлы сохраняются.

Relevant479PASS/0SKIP (434Python +45Node),46SQL/14process по прежним разрешениям;
команда и ограничения — в [прогрессе](implementation-progress.md). Upgrade/downgrade,
key/check atomicity, concurrent same key и file/metadata failure windows пройдены;
строка050 закрыта. В браузерной fixture дополнительно STAND_UI_DELETE_SEED=1 и
STAND_UI_DELETE_FAIL_ONCE=1: только временные синтетические записи, первый сбой
преднамеренный, повтор явный. Эта fixture не заменяет SQL integration или real ML.


## Запуск и штатное завершение

Команда ниже предназначена для **уже подготовленного и отдельно допущенного**
контура, а не для текущего UNKNOWN-шаблона. Перед ней в частном environment
должны быть Settings БД/MVP_DATA_DIR и четыре MVP_STAND_* из раздела
[явной сборки](#явная-сборка-режима-stand--22октября). Пароли в аргументы не передавать.
Установка `.[dev]` включает jsonschema только для проверок; actual ML-runtime
подготавливается отдельно и не появляется от установки базового пакета.

```sh
MVP_MODE=stand MVP_HOST=127.0.0.1 MVP_PORT=8000 PYTHONPATH=src \
  .venv/bin/python -m product_search.main
```

После открытия http://127.0.0.1:8000/ сначала проверить /api/status: ready,
can_start и block_reason. /health проверяет БД и не заменяет готовность моделей.
Автоматической миграции или запуска проверки на startup нет. Не использовать
--reload или несколько server workers: разрешено одно приложение с mode lease.

Штатное завершение — Ctrl+C в терминале сервера. Lifespan закрывает admission,
останавливает только принадлежащий ему worker и освобождает lease после cleanup.
При UNCONFIRMED новый поиск запрещён; принудительно удалять чужие процессы,
lock-файлы или assets для снятия блокировки нельзя. Следующий startup сохраняет
завершённые проверки, помечает незавершённые INTERRUPTED и продолжает PENDING delete.

Выбор режима, отсутствие startup IO при импорте, lifecycle stop/cleanup и restart
проверены composition/lifecycle/process тестами без моделей. Реальная команда
выше ещё не исполнялась. [Недостающие входы052 и допуски](execution-readiness.md).


## Итоговая проверка контрактов23октября

490 relevant PASS/0SKIP (445Python +45Node),47SQL/14process включены. Новый
OpenAPI-набор требует dev dependency jsonschema; в этой проверке она установлена
только во временный каталог, shared .venv не менялась. Helper временной БД добавляет
этот каталог и локальный cache multipart к PYTHONPATH. Команда полного прогона —
в [прогрессе](implementation-progress.md), --basetemp=/private/tmp/stand-contract-final.
[Сопоставление48 критериев](acceptance-evidence.md) не заменяет реальное исполнение.


## Подготовленный профиль —23октября, ожидает допуска

Задача052 выполнена как подготовка: конкретный execution package, все bindings
и модельные pins собраны и статически проверены. Это не разрешение выполнить055
или056. Реальный запуск по-прежнему требует отдельного допуска владельца.

Частный файл `runtime-profile.proposed.json` содержит полный кандидат.
SHA256 точных байтов: `aabf27a11067b0d0c71323c19459e6aa4a665d6383ece13acbfb9b548037e6b7`.
Обычный `runtime-profile.json` остаётся TEMPLATE_NOT_RUNNABLE, environment
указывает на него. Файл authorization отсутствует. Кандидат без grant даёт
STAND_NOT_READY; приложение, worker и ML не запущены.

Состав кандидата: Python3.12.14,104 packages с точными версиями и двумя VCS
commits; MPS/float32 без operator fallback; прежние3 model pins. Контрольные
суммы всех файлов3 моделей и локализатора проверены потоково, без десериализации
тензоров. Новый localizer manifest связывает текущий код, полный inventory,
новый dependency lock, прежние параметры детектора/сегментатора и runtime limits.
Исторический отсутствующий тестовый драйвер не включён: он не входит в CODE_FILES
native bootstrap. Старые grants не использованы. Claims допускают только
PHOTO_CHECK_INITIAL и MASK_RECALCULATION; сами claims не дают право запуска.

Processing snapshot содержит decode/localization/crop profiles, модели,
SHA реализаций matching/formulas, правила tie-break и точный catalog_profile.
Оригиналы, маски и кропы перенесены в private assets root:6654 файла, около326.5MiB.
542 оригинала совпали с input SHA. Все копии повторно проверены SHA и имеют600,
каталог700; исходный корпус не изменён.6112 PNG дедуплицированы в frozen source;
6654 =542 оригинала+6112 PNG, области3082 остаются отдельными.

### Предложение лимитов для первого ограниченного прогона

Числа ниже взяты из прежнего bounded execution package как предложение.
Они не являются новым утверждённым бюджетом, измеренными пиками или SLA.
Для стенда max_admissions уменьшен до1 согласно его действующему контракту.
RSS и MPS — стоп-пороги наблюдений, не резервирование памяти; их нельзя
складывать как независимые объёмы в unified memory. Сохраняется остановка
при критическом pressure, превышении порогов или потере свежей telemetry.

| Параметр | Предложенное значение |
|---|---|
| Общий срок одного задания |1200с, включая cleanup |
| HTTP / БД |330с /5с |
| Graceful stop / ожидание kill |5с /5с |
| Резерв cleanup |30с |
| Возраст resource observation |Не более5с |
| RSS / MPS |6GiB /6GiB |
| Обмен / векторы |40MiB /1MiB |
| Исходное фото / decoded image |20MiB /2359296 pixels |
| Области / одновременные задания |10 /1 |

### Предлагаемый следующий допуск

1.055: model-free replay пяти прежних контрольных запросов по542 READY,
   все14 рейтингов, ordinal/tie/empty assignment и checksum. Это проверка
   совместимости с frozen baseline, не независимая оценка качества.
2.При успешном055 —056: один INITIAL на одном из этих пяти фото и один
   MASK_RECALCULATION по сохранённым векторам. Последовательно, с бюджетом
   таблицы и контролем RSS/MPS/deadline/cleanup, read-back и штатным stop.
   Загрузки весов из сети и изменения рабочего корпуса в объём не входят.
3.Разовый grant точного SHA кандидата, action PHOTO_CHECK_INITIAL, срок60минут
   после явного утверждения владельца. Затем057 — итоговое review и приёмка.

Разовый допуск получен по SRC-105; фактический результат описан ниже. Если профиль или код изменится,
SHA и допуск пересобираются; approval на прежние байты не переносится.


## Ограниченный прогон —23октября

Маршрут FULL: реальное исполнение ранее ограниченных055/056. План-контракт:
сверить exact SHA и inputs → выполнить model-free055 → при PASS один INITIAL
и один MASK_RECALCULATION → read-back/cleanup/revoke → независимое review.
Код расчёта, профиль, модели и рабочий корпус не изменять. Допуск владельца —
SRC-105, наблюдения —SRC-106. Пределы таблицы выше одобрены только для этого
разового прогона; глобальным SLA они не стали.

| Этап | Фактический результат |
|---|---|
|055 | PASS:5 запросов×14 полных рейтингов×542 кандидата =70 порядков/37940 строк; scores, порядок и назначения совпали точно;26.35с |
| Номера областей и границы | Исходные ordinals совпали; все отключённые кандидаты дают EXCLUDED/пустые pairs/нет ranking. Пустой вход assignment отклоняется. Это разные проверки |
| Источники | Historical input/code pins сохранены до/после; без ML/SQL, sockets запрещены в replay-процессе |
|056 | Первый INITIAL зарегистрирован, затем FAILED/WAITING/TECHNICAL_ERROR доML; MASK_RECALCULATION не запускался |
| Сохранение и очистка | После штатного server stop SQL read-back:FAILED/SAVED/cleanupCONFIRMED. Worker отсутствует, mode/device leases повторно захвачены, порт8001 закрыт, grant отозван |
| Ресурсы ML | Не измерены: resource observation не успела состояться. Bootstrap heartbeat сMPS0 не является измерением моделей |

Причина056 — обвязка проверки: macOS sandbox запрещает exec setuid `/bin/ps`
даже при allow-default. Наблюдатель получил STOP/PROCESS_TABLE/PermissionError.
Повторённая model-free диагностика воспроизвела этот отказ; точечное исключение
process-exec/no-sandbox только для системного `/bin/ps` дало observerOK.
У Python и его дочернего процесса внешние sockets по-прежнему EPERM;
разрешены только loopback приложения/БД. Исправленная политика не проверена ML.

В тестовом runner исправлены вызов candidate API без обязательной комбинации,
отзыв grant при любой ошибке setup/teardown, проверка mode/device lease,
ожидание cleanup после COMPLETED и присвоение PASS только после teardown.
Grant-тесты3 RED→GREEN, повторное review сняло2Major; последнийMinor раннего
PASS исправлен и самопроверен. Private runner следующей попытки помечен
NOT_EXECUTED и требует свежий owner approval с одной оставшейся попыткой;
старый approval помечен CONSUMED, оставшихся попыток0. Приватные изображения/отчёты ревьюеру не передавались.
Связанные ranking/observation unit-тесты19PASS; полный490 не повторялся.

055 закрыта, всего55/57 задач.056/057 остаются открытыми. Дополнительный INITIAL
не запускался: первый разовый пакет уже оставил failed record. Для повторения
нужен допуск ещё одной попытки того же фото и затем одного перерасчёта, с тем же
SHA/пределами. Profile SHA по-прежнему
`aabf27a11067b0d0c71323c19459e6aa4a665d6383ece13acbfb9b548037e6b7`. Active environment остаётся на
TEMPLATE_NOT_RUNNABLE. PostgreSQL и сохранённая неуспешная история сохранены.


## Повтор056 и исправление запуска worker —23октября

По SRC-107 выполнен один дополнительный INITIAL того же фото с прежним
профилем и лимитами. Результат FAILED доML: job6.53с, весь запуск10.34с.
HTTP read-back: FAILED/SAVED/cleanupCONFIRMED. Server остановлен штатно,
worker отсутствует, mode/device leases освобождены, grant отозван; попыток0.
MASK_RECALCULATION не запускался. Наблюдавшийся RSS298647552bytes/MPS0
относится к bootstrap и не измеряет потребление моделей.

Причина воспроизведена без ML: editable install уже добавляет src в sys.path,
а worker добавлял его повторно. Inventory получал105 записей вместо104 из-за
повторного product-search-mvp; строгая сверка закономерно отклоняла профиль.
В scripts/run_stand_worker.py добавление путей стало идемпотентным; порядок
src → корень сохранён. Проверка точного inventory не ослаблена.

Регрессия в tests/test_stand_minimal_runtime.py: RED→GREEN. Три unittest
в private Python PASS; связанные pytest55PASS/15SKIP, затем отдельно все14
process probes с явным opt-in PASS. Один SQL-тест не выполнялся; эти числа не
суммируются с прежним490. Ruff/check/format PASS. Независимое review:
0Critical/0Major/0Minor, reviewer отдельно подтвердил3unittest.

Старый профиль сохранён. Новый кандидат:
`runtime-profile.bootstrap-fix.proposed.json`, SHA-256
`dc4bd695d53e782471eb4131faef2dac9da7a4b91c5cfb63b7e10e8b9b92c510`.
В code inventory изменён только worker entry point (один из94 файлов).
Модели, семантика, runtime/claims и численные лимиты сохранены. Статические
bindings/SHA и создание lazy calculator проверены через настоящий worker entry
с -I: inventory104, src один раз, остановка перед LOCALIZATION; torch,
transformers и open_clip не импортированы. Это проверка сборки, не ML-прогон.
Диагностика и полные отчёты сохранены только в частном окружении.

055 остаётся PASS, закрыто55/57;056/057 открыты. Active environment остаётся
TEMPLATE_NOT_RUNNABLE, authorization.json отсутствует. Новый кандидат не
активирован, третьего INITIAL не было. Для следующего прогона предлагается
один INITIAL того же фото → при успехе один MASK_RECALCULATION, прежние лимиты
и grant60минут. Требуется утверждение нового SHA: по правилу quickstart
разрешение на прежние байты не переносится после изменения кода/профиля.


## Успешный цикл056 —23октября

Владелец разрешил точный новый SHA по SRC-109. План-контракт FULL: проверить
pins → один INITIAL → при успехе один MASK_RECALCULATION → HTTP/SQL read-back,
повторная проверка pins, stop/cleanup/revoke → независимое review. НаблюденияSRC-110.
Использован профиль SHA-256
`dc4bd695d53e782471eb4131faef2dac9da7a4b91c5cfb63b7e10e8b9b92c510`.

| Проверка | Фактический результат |
|---|---|
| INITIAL | COMPLETED/FINISHED/OK;25.037с по сохранённому duration_ms;542 кандидата,7 комбинаций×2 формулы, top-10 всех14 выдач |
| Перерасчёт | COMPLETED/FINISHED/OK;9.847с; один кандидат исключён,541 в каждой выдаче; стадия RANKING без LOCALIZATION/EMBEDDING |
| Связи | Исходный результат неизменен; общая QueryRepresentation; две записи одной группы истории |
| HTTP | Прочитаны исходное фото/маска/кроп, фото кандидата и14 выдач каждого результата |
| SQL после stop | Обе записи COMPLETED/OK/SAVED/cleanupCONFIRMED;7588 MATCH units и28 RANKING units суммарно |
| Наблюдавшаяся память INITIAL | RSS1233420288bytes (≈1.15GiB), MPS3886301184bytes (≈3.62GiB) |
| Наблюдавшаяся память перерасчёта | RSS484376576bytes (≈0.45GiB), MPS0 |
| Ограничения | Прежние1200с на job и RSS/MPS6GiB; срабатывание guards на превышении в этом прогоне не провоцировалось |
| Локальность | OS sandbox запрещает внешние sockets, включая дочерний Python; разрешены loopback8001/54331 и только системный /bin/ps для наблюдения; веса из сети не загружались |
| Завершение | Штатный stop server; owned workers отсутствуют; mode/device leases повторно захвачены;8001 закрыт; grant отозван; обе разовые попытки INITIAL/recalc исчерпаны |
| Неизменность | Post-run static inputs/localizer refs и все94 code pins совпали; модельные/semantic/runtime/claims bindings и лимиты сохранены |

Первый проверочный процесс этого пакета завершился ReadTimeout: у клиента
ошибочно был предел10с вместо разрешённых330с. При этом SQL подтвердил успешный
INITIAL. Продолжение использовало существующий результат, не отправляло POST
INITIAL и выполнило только оставшийся разрешённый перерасчёт; SHA, общий срок
разрешения и пределы job не менялись. После исправления timeout клиента полный
HTTP read-back прошёл. Первый отчёт FAILED сохранён, итоговый PASS не подменяет его.
Причина задержки конкретного HTTP-ответа отдельно не измерялась; код status и
завершения использует общий guard, но это не доказательство длительности lock.

При review выявлен Major: первичная подготовка runner не проверяла SHA старого
профиля и обоих inventories перед reuse055. Дополнительная read-only проверка
подтвердила old/new raw profile SHA, raw inventory refs, canonical code_sha,
единственную bootstrap-дельту и равенство остальных полей. Повторного replay/ML
для этой сверки не было. Повторное независимое read-only review: PASS,0Critical/0Major/0Minor.
Ревьюер проверил код обвязки, формулировки, синтаксис четырёх скриптов и
git diff --check; runtime/БД/private отчёты не запускал и не читал.
Фактические HTTP/SQL/process агрегаты проверил исполнитель.

056 закрыта:56/57 строк tasks.057 — итоговая приёмка — остаётся открытой.
Измерения относятся к одному фото и одному варианту, не являются SLA,
стресс-тестом, оценкой качества или проверкой всех48 Gherkin на реальных данных.
RSS/MPS — максимальные наблюдавшиеся samples, не гарантированные пиковые значения;
это unified memory, их нельзя складывать как независимые объёмы.
Active environment остаётся TEMPLATE_NOT_RUNNABLE. Постоянная активация,
новые ML-запуски, push/merge и публикация этим результатом не разрешаются.
Private отчёты сохранены в probe-056-bootstrap-fix и его continuation; в Git —
только приведённые агрегаты. Общая .venv, рабочий корпус и код расчёта не менялись.


## Пользовательская приёмка —24октября

FULL, допускSRC-111:60минут, одно фото и один перерасчёт, тот же SHA
`dc4bd695d53e782471eb4131faef2dac9da7a4b91c5cfb63b7e10e8b9b92c510`
и прежние пределы. План-контракт: проверить refs/source pins/БД → поднять
тот же сервер с временным grant → проверить GET readiness/страницу → открыть
интерфейс владельцу → по сроку остановить сервер и отозвать grant.
Автоматические POST фото/перерасчёта не отправляются. Один цикл выполняет
владелец через UI; число действий — согласованная граница сессии, отдельный
счётчик quota в код продукта не добавлен. Это не постоянная активация.
Launcher использует прежний OS sandbox и отдельный supervisor с deadline60минут;
settings/environment на диске остаются TEMPLATE_NOT_RUNNABLE. Состояние сессии
и логи приватны.057 остаётся открытой до обратной связи владельца.


Фактический запускSRC-112:READY; GET /api/status ready=true/can_start=true,
corpus.ready_count542; GET / возвращает200/text/html. Сессия до24.10.2026 10:35МСК,
адрес http://127.0.0.1:8001/. Автоматических отправок фото/перерасчёта0;
временный grant действует только для дочернего сервера. Состояние READY —
наблюдение при запуске, не гарантия, что сессия ещё активна при чтении документа.
После срока проверять частный state.json: server_stopped/grant_revoked/leases_free;
до наступления срока эти итоговые проверки не заявляются выполненными.

Read-only review launcher:0Critical/0Major/1Minor. Minor exit0 при FAILED
исправлен ненулевым exit; самопроверка синтаксиса и3grant cleanup unittest PASS.
Launcher не содержит POST/PUT/PATCH/DELETE. Ревьюер runtime/БД не запускал.
Код приложения и94pins не менялись.057 остаётся открытой.


Завершение сессии24октября подтверждено в10:40МСК по private state.json и
проверкам процессов/порта:STOPPED/SESSION_EXPIRED в10:35МСК; error_type отсутствует,
server_stopped=true, owned_workers_alive=[], leases_free=true, grant_revoked=true.
Supervisor и server отсутствуют,8001 недоступен, authorization.json отсутствует.
Штатное завершение по сроку, без forced kill. Приёмка владельцем этим не закрыта;
фактическое число ручных действий в этой диагностике не проверялось.


Повторная ручная сессия24октября, SRC-113/114: владелец ответил«да» на
ещё60минут с прежними лимитами. Launcher прежний; изменены только каталог
отчёта acceptance-20261024-2 и источник разрешения. SHA/лимиты/OSsandbox
сохранены, GET-only, автоматических отправок0;3grant unittest PASS.
Фактический старт READY/GETstatus200/ready=true/can_start=true/corpus542,
server/supervisor alive. Срок до11:42МСК24октября; после срока проверять private
state, не возобновлять по историческому READY. Одно фото и один перерасчёт
вручную; нового server quota не добавлено. Повторное read-only review дельты:
0Critical/0Major/0Minor; reviewer проверял только код, runtime проверил исполнитель.
Окончательная остановка новой сессии ещё не наступила и не заявляется PASS.
057 остаётся открытой; пользовательская приёмка ещё не подтверждена.
