# Пополнение всеми оставшимися доступными фото

2026-10-20. STANDARD. **STOPPED / EVIDENCE_RECOVERED**.
Владелец поручил добавить все оставшиеся доступные фото и сохранять сведения
о недобавленных для будущей обработки после улучшения локализации.
Это конечное пополнение оценочного набора, без смены моделей/формул,
повторного запуска старых ошибок и рабочей активации.

## Зафиксированный состав

- В исходном снимке674 записи. Из них100 уже имеют исходы:
  83 ready,16 REGION_COUNT_LIMIT и1 NO_NAILS.
- Осталось574 новых доступных фото; файлы/SHA/форматы/допуски проверены,
  отсутствующих/невалидных0. Исходные связи товара/фото/Excel сохранены.
- У574 записей567 различных SHA: одинаковые байты разных исходных записей
  не превращены в одну identity. Совпадений с байтами прежних100 нет.
- В старой сотне один SHA оценочного представления отличается от SHA
  родительского снимка. Расхождение записано приватно; старые результаты
  не переписаны и не переобрабатываются. Новые574 совпадают с ранее
  подготовленным inventory674 по исходным identity/SHA.

## Конечное исполнение

23 группы до25 фото,115 START-партий по1–5. Каждая группа использует
собственную временную БД и сохраняет накопительные экспорты отдельно:
это удерживает прежний лимит40MiB reader без увеличения caps.
Максимум2756 admissions; каждая партия ограничена1200с, RSS/MPS ceilings
прежние, encoder RSS5GiB. Последовательные стадии локализатора и трёх encoders,
float32/MPS без fallback. Суммарный верхний deadline138690с включает резервы
cleanup групп; это предел, не прогноз длительности. Одновременно одна группа.

Для старого каталога и результатов сохранены SHA. Между партиями проверяются
векторы/checkpoints/члены предыдущего префикса; между группами — завершение
и cleanup. Ошибка/RESOURCE_STOP/неверифицированный export останавливают всю
дальнейшую серию. Автоматических retries и продолжения после STOP нет.

## Недобавленные и частично обработанные

Для каждой записи сохраняются исходные товар/фото/строка Excel, путь/SHA,
результат и причина, ссылки на экспорт и доступные checkpoints.

- REGION_COUNT_LIMIT: durable deferred receipt, исключение из ready и продолжение.
- NO_NAILS: отдельный терминальный исход, сохранён для будущего анализа.
- Другой ERROR: сохранение частичного export/диагностики и остановка серии.
- Прерванные PENDING отделены от NOT_ATTEMPTED; отсутствие обработки
  не выдаётся за ошибку локализации и не теряет исходную запись.

Private evidence: `artifacts/corpus-replenishment/expand-all-preparation-20261020/`.
`prepared-summary.json` указывает временный root; frozen inventory/контракты,
`source-progress.json`, `not-added-photos.json`, `catalog-index.json`, архивы
каждой группы и итог серии сохраняются локально. Новый индекс описывает
проверенные экспорты с crosswalk к исходным identity; старый83 остаётся отдельно.
Потребление нескольких shards рабочим поиском не объявляется реализованным.

## Проверки до запуска

Реальный source inventory и готовые manifests проверены без SDK/БД/grants.
Отдельно проверены все3 encoder snapshots и metadata-only readiness локализатора.
Версии зависимостей совпали с прежним runtime; SDK не импортировались.
Локальные pressure и наличие PostgreSQL-образа проверены read-only.
Live preflight повторяется штатным runner перед каждой собственной БД.

Факт выполнения и ready-итоги фиксируются после запуска; подготовка и
MODEL_FREE_PASS сами по себе не означают добавленные фото.

## Запуск и первая подтверждённая партия

Серия запущена по прямому поручению владельца обработать все оставшиеся
доступные фото. Первая партия5 завершена и проверена:4 ready,1 deferred
REGION_COUNT_LIMIT,0 NO_NAILS. Это промежуточный результат, не итог574;
ready старого83 и новых партий не объявлены активированным рабочим каталогом.
Следующие партии выполняются тем же конечным runner, без повышения caps.
Актуальные итоги смотреть в campaign-progress/result и source-progress
приватного checkpoint; при STOP последующие группы не стартуют.

Сохранены постоянные frozen-копии574 новых исходников с проверенным SHA
и source-archive-index. Прежние17 недобавленных записаны отдельно;
retry-catalog связывает прежний и новый списки. Экспорты/checkpoints завершённой
группы архивируются до удаления её БД. Raw runtime paths в прогрессе
сопоставляются с постоянным runtime-results/<group> по group/phase;
исходники дополнительно доступны через source-archive-index.

После расширения нельзя переносить отрицательные labels пилота83 на новый
набор без сверки membership: среди добавляемых могут быть прежние negative
товары. Нового поиска/оценки качества эта серия не запускает.

## Фактическая остановка и восстановление evidence

G01/N05 вернул STOPPED/WAIT_TIMEOUT. Последние guard-наблюдения WARNING,
pressure2: ожидание нормальных ресурсов закончилось тайм-аутом. G01 завершилась
за1242,463с, native own-DB cleanup подтверждён. Остальные22 группы не запускались.

Итог574:17 ready,1 REGION_COUNT_LIMIT,2 NO_NAILS,5 interrupted,549 not attempted.
Первые4 партии проверены, данные пятой сохранены как partial, не ready.
Префикс содержит84 области/252 vectors, относящиеся к17 готовым фото.

Итоговый private collector не поддерживал RUNNING из частичного экспорта;
отдельно archive.mkdir без parents привёл к отсутствию постоянного архива.
Это дефекты подготовленного исполнителем orchestration, а не новые ошибки
локализатора. Оригинальные runner/manifest/error evidence сохранены.
Offline recovery отдельно проверил классификацию RUNNING→INTERRUPTED,
создал постоянный архив, восстановил source-progress/not-added/campaign-result
и заменил временные ссылки на durable paths.977 старых pins не изменились.
Модели/БД/retries при восстановлении не запускались.

Автоматического продолжения нет. Перед новым конечным пакетом нужно учесть
терминальный итог этой серии, исправить оба orchestration-дефекта и проверить
ресурсный preflight;17 готовых фото не запускать повторно автоматически.

## Явно разрешённое продолжение554

2026-10-20, STANDARD. После пояснения, что старый пакет consumed, владелец
поручил «Ок, запусти сам». Создан отдельный finite package на549 NOT_ATTEMPTED
и5 INTERRUPTED.17 готовых,1 REGION_COUNT_LIMIT и2 NO_NAILS предыдущего574
в него не входят; старые83 и17 прежних недобавленных также не запускаются.
Частичные checkpoints не переиспользуются:5 прерванных фото проходят новый
START в новой собственной БД с сохранением исходной identity/SHA/строки Excel.

23 группы до25,111 партий до5,2660 admissions, deadline133890с — верхняя
граница, не ETA. Прежние1200с/партия/RSS/MPS/40MiB reader caps сохранены.
Новый frozen code включает монитор серии. Два дефекта orchestration исправлены
только в новом пакете: RUNNING→INTERRUPTED и создание parent архива.
Model-free regression сначала воспроизвёл оба дефекта, после исправления PASS.
Проверены554 source-linked frozen input, исключение17 ready/3 терминальных,
3934 pins прежних файлов;76 выбранных тестов монитора/runtime binding PASS.
Metadata-only preflight локализатора/3 моделей PASS; live preflight pressure1,
нет прежних ML-процессов/собственных probe-контейнеров; grants до запуска
не создавались. Новый controller и read-only campaign viewer запущены;
уведомления macOS включены, видимость баннера зависит от настроек ОС.

Private checkpoint: `artifacts/corpus-replenishment/continue-554-20261020/`:
prepared-summary/preparation-verification, launch.json, controller-output.log,
campaign-monitor.log, source-progress/not-added/catalog-index и runtime-results.
Все554 frozen input имеют постоянную копию и source-archive-index.
STOP/error прекращает последующие партии без автоматического retry;
неполучившиеся записи сохраняются для будущего улучшения локализации.
Начало запуска не подтверждает готовность всего пакета; финальные counts,
архив и cleanup проверяются по campaign-result. Поиск/оценка/активация не входят.

## Итог продолжения554: остановка проверки диагностики

2026-10-20. STOP на G09/N04, reason `RuntimeError:SAM_DIAGNOSTICS`.
Восемь групп завершены полностью, в девятой три партии прошли проверки.
N04 вычислила все5 фото с native OK/COMPLETED, но checks_passed не выставлен.

Итоговый source ledger:189 native-ready,16 deferred,15 NO_NAILS,0 ERROR,
0 INTERRUPTED,334 NOT_ATTEMPTED. Из189 native-ready184 прошли полный пакет
проверок, ещё5 имеют сохранённые результаты с непрошедшей проверкой диагностики.
Монитор показывает215 verified;220 processed не означает220 verified.

Read-only replay показал точный assert: verify_diagnostics.py line13 требует
measurement_ok=True для каждой строки. Последняя из108 строк локализатора —
resources.sample с measurement_ok=False, через0,298с после окончания пятого фото.
У остальных107 строк измерения валидны, этапных error нет; все5 вызовов SAM,
pre-SAM и post-photo cleanups присутствуют. Контроллер подтверждает ожидаемый
SIGTERM локализатора, ready PID совпадает. Отсутствие footer было предусмотрено
контрактом и само по себе не стало причиной. Точная ошибка OS sampling не
записана: нельзя установить конкретную команду или доказать гонку завершения.

Отдельный resource guard:208 OK,0 WARNING/STOP. Это не зарегистрированная
остановка из-за давления памяти. Offline структурная проверка без единственной
невалидной хвостовой sample-строки проходит; это диагностический контрпример,
не изменение исходного статуса или утверждённого verifier.

Архив перед cleanup подтверждён, экспорт N04 равен архивной копии. Собственные
controller/viewer завершены, probe-контейнеров0. Перезапуск/ML/БД при разборе
не выполнялись. Private evidence: continue-554-20261020/stop-diagnosis/diagnosis.json
и replay.py. Для продолжения требуется устранить причину диагностического
STOP, решить судьбу5 результатов и подготовить конечный пакет на оставшиеся
334 фото; повторять готовые автоматически не следует.

Причина UNKNOWN в viewer — дополнительный дефект представления: строка
RuntimeError:SAM_DIAGNOSTICS не нормализуется в известную причину. В этом
разборе код обработки/монитора и исходные consumed contracts не менялись.

## Продолжение334 с исправленным sampler

2026-10-20. По прямому поручению владельца «Ок запусти механизм пополнения
корпуса с остановленного места» подготовлен отдельный finite package на334
NOT_ATTEMPTED предыдущего554.189 native-ready,16 deferred и15 NO_NAILS
не переобрабатываются. Старые consumed manifests/grants не переиспользуются.

До запуска выполнена отдельная проверка сохранённых пяти фото N04:
20 checkpoints,20 областей/60 нормированных векторов трёх моделей, source
mapping и сохранность предыдущего prefix PASS. Неудачный sample и исходный
отказ SAM_DIAGNOSTICS не удалялись; статус отдельного отчёта —
SAVED_OUTPUTS_VERIFIED_WITH_TELEMETRY_GAP, а не переписанный checks_passed.
Native result, которого не было в архиве failed-phase, скопирован с проверкой
SHA в новый постоянный checkpoint. Повторного ML для этих пяти фото нет.

Новый пакет:14 групп/67 партий до5 фото,1604 admissions, deadline80820с —
верхний предел, не ETA. Прежние1200с/партия, RSS/MPS caps,40MiB reader,
отдельные временные БД и STOP на unexpected error сохранены. Frozen code
включает исправление sampler и canonical monitor. Проверены334 постоянные
frozen inputs, исходные связи/пакеты и12920 pins старых результатов;
metadata/localizer/encoder preflight PASS, live pressure1.

Controller и универсальный viewer запущены отдельно в фоне. OS notifications:
давление с300с cooldown и однократное прерывание; heartbeat/completion остаются
в терминале. Универсальная команда при новом вызове выбирает этот334 пакет.
Новое ML исполнение начато, готовность всего пакета не заявлена; итог смотреть
в campaign-result и source-progress. Поиск и working activation не выполнялись.

Private checkpoint: `artifacts/corpus-replenishment/continue-334-20261020/`:
previous-five-verification/native-result, preparation-verification, launch.json,
controller-output.log, campaign-monitor.log, prepared/frozen-source,
source-archive-index/source-progress/not-added/catalog-index и runtime-results.

## Итог продолжения334: DB_READINESS_FAILED на подготовке G02

2026-10-20. G01 полностью проверена:25 исходов,20 ready/3 deferred/2 NO_NAILS;
все5 партий имеют checks_passed и sam_diagnostics PASS. G02 прошла metadata/live
preflight с pressure1, создала собственный контейнер, но штатная попытка
подключения PostgreSQL не прошла за15с и завершилась DB_READINESS_FAILED.
ML G02 не запускалась: native answer отсутствует во всех её партиях.
Итог334:20 READY/3 DEFERRED/2 NO_NAILS/309 NOT_ATTEMPTED, ERROR/INTERRUPTED0.

Причина PostgreSQL глубже connection-readiness UNKNOWN: цикл перехватывает
psycopg.OperationalError, но не записывает последнюю ошибку. Логи/inspect БД
перед cleanup не архивируются, Docker events в проверенном окне не вернули
событий. По имеющемуся evidence нельзя различить медленную инициализацию,
сбой контейнера и ошибку подключения; увеличение ожидания не доказано решением.

Cleanup G02 и архив подтверждены, собственных probe-контейнеров0. Само
исправление sampler прошло на G01; повтор SAM_DIAGNOSTICS не наблюдался.
Monitor показывает UNKNOWN, так как DB_READINESS_FAILED ещё нет в справочнике
причин; runner сохраняет RuntimeError:DB_READINESS_FAILED в campaign-result.
Для следующего решения нужно сохранять безопасную причину подключения и
ограниченные PostgreSQL/inspect health logs до удаления собственного контейнера,
затем проверять readiness policy. В этом разборе новые БД/ML/retries не запускались.
Private safe event evidence: continue-334-20261020/stop-diagnosis/docker-events-safe.json.
