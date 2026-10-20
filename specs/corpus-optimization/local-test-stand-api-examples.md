# Web API проверки фото: примеры

Статус: **DRAFT / предложение для обсуждения**, 2026-10-20.
Это примеры будущего контракта, не документация работающих endpoints и не
утверждённая OpenAPI-спецификация. Слаг `photo_check` выбран владельцем вместо
`experiments`; остальные имена полей и коды ниже предлагаются для обсуждения.

Основание: [требования стенда](local-test-stand-requirements.md), FR-090–FR-112,
и обсуждение API в чате. Дополнение2026-10-20 отражает согласованный в чате
сценарий выбора масок запроса и кандидатов **только внутри проверки**.
Имена полей и способ сохранения вариантов ниже остаются проектом API.
В DRAFT требований v0.3 расширение записано в FR-093/094, FR-100/101,
FR-106–FR-108 и FR-113–FR-117; данные и приёмка синхронизированы в ART-07/09.
Этот документ остаётся производным проектом API, не заменяет канонические
требования и не утверждает технический контракт или реализацию.

## Общие соглашения

- Базовый адрес в примерах: `http://127.0.0.1:8000` (порт условный).
- Все идентификаторы, строки, даты, оценки и длительности ниже вымышлены.
- JSON передаётся в UTF-8. Для изменяемых статусов, результатов и истории сервер
  возвращает `Cache-Control: no-store`.
- У GET и DELETE тело запроса отсутствует; `Content-Type` им не нужен.
- Фото передаётся multipart, не JSON и не base64. Браузер сам задаёт boundary.
- Строка Excel передаётся текстом: ошибочное значение не блокирует поиск.
- Идентификатор файла непрозрачный: клиент не передаёт абсолютные пути.
- Тест содержит исходное фото, настройки, статус и сохранённые результаты.
  История — список тех же тестов, отдельного ресурса history нет.
- Повторный GET никогда не запускает ML или пересчёт рейтинга.
- Endpoint пользовательской остановки не предусмотрен.
- Изменение выбора масок не меняет их контуры, кропы и векторы. Пересчёт
  использует сохранённые векторы и не запускает локализатор/кодировщики.
- Выбор масок кандидата действует только в новом варианте текущей проверки.
  Публикация исправлений корпуса для будущих поисков через API не предусмотрена.

Владелец согласовал расчёт всех семи комбинаций и обеих формул при первом
запуске — все14 рейтингов. Выбор одной/двух комбинаций относится только
к просмотру, переключение не запускает модели или ранжирование. Поведение
записано в DRAFT v0.3; подготовленный текст ещё ожидает утверждения.

Предлагаемые ключи комбинаций:

```text
openclip
dinov2
siglip2
openclip_dinov2
openclip_siglip2
dinov2_siglip2
openclip_dinov2_siglip2
```

Формулы:

| Ключ | Значение |
|---|---|
| `all_query_regions` | Сумма сходств назначенных пар / число областей запроса |
| `assigned_pairs` | Сумма сходств назначенных пар / число назначенных пар |

`score` — оценка сходства, не вероятность. Пустое назначение не должно давать
деление на ноль; точный численный контракт, включая tie-break, сохраняет replay.

## Список маршрутов

| Метод | Endpoint | Назначение |
|---|---|---|
| GET | `/api/status` | Готовность и активный тест |
| POST | `/api/photo_check` | Загрузка и запуск |
| GET | `/api/photo_check` | История |
| GET | `/api/photo_check/{id}` | Состояние и данные теста |
| GET | `/api/photo_check/{id}/results?combination=…` | Обе выдачи комбинации |
| GET | `/api/photo_check/{id}/candidates/{candidate_id}?combination=…` | Разбор кандидата |
| GET | `/api/photo_check/{id}/assets/{asset_id}` | Изображение, маска или кроп |
| GET | `/api/photo_check/{id}/mask-selection` | Выбор масок запроса и изменения для фото кандидатов |
| POST | `/api/photo_check/{id}/recalculate` | Сохранить выбор и создать вариант с пересчётом |
| DELETE | `/api/photo_check/{id}` | Удаление теста |
| GET | `/health` | Техническая проверка |

## 1. Готовность стенда

Запрос, без тела:

```http
GET /api/status HTTP/1.1
Host: 127.0.0.1:8000
Accept: application/json
```

Ответ при обработке теста:

```http
HTTP/1.1 200 OK
Content-Type: application/json
Cache-Control: no-store

{
  "ready": true,
  "can_start": false,
  "block_reason": "BUSY",
  "active_photo_check_id": "pc_demo_01",
  "ui_locked": true,
  "corpus": {"version": "corpus_demo_v1", "ready_count": 542},
  "models_ready": true,
  "cleanup_status": "NOT_STARTED"
}
```
`ready` означает готовность окружения, `can_start` — текущий допуск запуска.
При свободном стенде: `can_start: true`, `block_reason: null`,
`active_photo_check_id: null`, `ui_locked: false`, `cleanup_status: "NOT_REQUIRED"`.
После ошибки с неподтверждённой очисткой интерфейс просмотра разблокирован,
но `can_start: false`, `block_reason: "CLEANUP_UNCONFIRMED"`.

## 2. Загрузка и запуск

Запрос с контрольной строкой:

```http
POST /api/photo_check HTTP/1.1
Host: 127.0.0.1:8000
Accept: application/json
Content-Type: multipart/form-data; boundary=photo-check-boundary
Idempotency-Key: 510aec4f-6c17-4fc1-a760-02a154c2f20e

--photo-check-boundary
Content-Disposition: form-data; name="expected_source_row"

125
--photo-check-boundary
Content-Disposition: form-data; name="photo"; filename="nails.png"
Content-Type: image/png

[бинарное содержимое PNG]
--photo-check-boundary--
```

Без контрольного товара поле `expected_source_row` можно не передавать либо
передать пустым. Его значение не влияет на ранжирование. Например, `abc`
сохраняется как введённое значение и получает пояснение `INVALID`, а не отказ
в выполнении поиска. JPEG/PNG проверяется по содержимому, а не только заголовку.

Ответ после принятия:
```http
HTTP/1.1 202 Accepted
Content-Type: application/json
Cache-Control: no-store
Location: /api/photo_check/pc_demo_01

{
  "id": "pc_demo_01",
  "kind": "INITIAL",
  "parent_photo_check_id": null,
  "root_photo_check_id": "pc_demo_01",
  "state": "QUEUED",
  "stage": "WAITING",
  "created_at": "2026-10-20T12:00:00Z",
  "status_url": "/api/photo_check/pc_demo_01"
}
```
Предложение по идемпотентности загрузки: ключ обязателен для POST. Один ключ с теми же
байтами фото и тем же полем строки возвращает тот же ID (202, пока тест активен;
200, когда уже завершён). Тот же ключ с другим содержимым —409
`IDEMPOTENCY_CONFLICT`. Новый ключ при активном тесте —409 `BUSY`.
Удалённый тест нельзя незаметно запустить заново повтором старого ключа:
предлагается409 `PHOTO_CHECK_DELETED`; для намеренного повтора нужен новый ключ.
Хранение записей ключей и их очистку нужно определить в техническом плане.

## 3. История проверок

Запрос, без тела:
```http
GET /api/photo_check?limit=20 HTTP/1.1
Host: 127.0.0.1:8000
Accept: application/json
```
Ответ (в истории примера один тест):
```http
HTTP/1.1 200 OK
Content-Type: application/json
Cache-Control: no-store

{
  "items": [
    {
      "id": "pc_demo_01",
      "kind": "INITIAL",
      "parent_photo_check_id": null,
      "root_photo_check_id": "pc_demo_01",
      "created_at": "2026-10-20T12:00:00Z",
      "state": "COMPLETED",
      "outcome": "OK",
      "expected_source_row_input": "125",
      "duration_ms": 48200,
      "thumbnail_url": "/api/photo_check/pc_demo_01/assets/query_thumb"
    }
  ],
  "next_cursor": null
}
```
Предлагается порядок от новых к старым, при равном времени — стабильный порядок
по ID. Следующая страница: `?limit=20&cursor=<непрозрачный_курсор>`.
Предел `limit` уточняется в техническом плане. Для пустой истории `items: []`.
Владелец согласовал группировку исходной проверки и вариантов в интерфейсе.
Плоская страница выше иллюстрирует поля записей, а не окончательный контракт
группированной пагинации: при OpenAPI нужно определить выдачу групп и их
вариантов, включая группу с удалённой исходной записью. Связи root/parent
описаны в разделе11; из-за пагинации варианты не должны становиться недоступными.

## 4. Состояние и данные проверки

Запрос, без тела:
```http
GET /api/photo_check/pc_demo_01 HTTP/1.1
Host: 127.0.0.1:8000
Accept: application/json
```
Ответ во время обработки:
```http
HTTP/1.1 200 OK
Content-Type: application/json
Cache-Control: no-store

{
  "id": "pc_demo_01",
  "kind": "INITIAL",
  "parent_photo_check_id": null,
  "root_photo_check_id": "pc_demo_01",
  "state": "RUNNING",
  "stage": "EMBEDDING",
  "outcome": null,
  "current_model": "dinov2",
  "elapsed_ms": 18400,
  "cleanup_status": "NOT_STARTED",
  "history_status": "SAVED",
  "expected_source_row_input": "125",
  "corpus_version": "corpus_demo_v1",
  "available_combinations": [],
  "query": {
    "original_url": "/api/photo_check/pc_demo_01/assets/query_original",
    "regions": [
      {
        "ordinal": 1,
        "enabled": true,
        "mask_url": "/api/photo_check/pc_demo_01/assets/query_mask_1",
        "crop_url": "/api/photo_check/pc_demo_01/assets/query_crop_1"
      }
    ]
  },
  "error": null
}
```
В этом условном тесте одна область; в реальном ответе перечисляются все найденные
области. После локализации доступны их файлы. Если они ещё не получены,
`regions: []`; отсутствие данных не заменяется вымышленными областями.

Предлагаемые `state`: `QUEUED`, `RUNNING`, `COMPLETED`, `FAILED`, `INTERRUPTED`.
Стадии: `WAITING`, `LOCALIZATION`, `EMBEDDING`, `RANKING`, `SAVING`, `FINISHED`.
`outcome` отделяет `OK`, `NO_NAILS`, `REGION_COUNT_LIMIT`, `TIMEOUT`,
`RESOURCE_STOP`, `TECHNICAL_ERROR`, `RESTART_INTERRUPTED`.
Для `NO_NAILS` вычисление завершено, но успешных рейтингов нет.

В завершённом тесте этот же ответ содержит даты начала/завершения,
`duration_ms`, сохранённые настройки обработки и фактические версии моделей,
доступные комбинации и предупреждения сохранения. Точная структура версий
должна использовать существующий контракт идентичности моделей, а не
придуманные UI-названия. Численный процент прогресса не предлагается.

Опрос примерно раз в секунду — предложение для UI, не SLA. Отдельные
WebSocket/SSE endpoints в первой версии не нужны.

## 5. Две выдачи выбранной комбинации

Запрос, без тела:
```http
GET /api/photo_check/pc_demo_01/results?combination=openclip_dinov2 HTTP/1.1
Host: 127.0.0.1:8000
Accept: application/json
```
Ответ:
```http
HTTP/1.1 200 OK
Content-Type: application/json
Cache-Control: no-store

{
  "photo_check_id": "pc_demo_01",
  "combination": "openclip_dinov2",
  "corpus_version": "corpus_demo_v1",
  "candidate_count": 542,
  "ranking_status": "COMPLETE",
  "expected": {
    "input": "125",
    "source_row": 125,
    "status": "READY",
    "message": null
  },
  "rankings": [
    {
      "formula": "all_query_regions",
      "expected_rank": 18,
      "items": [
        {"rank": 1, "candidate_id": "c01", "source_row": 101, "score": 0.89, "photo_url": "/api/photo_check/pc_demo_01/assets/c01_thumb"},
        {"rank": 2, "candidate_id": "c02", "source_row": 102, "score": 0.88, "photo_url": "/api/photo_check/pc_demo_01/assets/c02_thumb"},
        {"rank": 3, "candidate_id": "c03", "source_row": 103, "score": 0.87, "photo_url": "/api/photo_check/pc_demo_01/assets/c03_thumb"},
        {"rank": 4, "candidate_id": "c04", "source_row": 104, "score": 0.86, "photo_url": "/api/photo_check/pc_demo_01/assets/c04_thumb"},
        {"rank": 5, "candidate_id": "c05", "source_row": 105, "score": 0.85, "photo_url": "/api/photo_check/pc_demo_01/assets/c05_thumb"},
        {"rank": 6, "candidate_id": "c06", "source_row": 106, "score": 0.84, "photo_url": "/api/photo_check/pc_demo_01/assets/c06_thumb"},
        {"rank": 7, "candidate_id": "c07", "source_row": 107, "score": 0.83, "photo_url": "/api/photo_check/pc_demo_01/assets/c07_thumb"},
        {"rank": 8, "candidate_id": "c08", "source_row": 108, "score": 0.82, "photo_url": "/api/photo_check/pc_demo_01/assets/c08_thumb"},
        {"rank": 9, "candidate_id": "c09", "source_row": 109, "score": 0.81, "photo_url": "/api/photo_check/pc_demo_01/assets/c09_thumb"},
        {"rank": 10, "candidate_id": "c10", "source_row": 110, "score": 0.80, "photo_url": "/api/photo_check/pc_demo_01/assets/c10_thumb"}
      ]
    },
    {
      "formula": "assigned_pairs",
      "expected_rank": 18,
      "items": [
        {"rank": 1, "candidate_id": "c01", "source_row": 101, "score": 0.89, "photo_url": "/api/photo_check/pc_demo_01/assets/c01_thumb"},
        {"rank": 2, "candidate_id": "c02", "source_row": 102, "score": 0.88, "photo_url": "/api/photo_check/pc_demo_01/assets/c02_thumb"},
        {"rank": 3, "candidate_id": "c03", "source_row": 103, "score": 0.87, "photo_url": "/api/photo_check/pc_demo_01/assets/c03_thumb"},
        {"rank": 4, "candidate_id": "c04", "source_row": 104, "score": 0.86, "photo_url": "/api/photo_check/pc_demo_01/assets/c04_thumb"},
        {"rank": 5, "candidate_id": "c05", "source_row": 105, "score": 0.85, "photo_url": "/api/photo_check/pc_demo_01/assets/c05_thumb"},
        {"rank": 6, "candidate_id": "c06", "source_row": 106, "score": 0.84, "photo_url": "/api/photo_check/pc_demo_01/assets/c06_thumb"},
        {"rank": 7, "candidate_id": "c07", "source_row": 107, "score": 0.83, "photo_url": "/api/photo_check/pc_demo_01/assets/c07_thumb"},
        {"rank": 8, "candidate_id": "c08", "source_row": 108, "score": 0.82, "photo_url": "/api/photo_check/pc_demo_01/assets/c08_thumb"},
        {"rank": 9, "candidate_id": "c09", "source_row": 109, "score": 0.81, "photo_url": "/api/photo_check/pc_demo_01/assets/c09_thumb"},
        {"rank": 10, "candidate_id": "c10", "source_row": 110, "score": 0.80, "photo_url": "/api/photo_check/pc_demo_01/assets/c10_thumb"}
      ]
    }
  ]
}
```
В примере одна область запроса и по одной назначенной паре, поэтому формулы
совпадают. В реальных тестах с неназначенными областями рейтинги могут отличаться.
Позиция18 берётся из полного сохранённого рейтинга, не из массива top-10.
Полный рейтинг хранится на сервере; выдача всех542 элементов UI не требуется.

Для второй комбинации UI вызывает тот же endpoint с другим `combination`.
Смена параметра выбирает сохранённые данные, не запускает модели.
Пока расчёт не завершён:409 `RESULT_NOT_READY`; если исход без рейтингов,
например NO_NAILS:409 `RESULT_UNAVAILABLE`, с исходом в деталях ошибки.

Варианты блока expected:

| Условие | `status` | `source_row` | `expected_rank` в каждой выдаче |
|---|---|---|---|
| Поле отсутствует/пустое | `NOT_PROVIDED` | null | null; UI скрывает блок позиции |
| Неверный формат | `INVALID` | null | null |
| Строка неизвестна | `UNKNOWN` | введённый номер | null |
| Фото отложено | `DEFERRED` | введённый номер | null |
| Исход локализатора NO_NAILS | `NO_NAILS` | введённый номер | null |
| Фото READY | `READY` | введённый номер | целая позиция в фактическом рейтинге |
| Товар исключён выбором масок в варианте | `EXCLUDED_FROM_CHECK` | введённый номер | null |

Для случаев без позиции `message` объясняет причину. Обе выдачи top-10 сохраняются.

## 6. Разбор кандидата

Запрос, без тела:

```http
GET /api/photo_check/pc_demo_01/candidates/c01?combination=openclip_dinov2 HTTP/1.1
Host: 127.0.0.1:8000
Accept: application/json
```

Ответ:

```http
HTTP/1.1 200 OK
Content-Type: application/json
Cache-Control: no-store

{
  "photo_check_id": "pc_demo_01",
  "candidate_id": "c01",
  "source_row": 101,
  "catalog_photo_id": "catalog_photo_demo_01",
  "match_status": "MATCHED",
  "combination": "openclip_dinov2",
  "original_url": "/api/photo_check/pc_demo_01/assets/c01_original",
  "regions": [
    {
      "ordinal": 1,
      "enabled": true,
      "mask_url": "/api/photo_check/pc_demo_01/assets/c01_mask_1",
      "crop_url": "/api/photo_check/pc_demo_01/assets/c01_crop_1"
    }
  ],
  "pairs": [
    {
      "query_region": 1,
      "candidate_region": 1,
      "similarity": 0.89,
      "per_model_similarity": {"openclip": 0.90, "dinov2": 0.88}
    }
  ],
  "excluded_query_regions": [],
  "excluded_candidate_regions": [],
  "unmatched_query_regions": [],
  "unmatched_candidate_regions": [],
  "scores": {"all_query_regions": 0.89, "assigned_pairs": 0.89}
}
```

Области запроса и их файлы доступны в GET теста. Нумерация в обоих ответах
одинакова. Назначение общее для двух формул, поэтому `formula` в запросе не нужен.
Сведения о конкретной фотографии каталога сохраняются, чтобы при разборе
не подменить её другим фото товара. Чтение разбора не пересчитывает назначение.

## 7. Получение изображения

Запрос, без тела:

```http
GET /api/photo_check/pc_demo_01/assets/query_mask_1 HTTP/1.1
Host: 127.0.0.1:8000
Accept: image/png
```

Ответ:

```http
HTTP/1.1 200 OK
Content-Type: image/png
Content-Disposition: inline; filename="query_mask_1.png"
Cache-Control: no-store
X-Content-Type-Options: nosniff

[бинарное содержимое PNG]
```

Фактический MIME соответствует файлу: оригинал может быть JPEG.
Маска — бинарное изображение области; наложение и номер рисует интерфейс.
Доступ разрешён только к файлам, связанным с указанным тестом, включая ссылки
на использованные неизменные изображения корпуса. Передача `../../...`
или пути с диска не поддерживается. Неизвестный или чужой asset —404.

## 8. Удаление проверки

Запрос, без тела:

```http
DELETE /api/photo_check/pc_demo_01 HTTP/1.1
Host: 127.0.0.1:8000
Accept: application/json
```

Ответ после подтверждённого удаления:

```http
HTTP/1.1 204 No Content
Cache-Control: no-store
```

Тела и `Content-Type` у204 нет. Удаляются запись теста и принадлежащие ему
файлы, но не файлы корпуса. Повторный DELETE уже отсутствующего теста также204;
GET после удаления —404. Если в стенде выполняется тест, изменение истории
отклоняется409 `BUSY`. При сбое удаления ответ500 `DELETE_FAILED`; успех
не сообщается, повтор должен безопасно довести очистку до конца.
Удаление исходной проверки не удаляет её варианты каскадно: каждый вариант
имеет собственную запись и сохраняет необходимые ему общие файлы до своего
удаления. Внутренний способ владения общими файлами определяется техническим
планом; клиент не должен копировать файлы или управлять ссылками на них.

## 9. Техническая проверка

Запрос, без тела:

```http
GET /health HTTP/1.1
Host: 127.0.0.1:8000
Accept: application/json
```

Ответ соответствует существующему успешному ответу health:

```http
HTTP/1.1 200 OK
Content-Type: application/json

{"status": "ok", "database": "ok"}
```

При недоступной БД —503. Текущий код health использует FastAPI `detail`;
единый формат ошибок ниже предлагается для нового API. Формат существующего
health не меняется этим документом. Health не доказывает готовность моделей
или корпуса; для этого предназначен `/api/status`.

## 10. Получение выбора масок

Кнопка **«Изменить маски»** сопровождается подписью
**«Можно выбрать маски, влияющие на поиск»**. После нажатия интерфейс показывает
чекбоксы под кропами. Отмеченная область участвует в ранжировании; выключенная
остаётся доступна для просмотра и повторного включения. Простое скрытие
наложения масок на фото не меняет эти чекбоксы и не влияет на поиск.

Для запроса и кандидата используется один снимок выбора, принадлежащий проверке.
В следующих примерах отдельный условный исходный тест `pc_masks_01` содержит
семь областей запроса; это не однорегионный пример `pc_demo_01` выше.

Запрос, без тела:

```http
GET /api/photo_check/pc_masks_01/mask-selection HTTP/1.1
Host: 127.0.0.1:8000
Accept: application/json
```

Ответ до первого изменения:

```http
HTTP/1.1 200 OK
Content-Type: application/json
Cache-Control: no-store

{
  "photo_check_id": "pc_masks_01",
  "scope": "PHOTO_CHECK_ONLY",
  "corpus_version": "corpus_demo_v1",
  "query": {
    "available_region_ordinals": [1, 2, 3, 4, 5, 6, 7],
    "enabled_region_ordinals": [1, 2, 3, 4, 5, 6, 7]
  },
  "candidate_overrides": []
}
```

`candidate_overrides` — только фото кандидатов, для которых выбран не исходный
набор областей. У остальных включены все исходные области закреплённого корпуса.
Список доступных областей и кропы конкретного кандидата возвращает существующий
endpoint разбора кандидата. Выбор хранится по `catalog_photo_id` и номеру области
в зафиксированном представлении, а не по позиции top-10 или строке Excel.
Одинаковые номера у разных фотографий — разные области.

После пересчёта GET нового варианта, например
`/api/photo_check/pc_masks_02/mask-selection`, возвращает сохранённый полный выбор:

```http
HTTP/1.1 200 OK
Content-Type: application/json
Cache-Control: no-store

{
  "photo_check_id": "pc_masks_02",
  "scope": "PHOTO_CHECK_ONLY",
  "corpus_version": "corpus_demo_v1",
  "query": {
    "available_region_ordinals": [1, 2, 3, 4, 5, 6, 7],
    "enabled_region_ordinals": [1, 2, 3, 4, 5]
  },
  "candidate_overrides": [
    {
      "catalog_photo_id": "catalog_masks_01",
      "enabled_region_ordinals": [1, 3, 4]
    }
  ]
}
```

При повторном открытии UI восстанавливает чекбоксы из этого ответа.
В GET данных запроса и разбора кандидата каждая область дополнительно получает
булево поле `enabled`; выключенные области из этих ответов не удаляются.
Номера областей сохраняются и не перенумеровываются. Пары и оценки относятся
только к включённым областям. В разборе отдельно возвращаются
`excluded_query_regions` и `excluded_candidate_regions`: выключенная область
не должна выглядеть как участвовавшая, но не получившая пару.
Кандидат с override остаётся доступен по ID для просмотра и повторного включения,
даже если после пересчёта он выпал из top-10 или был исключён целиком.
Для целиком исключённого кандидата разбор содержит `match_status: "EXCLUDED"`,
все исходные области с `enabled: false`, пустой `pairs` и null для обоих scores.
Это чтение исходных областей, а не попытка ранжировать пустое фото.

## 11. Сохранение выбора и пересчёт

Кнопка **«Сохранить и пересчитать»** отправляет одну команду. Отдельный PATCH
для предварительного сохранения чекбоксов не нужен: до отправки изменения
хранятся в форме; закрытие окна без сохранения их отменяет.

Запрос отключает области6/7 у запроса и область2 у одного фото кандидата:

```http
POST /api/photo_check/pc_masks_01/recalculate HTTP/1.1
Host: 127.0.0.1:8000
Accept: application/json
Content-Type: application/json
Idempotency-Key: b4cbb2c3-8f63-4bd2-9a7c-31f7dfd85621

{
  "query": {
    "enabled_region_ordinals": [1, 2, 3, 4, 5]
  },
  "candidate_overrides": [
    {
      "catalog_photo_id": "catalog_masks_01",
      "enabled_region_ordinals": [1, 3, 4]
    }
  ]
}
```

Тело — **полный новый выбор**, не список переключений и не частичный patch.
Оба верхнеуровневых поля обязательны. UI берёт текущий выбор через GET,
меняет нужные массивы и отправляет целиком, сохраняя остальные overrides.
Отсутствие фото в `candidate_overrides` означает все исходные области этого
фото, а не наследование прежнего override. Таким образом, для возврата исходных
масок кандидата его override убирают. Для запроса передают все исходные номера.
Выбор применяется сразу ко всем рассчитываемым комбинациям и обеим формулам,
а не только к комбинации, открытой в окне кандидата.

До202 сервер сохраняет запись нового варианта с полным выбором и фиксированными
ссылками на исходные данные. При отказе сохранения пересчёт не запускается,
сервер возвращает ошибку хранения, а исходная проверка не меняется.

Ответ после сохранения выбора и принятия пересчёта:

```http
HTTP/1.1 202 Accepted
Content-Type: application/json
Cache-Control: no-store
Location: /api/photo_check/pc_masks_02

{
  "id": "pc_masks_02",
  "parent_photo_check_id": "pc_masks_01",
  "root_photo_check_id": "pc_masks_01",
  "kind": "MASK_RECALCULATION",
  "state": "QUEUED",
  "stage": "WAITING",
  "created_at": "2026-10-20T12:10:00Z",
  "status_url": "/api/photo_check/pc_masks_02"
}
```

Предлагается сохранять пересчёт как новую связанную проверку: исходные выбор
и рейтинги не перезаписываются. Новый вариант фиксирует тот же исходный снимок
фото/масок/векторов, корпус, версии моделей, алгоритмы и контрольную строку.
Следующий пересчёт можно создать от этого варианта; `parent_photo_check_id`
указывает непосредственного предшественника, `root_photo_check_id` — исходную
проверку. Версия выбора однозначно определяется ID нового варианта, отдельный
изменяемый счётчик версии масок через API не требуется.

В ответах создания, GET теста и списка истории добавляются `kind`,
`parent_photo_check_id` и `root_photo_check_id`. Для исходного теста:
`kind: "INITIAL"`, `parent_photo_check_id: null`, корневой ID равен его ID.
Примеры исходной проверки выше дополнены этими полями. Вариант появляется
в общей истории отдельной связанной записью.

### Поведение после нажатия

1. UI блокирует повторное нажатие на время отправки. После202 закрывает окно,
   показывает лоадер и блокирует всё приложение. Если сервер отклонил запрос,
   окно остаётся открытым с выбранными чекбоксами и пояснением; пересчёта нет.
2. `/api/status` сообщает ID **нового** активного варианта. После refresh UI
   восстанавливает его блокировку и опрос. Отдельная очередь параллельных
   пересчётов не создаётся; действует общее ограничение одного задания.
3. Сервер исключает выключенные векторы, пересчитывает назначение пар,
   scores, полные рейтинги и контрольные позиции по обеим формулам. Для
   `all_query_regions` знаменатель — число **включённых** областей запроса;
   для `assigned_pairs` — число назначенных пар после нового назначения.
4. Используются только сохранённые векторы. Стадии нового варианта:
   `WAITING → RANKING → SAVING → FINISHED`; локализация и EMBEDDING пропускаются.
   Пересчитываются все14 рейтингов: семь комбинаций и две формулы.
5. После завершения UI получает результаты через существующий endpoint,
   например `/api/photo_check/pc_masks_02/results?combination=siglip2`.
   Все ответы результатов/разбора и ссылки файлов относятся к новому ID.
   Смешивать исходные назначения с новым выбором запрещено.
6. При сбое нового расчёта исходный тест остаётся доступен. Вариант сохраняется
   с его исходом и доступными данными; старые рейтинги не выдаются за новые.
   История и ресурсы обрабатываются по общим правилам стенда.

`duration_ms` и `elapsed_ms` относятся к конкретному варианту: время считается
с принятия его запроса сервером, включая ожидание, вычисления и сохранение.
Время исходной ML-обработки к длительности пересчёта не прибавляется.

### Проверки входа и повторы

- Исходный тест должен быть завершён с `outcome: "OK"`, его исходные маски и
  векторы всех доступных комбинаций должны быть сохранены и проверены.
  Включение ранее выключенной области не требует ML, поскольку её вектор
  не удаляется при выключении.
- У запроса должна остаться хотя бы одна область. Номера — уникальные целые
  числа из исходных областей; неизвестные номера и дубликаты отклоняются.
  Повторяющиеся `catalog_photo_id` в overrides также отклоняются.
- У кандидата допустим пустой список: это исключает конкретное фото из
  данного варианта. Если у товара нет других допустимых фото, товар не участвует
  в рейтинге. Пригодность определяется по сохранённой структуре каталога.
- Если исключён ожидаемый товар и нет другого допустимого фото, `expected.status`
  равен `EXCLUDED_FROM_CHECK`, `expected_rank: null`, а `message` объясняет
  ручное исключение. Это не UNKNOWN, DEFERRED или NO_NAILS корпуса.
  `candidate_count` отражает фактический набор после исключений.
- При менее10 допустимых кандидатов выдаются все оставшиеся с явным
  `ranking_status: "INSUFFICIENT_CANDIDATES"`; при нуле — пустые выдачи с этим же
  статусом. Они не объявляются полным top-10. В обычном случае
  `ranking_status: "COMPLETE"`. Этот признак добавляется в ответ results.
- Все фото overrides должны принадлежать закреплённому READY-корпусу проверки;
  выбор с другого корпуса или неизвестное фото не принимается.
- Отсутствующие/несовместимые векторы или исходные артефакты дают409
  `RECALCULATION_INPUTS_UNAVAILABLE`: скрытого нового ML-прогона нет.
- При активном задании —409 `BUSY`; при неподтверждённой очистке —409
  `CLEANUP_UNCONFIRMED`. Повтор с тем же ключом идемпотентности сначала ищет
  ранее принятый вариант и возвращает его, не создавая дубликат.
- Для нового POST правила идемпотентности такие же, как при загрузке; сравнивается
  базовый ID и нормализованный полный выбор, порядок элементов не меняет смысл.
  Ключ нельзя переиспользовать для другой команды или другого базового теста.
- При неопределённом исходе отправки (например, сетевой timeout) UI не считает
  сохранение отменённым: проверяет `/api/status` и повторяет ту же команду
  с тем же ключом. Кнопка повторного запуска с новым ключом не используется
  для выяснения исхода предыдущего запроса.

Пример отказа при отключении всех областей запроса:

```http
HTTP/1.1 422 Unprocessable Entity
Content-Type: application/json
Cache-Control: no-store

{
  "error": {
    "code": "EMPTY_QUERY_SELECTION",
    "message": "Оставьте хотя бы одну маску запроса для поиска.",
    "details": {"field": "query.enabled_region_ordinals"}
  }
}
```

Применение выбора к будущим поискам по корпусу, постоянная публикация изменений,
рисование новых масок и редактирование контуров в это дополнение не входят.

## Общие ошибки нового API

Пример отказа в запуске параллельного теста:

```http
HTTP/1.1 409 Conflict
Content-Type: application/json
Cache-Control: no-store

{
  "error": {
    "code": "BUSY",
    "message": "Уже выполняется проверка фото.",
    "details": {"active_photo_check_id": "pc_demo_01"}
  }
}
```

| HTTP | Пример кода | Когда |
|---|---|---|
| 400 | `INVALID_MULTIPART` | Некорректная структура загрузки |
| 404 | `NOT_FOUND` | Нет теста, кандидата или разрешённого файла |
| 409 | `BUSY` | Другой тест активен; изменение истории временно запрещено |
| 409 | `RESULT_NOT_READY` / `RESULT_UNAVAILABLE` | Рейтинг ещё не готов или не получен из-за конечного исхода |
| 409 | `CLEANUP_UNCONFIRMED` | Новый запуск запрещён до подтверждения освобождения ресурсов |
| 409 | `IDEMPOTENCY_CONFLICT` / `PHOTO_CHECK_DELETED` | Конфликт повтора POST |
| 409 | `SOURCE_CHECK_NOT_READY` | Базовая проверка не завершена успешно |
| 409 | `RECALCULATION_INPUTS_UNAVAILABLE` | Нельзя пересчитать без отсутствующих или несовместимых сохранённых данных |
| 413 | `PHOTO_TOO_LARGE` | Размер самого файла превышает2097х1520 байт |
| 415 | `UNSUPPORTED_PHOTO_FORMAT` | Фактический формат не JPEG/PNG |
| 422 | `INVALID_PHOTO` | Файл повреждён или нарушены ограничения декодирования |
| 422 | `INVALID_REQUEST` | Нет фото, неверная комбинация или параметры пагинации |
| 422 | `EMPTY_QUERY_SELECTION` / `INVALID_MASK_SELECTION` | Все маски запроса выключены, неизвестные области/фото, дубликаты или неверная структура выбора |
| 500 | `INTERNAL_ERROR` / `STORAGE_ERROR` / `DELETE_FAILED` | Непредвиденная ошибка, сбой хранения или удаления |
| 503 | `STAND_NOT_READY` | Не готовы корпус, модельное окружение или хранилище |

Лимит файла проверяется отдельно от размера multipart с его служебными полями.
Ошибочное значение `expected_source_row` не является422 и не отменяет поиск.
Если ошибка возникла после202, GET теста возвращает200 с `state`, `outcome`
и `error` внутри записи: HTTP-чтение успешно, сама обработка — нет.
Например, `outcome: "RESOURCE_STOP"`, `error.code: "MEMORY_PRESSURE"`.
При сбое записи истории `history_status: "FAILED"`; сервер не объявляет её
сохранённой. Пока процесс жив, статус должен оставаться доступен, но доступность
такого несохранённого теста после перезапуска не обещается.

## Что остаётся согласовать

1. Окончательную схему версий/настроек, ошибок и жизненного цикла теста.
2. Сроки хранения ключей идемпотентности и технический способ сохранения/удаления
   общих данных вариантов без изменения согласованного поведения.
3. Конкретные лимиты декодирования, deadlines и группированную пагинацию истории.
4. Точные API-схемы разделов10–11 и OpenAPI; пользовательский сценарий и его
   каноническая трассировка уже записаны в DRAFT требований v0.3.

Далее из согласованного проекта можно подготовить OpenAPI и тесты контрактов.
Модели, БД и Web этим документом не запускались и не изменялись.
