[API: навигация](../api.md) · [Операции](operations.md) · [Модели](schemas.md) · [Ошибки](errors.md)

# Примеры обмена

Все ID, время и сообщения ниже синтетические. Это примеры формы контракта,
не результаты реального запроса. HTTP-методы здесь не выполнялись.

## Загрузка фото

```http
POST /api/photo_check HTTP/1.1
Idempotency-Key: demo-create-1
Content-Type: multipart/form-data; boundary=demo-boundary

--demo-boundary
Content-Disposition: form-data; name="photo"; filename="example.png"
Content-Type: image/png

<binary PNG bytes>
--demo-boundary--
```

Это иллюстрация multipart, не готовое тело: `<binary PNG bytes>` заменяет файл.
Браузерный UI использует FormData и сам формирует boundary.

## Готовность

Модель: [Status](schemas.md#Status).

```json
{
  "ready": true,
  "can_start": true,
  "block_reason": null,
  "active_photo_check_id": null,
  "ui_locked": false,
  "corpus": {
    "version": "demo-corpus",
    "ready_count": 542
  },
  "models_ready": true,
  "cleanup_status": "CONFIRMED"
}
```

## Команда принята

Модель: [Accepted](schemas.md#Accepted).

Ответ POST: `202`, `Location: /api/photo_check/demo-check-1`.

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

## Полный выбор для пересчёта

Модель: [Recalculate](schemas.md#Recalculate).

Тело POST `/api/photo_check/demo-check-1/recalculate` с новым ключом команды.
Фото `demo-photo-1` должно существовать в исходной проверке; пустой override
исключает его области. Остальные кандидаты не переопределяются.

```json
{
  "query": {
    "enabled_region_ordinals": [
      1,
      2
    ]
  },
  "candidate_overrides": [
    {
      "catalog_photo_id": "demo-photo-1",
      "enabled_region_ordinals": []
    }
  ]
}
```

## Ошибка занятого стенда

Модель: [Error](schemas.md#Error).

HTTP `409`.

```json
{
  "error": {
    "code": "BUSY",
    "message": "Другая проверка ещё выполняется.",
    "details": {}
  }
}
```

## Пустая страница истории

Модель: [GroupPage](schemas.md#GroupPage).

```json
{
  "groups": [],
  "next_cursor": null
}
```

## Базовая работоспособность

Модель: [Health](schemas.md#Health).

```json
{
  "status": "ok",
  "database": "ok"
}
```

## Получение рейтингов и удаление

| Действие | Запрос | Ответ |
|---|---|---|
| Выдача одной модели | `GET /api/photo_check/demo-check-1/results?combination=openclip` | `200 Results` с двумя формулами либо ошибка доступности |
| Следующая страница | `GET /api/photo_check?limit=20&cursor=<opaque-cursor>` | Страница того же режима |
| Удаление | `DELETE /api/photo_check/demo-check-1` | `204`, без JSON-тела |

Тела Check/Results/Candidate подробно представлены [таблицами моделей](schemas.md).
Приведённые шесть JSON-примеров не покрывают все ответы и сценарии ошибок.
