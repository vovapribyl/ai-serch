[API: навигация](../api.md) · [Операции](operations.md) · [Модели](schemas.md) · [Ошибки](errors.md)

# Операции

Порядок карточки одинаков для всех методов. Ответы взяты из OpenAPI: это заявленный
контракт, а не утверждение о свежем runtime-прогоне каждого статуса.

| Метод | operationId | Теги схемы |
|---|---|---|
| `GET /api/status` | [getStandStatus](#getStandStatus) | status |
| `POST /api/photo_check` | [createPhotoCheck](#createPhotoCheck) | UC-012 |
| `GET /api/photo_check` | [listPhotoChecks](#listPhotoChecks) | UC-014 |
| `GET /api/photo_check/{id}` | [getPhotoCheck](#getPhotoCheck) | UC-014 |
| `DELETE /api/photo_check/{id}` | [deletePhotoCheck](#deletePhotoCheck) | UC-015 |
| `GET /api/photo_check/{id}/results` | [getResults](#getResults) | UC-012 |
| `GET /api/photo_check/{id}/candidates/{candidate_id}` | [getCandidate](#getCandidate) | UC-012 |
| `GET /api/photo_check/{id}/assets/{asset_id}` | [getAsset](#getAsset) | UC-014 |
| `GET /api/photo_check/{id}/mask-selection` | [getMaskSelection](#getMaskSelection) | UC-013 |
| `POST /api/photo_check/{id}/recalculate` | [recalculatePhotoCheck](#recalculatePhotoCheck) | UC-013 |
| `GET /health` | [health](#health) | health |

<a id="getStandStatus"></a>

## GET /api/status

| Свойство | Значение |
|---|---|
| operationId | `getStandStatus` |
| Клиент | `api.status() → refresh()` |
| Назначение и условия | Читать can_start, active_photo_check_id и ui_locked; health не заменяет эту операцию. |

### Вход

Параметров нет.

### Ответы

| HTTP | Тело / MIME | Заголовки в схеме |
|---|---|---|
| 200 | [Status](schemas.md#Status) (`application/json`) | `Cache-Control` |
| 503 | [Error](schemas.md#Error) (`application/json`) | `Cache-Control` |

[Ошибки](errors.md) · [Примеры](examples.md) · [К списку](#операции).

<a id="createPhotoCheck"></a>

## POST /api/photo_check

| Свойство | Значение |
|---|---|
| operationId | `createPhotoCheck` |
| Клиент | `api.post() → submit()` |
| Назначение и условия | Принять JPEG/PNG. Контрольная строка не меняет выдачу. Повтор проверяется до BUSY. |

### Вход

| Параметр | Где | Тип | Обязателен | Ограничения |
|---|---|---|---|---|
| `Idempotency-Key` | header | string | Да | `minLength=1` |

Тело `multipart/form-data`: object; обязательно.

| Поле | Тип | Обязательно |
|---|---|---|
| `photo` | string | Да |
| `expected_source_row` | string | Нет |

### Ответы

| HTTP | Тело / MIME | Заголовки в схеме |
|---|---|---|
| 202 | [Accepted](schemas.md#Accepted) (`application/json`) | `Cache-Control`, `Location` |
| 200 | [Accepted](schemas.md#Accepted) (`application/json`) | `Cache-Control` |
| 400 | [Error](schemas.md#Error) (`application/json`) | `Cache-Control` |
| 409 | [Error](schemas.md#Error) (`application/json`) | `Cache-Control` |
| 413 | [Error](schemas.md#Error) (`application/json`) | `Cache-Control` |
| 415 | [Error](schemas.md#Error) (`application/json`) | `Cache-Control` |
| 422 | [Error](schemas.md#Error) (`application/json`) | `Cache-Control` |
| 500 | [Error](schemas.md#Error) (`application/json`) | `Cache-Control` |
| 503 | [Error](schemas.md#Error) (`application/json`) | `Cache-Control` |

[Ошибки](errors.md) · [Примеры](examples.md) · [К списку](#операции).

<a id="listPhotoChecks"></a>

## GET /api/photo_check

| Свойство | Значение |
|---|---|
| operationId | `listPhotoChecks` |
| Клиент | `api.history()` |
| Назначение и условия | Без root_photo_check_id — группы, с ним — записи группы. Cursor привязан к режиму. |

### Вход

| Параметр | Где | Тип | Обязателен | Ограничения |
|---|---|---|---|---|
| `limit` | query | integer | Нет | `minimum=1`; `maximum=100`; `default=20` |
| `cursor` | query | string | Нет | — |
| `root_photo_check_id` | query | string | Нет | `minLength=1` |

### Ответы

| HTTP | Тело / MIME | Заголовки в схеме |
|---|---|---|
| 200 | object (`application/json`) | `Cache-Control` |
| 404 | [Error](schemas.md#Error) (`application/json`) | `Cache-Control` |
| 422 | [Error](schemas.md#Error) (`application/json`) | `Cache-Control` |
| 500 | [Error](schemas.md#Error) (`application/json`) | `Cache-Control` |

[Ошибки](errors.md) · [Примеры](examples.md) · [К списку](#операции).

<a id="getPhotoCheck"></a>

## GET /api/photo_check/{id}

| Свойство | Значение |
|---|---|
| operationId | `getPhotoCheck` |
| Клиент | `api.check() → openCheck()` |
| Назначение и условия | HTTP200 может содержать FAILED или INTERRUPTED. Читать state/outcome и доступные части. |

### Вход

| Параметр | Где | Тип | Обязателен | Ограничения |
|---|---|---|---|---|
| `id` | path | string | Да | `minLength=1` |

### Ответы

| HTTP | Тело / MIME | Заголовки в схеме |
|---|---|---|
| 200 | [Check](schemas.md#Check) (`application/json`) | `Cache-Control` |
| 404 | [Error](schemas.md#Error) (`application/json`) | `Cache-Control` |
| 500 | [Error](schemas.md#Error) (`application/json`) | `Cache-Control` |

[Ошибки](errors.md) · [Примеры](examples.md) · [К списку](#операции).

<a id="deletePhotoCheck"></a>

## DELETE /api/photo_check/{id}

| Свойство | Значение |
|---|---|
| operationId | `deletePhotoCheck` |
| Клиент | `api.remove()` |
| Назначение и условия | Удаляется только выбранная проверка. 204 — после очистки; чужие варианты и CORPUS остаются. |

### Вход

| Параметр | Где | Тип | Обязателен | Ограничения |
|---|---|---|---|---|
| `id` | path | string | Да | `minLength=1` |

### Ответы

| HTTP | Тело / MIME | Заголовки в схеме |
|---|---|---|
| 204 | Без тела | `Cache-Control` |
| 409 | [Error](schemas.md#Error) (`application/json`) | `Cache-Control` |
| 500 | [Error](schemas.md#Error) (`application/json`) | `Cache-Control` |

[Ошибки](errors.md) · [Примеры](examples.md) · [К списку](#операции).

<a id="getResults"></a>

## GET /api/photo_check/{id}/results

| Свойство | Значение |
|---|---|
| operationId | `getResults` |
| Клиент | `api.results() → loadResults()` |
| Назначение и условия | Две формулы выбранной комбинации. До10 товаров на список; полный порядок сохранён отдельно. |

### Вход

| Параметр | Где | Тип | Обязателен | Ограничения |
|---|---|---|---|---|
| `id` | path | string | Да | `minLength=1` |
| `combination` | query | [Combination](schemas.md#Combination) | Да | — |

### Ответы

| HTTP | Тело / MIME | Заголовки в схеме |
|---|---|---|
| 200 | [Results](schemas.md#Results) (`application/json`) | `Cache-Control` |
| 404 | [Error](schemas.md#Error) (`application/json`) | `Cache-Control` |
| 409 | [Error](schemas.md#Error) (`application/json`) | `Cache-Control` |
| 422 | [Error](schemas.md#Error) (`application/json`) | `Cache-Control` |
| 500 | [Error](schemas.md#Error) (`application/json`) | `Cache-Control` |

[Ошибки](errors.md) · [Примеры](examples.md) · [К списку](#операции).

<a id="getCandidate"></a>

## GET /api/photo_check/{id}/candidates/{candidate_id}

| Свойство | Значение |
|---|---|
| operationId | `getCandidate` |
| Клиент | `api.candidate()` |
| Назначение и условия | Пары, области и оценки в границах этой проверки и комбинации; не автоматическое SAME_PRODUCT. |

### Вход

| Параметр | Где | Тип | Обязателен | Ограничения |
|---|---|---|---|---|
| `id` | path | string | Да | `minLength=1` |
| `candidate_id` | path | string | Да | `minLength=1` |
| `combination` | query | [Combination](schemas.md#Combination) | Да | — |

### Ответы

| HTTP | Тело / MIME | Заголовки в схеме |
|---|---|---|
| 200 | [Candidate](schemas.md#Candidate) (`application/json`) | `Cache-Control` |
| 404 | [Error](schemas.md#Error) (`application/json`) | `Cache-Control` |
| 409 | [Error](schemas.md#Error) (`application/json`) | `Cache-Control` |
| 422 | [Error](schemas.md#Error) (`application/json`) | `Cache-Control` |
| 500 | [Error](schemas.md#Error) (`application/json`) | `Cache-Control` |

[Ошибки](errors.md) · [Примеры](examples.md) · [К списку](#операции).

<a id="getAsset"></a>

## GET /api/photo_check/{id}/assets/{asset_id}

| Свойство | Значение |
|---|---|
| operationId | `getAsset` |
| Клиент | `Загрузка браузером URL изображения` |
| Назначение и условия | Только image asset, связанный с проверкой. Векторы и частные пути не выдаются. |

### Вход

| Параметр | Где | Тип | Обязателен | Ограничения |
|---|---|---|---|---|
| `id` | path | string | Да | `minLength=1` |
| `asset_id` | path | string | Да | `minLength=1` |

### Ответы

| HTTP | Тело / MIME | Заголовки в схеме |
|---|---|---|
| 200 | string (`image/png`); string (`image/jpeg`) | `Cache-Control`, `X-Content-Type-Options`, `Content-Disposition` |
| 404 | [Error](schemas.md#Error) (`application/json`) | `Cache-Control` |
| 500 | [Error](schemas.md#Error) (`application/json`) | `Cache-Control` |

[Ошибки](errors.md) · [Примеры](examples.md) · [К списку](#операции).

<a id="getMaskSelection"></a>

## GET /api/photo_check/{id}/mask-selection

| Свойство | Значение |
|---|---|
| operationId | `getMaskSelection` |
| Клиент | `api.maskSelection() → beginMasks()` |
| Назначение и условия | Полный материализованный выбор; до готовности возможен RESULT_NOT_READY. |

### Вход

| Параметр | Где | Тип | Обязателен | Ограничения |
|---|---|---|---|---|
| `id` | path | string | Да | `minLength=1` |

### Ответы

| HTTP | Тело / MIME | Заголовки в схеме |
|---|---|---|
| 200 | [MaskSelection](schemas.md#MaskSelection) (`application/json`) | `Cache-Control` |
| 404 | [Error](schemas.md#Error) (`application/json`) | `Cache-Control` |
| 409 | [Error](schemas.md#Error) (`application/json`) | `Cache-Control` |
| 500 | [Error](schemas.md#Error) (`application/json`) | `Cache-Control` |

[Ошибки](errors.md) · [Примеры](examples.md) · [К списку](#операции).

<a id="recalculatePhotoCheck"></a>

## POST /api/photo_check/{id}/recalculate

| Свойство | Значение |
|---|---|
| operationId | `recalculatePhotoCheck` |
| Клиент | `api.recalculate() → submitMasks()` |
| Назначение и условия | Полный выбор вместо patch; новый ID, прежние snapshots; без локализации/кодирования. |

### Вход

| Параметр | Где | Тип | Обязателен | Ограничения |
|---|---|---|---|---|
| `id` | path | string | Да | `minLength=1` |
| `Idempotency-Key` | header | string | Да | `minLength=1` |

Тело `application/json`: [Recalculate](schemas.md#Recalculate); обязательно.

### Ответы

| HTTP | Тело / MIME | Заголовки в схеме |
|---|---|---|
| 202 | [Accepted](schemas.md#Accepted) (`application/json`) | `Cache-Control`, `Location` |
| 200 | [Accepted](schemas.md#Accepted) (`application/json`) | `Cache-Control` |
| 404 | [Error](schemas.md#Error) (`application/json`) | `Cache-Control` |
| 409 | [Error](schemas.md#Error) (`application/json`) | `Cache-Control` |
| 422 | [Error](schemas.md#Error) (`application/json`) | `Cache-Control` |
| 500 | [Error](schemas.md#Error) (`application/json`) | `Cache-Control` |
| 503 | [Error](schemas.md#Error) (`application/json`) | `Cache-Control` |

[Ошибки](errors.md) · [Примеры](examples.md) · [К списку](#операции).

<a id="health"></a>

## GET /health

| Свойство | Значение |
|---|---|
| operationId | `health` |
| Клиент | `Текущий frontend не вызывает` |
| Назначение и условия | Проверка базовой работоспособности и БД; не проверка readiness каталога и моделей. |

### Вход

Параметров нет.

### Ответы

| HTTP | Тело / MIME | Заголовки в схеме |
|---|---|---|
| 200 | [Health](schemas.md#Health) (`application/json`) | — |
| 503 | [LegacyHealthError](schemas.md#LegacyHealthError) (`application/json`) | — |

[Ошибки](errors.md) · [Примеры](examples.md) · [К списку](#операции).
