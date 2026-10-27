# API и интеграции

## Границы интерфейсов

| Интерфейс | Назначение | Протокол |
|---|---|---|
| Стенд | Проверки фото, выдачи, варианты и история | Локальный HTTP/JSON; загрузка multipart |
| Подготовка каталога | Запуск, продолжение, ручные повторы, статус | CLI → supervisor через частный Unix socket |
| Candidate I | Локализация областей | Loopback HTTP; PNG multipart и JSON metadata |
| Импорт | Чтение подготовленного исходного набора | XLSX и фотографии; live Google Sheets API не подтверждён |

## HTTP стенда

Машинный контракт: [openapi.json](openapi.json), 11 операций.
`{id}` ниже — ID проверки. Полные DTO, обязательность и enum заданы схемой.
Копия взята без изменения из реализации `ef81ebc`; адреса и данные примеров ниже
синтетические. Они не запускают операции.

| Метод и путь | Назначение | Основной ответ |
|---|---|---|
| `GET /api/status` | Готовность и возможность старта | `200 Status`; неготовность также отражается в полях |
| `POST /api/photo_check` | Принять фото | `202 Accepted`; повтор завершённой команды `200` |
| `GET /api/photo_check` | Страница групп или записей группы | `200 GroupPage / GroupEntriesPage` |
| `GET /api/photo_check/{id}` | Состояние проверки | `200 Check`, в том числе для ошибки задания |
| `GET /api/photo_check/{id}/results` | Две выдачи комбинации | `200 Results`; недоступность `409` |
| `GET /api/photo_check/{id}/candidates/{candidate_id}` | Области, пары и оценки кандидата | `200 Candidate` |
| `GET /api/photo_check/{id}/assets/{asset_id}` | Связанное изображение | `200` и фактический MIME; чужой asset `404` |
| `GET /api/photo_check/{id}/mask-selection` | Текущий выбор областей | `200 MaskSelection` |
| `POST /api/photo_check/{id}/recalculate` | Создать вариант | `202 Accepted`; повтор завершённой команды `200` |
| `DELETE /api/photo_check/{id}` | Удалить одну проверку | `204` после подтверждённой очистки |
| `GET /health` | Проверить базовую работоспособность | `200 / 503`; не readiness моделей |

### Параметры

`POST /api/photo_check` принимает обязательный заголовок `Idempotency-Key`, файл
`photo` и необязательное текстовое поле `expected_source_row`. Фото — JPEG/PNG,
до 20 MiB и 2 359 296 пикселей. Контрольная строка используется для позиции ожидаемого
товара; ошибка или отсутствие контроля не означает отсутствие кандидатов.

`GET /api/photo_check` использует `limit` (по умолчанию 20, от 1 до 100), `cursor`
и необязательный `root_photo_check_id`. Cursor связан с режимом страницы.
Выдачи и карточка кандидата принимают `combination`; допустимы одиночные модели,
их пары и `openclip_dinov2_siglip2`.

### Принятая команда

Пример `202` для первичной проверки. Заголовок `Location` указывает адрес состояния.

```json
{
  "id": "demo-check-1",
  "kind": "INITIAL",
  "parent_photo_check_id": null,
  "root_photo_check_id": "demo-check-1",
  "state": "QUEUED",
  "stage": "WAITING",
  "created_at": "2026-10-27T09:00:00Z",
  "status_url": "/api/photo_check/demo-check-1"
}
```

Тело `POST /api/photo_check/demo-check-1/recalculate` с новым `Idempotency-Key`:

```json
{
  "query": {"enabled_region_ordinals": [1, 2]},
  "candidate_overrides": []
}
```

Это полный выбор, не patch. Пустой `candidate_overrides` сохраняет стандартный
выбор областей кандидатов. Номера запроса должны существовать в исходной проверке.
Пересчёт использует прежние корпус и профиль, создаёт новый ID, не вызывает модели.

### Повторы, состояния и ошибки

Сначала выполняется поиск команды по ключу, затем проверка занятости. Тот же
ключ и содержимое возвращают прежний ID. Иное содержимое даёт
`409 IDEMPOTENCY_CONFLICT`; ключ удалённой проверки — `409 PHOTO_CHECK_DELETED`.
Ключ не является разрешением автоматически повторять ML после ошибки.

| HTTP | Примеры кодов | Что означает |
|---|---|---|
| `400` | `INVALID_MULTIPART` | Некорректная форма |
| `413 / 415 / 422` | `PHOTO_TOO_LARGE`, `UNSUPPORTED_PHOTO_FORMAT`, `INVALID_PHOTO` | Невалидный вход |
| `422` | `EMPTY_QUERY_SELECTION`, `INVALID_MASK_SELECTION` | Невалидный выбор областей |
| `409` | `BUSY`, `CLEANUP_UNCONFIRMED` | Запуск сейчас запрещён |
| `409` | `RESULT_NOT_READY`, `RESULT_UNAVAILABLE` | Результат ещё не готов или недоступен |
| `404` | `NOT_FOUND` | Запись или связанный ресурс отсутствует |
| `500 / 503` | `STORAGE_ERROR`, `DELETE_FAILED`, `STAND_NOT_READY` | Ошибка хранения/очистки или неготовность |

Новый API использует форму:

```json
{"error":{"code":"BUSY","message":"Другая проверка ещё выполняется.","details":{}}}
```

`/health` сохраняет отдельный формат `detail` для ошибки. Изменяемые данные
отдаются с `Cache-Control: no-store`. Изображения выдаются по asset ID с фактическим
MIME и `nosniff`. Векторы и внутренние пути через image endpoint не выдаются.

## CLI подготовки каталога

| Команда | Обязательные аргументы по контракту |
|---|---|
| `start` | `--execution-package`, `--inventory` |
| `resume` | `--execution-package`, `--run` |
| `retry-photo` | `--execution-package`, `--revision`, `--photo`, `--expected-version` |
| `retry-publication` | `--execution-package`, `--revision` |
| `status` | `--run` |

Пакеты и исходные пути частные; готовые команды запуска здесь не приводятся.
Exit code `0` означает выполненную команду, а не отсутствие ошибок каждого фото.
Код `6` обозначает неизвестный результат commit до сверки подтверждения.
Автоматический retry и обход допуска отсутствуют.

## Внутренняя локализация

Candidate I принимает PNG в multipart и metadata JSON; возвращает маски в JSON
как Base64 PNG. Ошибка transport или timeout не равна `NO_NAILS`. Адаптер
не повторяет POST автоматически. Полный контракт и операции:
[Candidate I HTTP](../architecture/candidate-i-http-contract.md),
[OpenAPI](../architecture/candidate-i-http.openapi.json).

Источники: [HTTP стенда](../../specs/002-local-test-stand/contracts/http.md),
[CLI](../../specs/001-corpus-replenishment/contracts/cli.md), [версии](sources.md).
