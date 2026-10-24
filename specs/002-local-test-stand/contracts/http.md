# HTTP: правила поверх OpenAPI

2026-10-21. DRAFT. Машинная схема — [openapi.json](openapi.json),11 операций.
[Исходные примеры API](../../corpus-optimization/local-test-stand-api-examples.md)
и их 48 Gherkin-сценариев сохраняют смысл. OpenAPI уточняет обязательность,
полные response DTO и default/max limit20/100; это решения на утверждение,
не заявление о наличии работающих endpoints. Старые примеры могут быть сокращены.

| Операция | Результат | Особые условия |
|---|---|---|
| GET /api/status |200 Status | can_start отдельно от ready; active ID и block_reason nullable |
| POST /api/photo_check |202 Accepted, повтор завершённого 200 | Multipart photo JPEG/PNG20MiB; expected_source_row текст/отсутствует; key обязателен |
| GET /api/photo_check |200 GroupPage или GroupEntriesPage | root_photo_check_id выбирает режим, cursor привязан к нему; limit1..100, default20 |
| GET /api/photo_check/{id} |200 Check | Незавершённое/ошибочное задание — тоже 200, ошибка внутри; отсутствие/удаление 404 |
| GET …/results |200 Results или 409 | Активное:RESULT_NOT_READY. Конечное без частей:RESULT_UNAVAILABLE |
| GET …/candidates/{candidate_id} |200 Candidate | Только то же фото/комбинация/проверка, включая исключённое фото для включения |
| GET …/assets/{asset_id} |200 фактические bytes | Только связанный image asset;404 чужому/неизвестному. Никаких абсолютных путей или чтения secrets |
| GET …/mask-selection |200 MaskSelection | Если выбор ещё не материализован —409 RESULT_NOT_READY; неизвестная проверка 404 |
| POST …/recalculate |202 Accepted, повтор завершённого 200 | Полный выбор, не patch. Прежние snapshots/контроль, >=1 query region |
| DELETE …/{id} |204 без тела | BUSY409, незавершённый cleanup500 DELETE_FAILED, повтор доводит до подтверждения |
| GET /health |200 Health или 503 detail | Существующий формат health сохраняется, не readiness моделей/каталога |

## Ограничения, проверяемые приложением

OpenAPI задаёт форму, core дополнительно проверяет:

- Один key глобален на экземпляр; fingerprint включает kind/base/нормализованное
  содержимое. Порядок элементов наборов выбора не влияет на digest. Дубликаты
  ordinal/photo ID отклоняются, не молча удаляются при нормализации.
- Повтор lookup до BUSY. Тот же key/content возвращает прежний ID; другой
  payload/kind/base —409 IDEMPOTENCY_CONFLICT; удалённый ID —409 PHOTO_CHECK_DELETED.
- Control status не влияет на candidates/scores. INVALID/UNKNOWN/DEFERRED/NO_NAILS
  получают null rank и объяснение; NOT_PROVIDED скрывает блок позиции.
- В COMPLETE ровно две разные formula с целыми рейтингами. candidate_count —
  число допустимых товаров, не число уже обработанных. items — первые min(10,count).
- INSUFFICIENT_CANDIDATES допустим только при полном наборе 0–9; PARTIAL не означает
  малую выдачу. В PARTIAL available_matches и missing_parts обязательны;
  присутствующий рейтинг уже целый, неполный порядок не выдаётся как ранги.
- COMPLETE из памяти + history_status FAILED допустим: показать предупреждение,
  не обещать восстановление после restart. JSON не содержит NaN/Infinity.
- EXCLUDED: все области кандидата доступны с enabled false, pairs пуст,
  scores обеих формул null. Никаких вымышленных нулевых совпадений.
- Материалы закреплённого корпуса не изменяются и не удаляются через историю.
- Неполное представление до/после ошибки возвращает null для реально
  недоступных URL и не подменяет отсутствие пустым «успешным» результатом.

## Ошибки

Новый API: {error:{code,message,details}}, details — объект, может быть пустым.
400 INVALID_MULTIPART;413 PHOTO_TOO_LARGE;415 UNSUPPORTED_PHOTO_FORMAT;
422 INVALID_PHOTO/INVALID_REQUEST/EMPTY_QUERY_SELECTION/INVALID_MASK_SELECTION;
404 NOT_FOUND;503 STAND_NOT_READY.409 дополнительно BUSY/CLEANUP_UNCONFIRMED/
SOURCE_CHECK_NOT_READY/RECALCULATION_INPUTS_UNAVAILABLE/RESULT_NOT_READY/
RESULT_UNAVAILABLE.500 INTERNAL_ERROR/STORAGE_ERROR/DELETE_FAILED.
HTTP-чтение состояния 200 не означает успех задания. Health503 использует detail.

JSON UTF-8, no-store для изменяемых данных/статусов/истории. Assets: MIME фактический,
inline, nosniff. POST202 содержит Location/status_url. Ошибки не раскрывают
DSN, environment, внутренние пути или частные исходники.
