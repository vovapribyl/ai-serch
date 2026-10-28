[API: навигация](../api.md) · [Операции](operations.md) · [Модели](schemas.md) · [Ошибки](errors.md)

# Сценарии фронтенда и бэкенда

## Карта вызовов

Таблица связывает контракт с текущим клиентским кодом; наличие endpoint само по себе
не означает вызов из UI.

| Сценарий | Действие UI | Функции `api.js` | HTTP |
|---|---|---|---|
| Обновление экрана | `refresh`, `openCheck` | `status`, `check` | GET status → GET check при известном ID |
| UC-012 | `submit` | `post` | POST photo_check |
| Просмотр выдачи | `loadResults`, выбор комбинации | `results` | GET results; до двух выбранных комбинаций |
| Просмотр кандидата | Открытие деталей | `candidate` | GET candidates/{candidate_id} |
| Изображения | Отрисовка URL из ответа | Браузер загружает URL; отдельного метода `api.js` нет | GET assets/{asset_id} |
| UC-013 | `beginMasks`, `submitMasks` | `maskSelection`, `recalculate` | GET mask-selection → POST recalculate |
| UC-014 | Открытие истории | `history`, `check` | GET photo_check с пагинацией → GET check |
| UC-015 | Удаление записи | `remove` | DELETE photo_check/{id} |
| Техническая диагностика | В текущем UI не вызывается | Нет обёртки health | GET /health |

## UC-012: новое фото

Схема ограничена HTTP-границей; внутренний worker не изображён.

```mermaid
sequenceDiagram
    participant F as Фронтенд
    participant B as Бэкенд
    F->>B: GET /api/status
    B-->>F: 200 Status (can_start)
    F->>B: POST /api/photo_check + ключ + фото
    B-->>F: 202 Accepted + Location + ID
    loop Обновление до конечного состояния
        F->>B: GET /api/status
        B-->>F: 200 Status
        F->>B: GET /api/photo_check/{id}
        B-->>F: 200 Check (state, stage, outcome)
    end
    opt Есть доступная выбранная комбинация
        F->>B: GET /api/photo_check/{id}/results?combination=...
        B-->>F: 200 Results
    end
```

1. До принятия бэкенд валидирует вход; отказ не является принятой проверкой.
2. UI блокирует действия на время исполнения и показывает фактическую стадию.
3. После конечного состояния UI читает доступные комбинации.
4. `FAILED`/`INTERRUPTED` и отсутствующие части показываются явно; технический отказ не означает новый товар.

## UC-013: пересчёт областей

Схема показывает создание варианта; исходная проверка не переписывается.

```mermaid
sequenceDiagram
    participant F as Фронтенд
    participant B as Бэкенд
    F->>B: GET /api/photo_check/{id}/mask-selection
    B-->>F: 200 MaskSelection
    Note over F: Пользователь меняет полный выбор
    F->>B: POST /api/photo_check/{id}/recalculate + новый ключ
    B-->>F: 202 Accepted + новый ID
    F->>B: GET /api/photo_check/{new_id}
    B-->>F: 200 Check
    opt Вариант завершён и результат доступен
        F->>B: GET /api/photo_check/{new_id}/results?combination=...
        B-->>F: 200 Results
    end
```

- Перед редактором текущий UI проверяет `state=COMPLETED` и `outcome=OK`.
- В запросе остаётся минимум одна область запроса; пустой выбор не принимается.
- Вариант использует сохранённые векторы; повторной локализации/кодирования нет.

## Потеря ответа на POST

Схема описывает неопределённость, а не автоматический retry.

```mermaid
sequenceDiagram
    participant F as Фронтенд
    participant B as Бэкенд
    F->>B: POST с ключом K
    Note over F,B: Ответ потерян; принятие команды клиенту неизвестно
    F->>B: GET /api/status
    B-->>F: Status или ошибка связи
    Note over F: Сохранить K и прежний вход
    opt Пользователь явно повторяет команду
        F->>B: Тот же POST с K и прежним содержимым
        B-->>F: Прежний ID, если команда уже была принята
    end
```

Frontend помечает явный отказ только для известных HTTP-кодов с `error.code`.
Остальные ошибки оставляют неопределённость. Успешное последующее наблюдение
может восстановить известную проверку; само истечение 15 секунд не останавливает ML.

## История и удаление

Ниже — короткие последовательности вместо дополнительных диаграмм.

| Задача | Последовательность | Граница |
|---|---|---|
| Открыть запись | GET списка групп → GET записей группы → GET проверки → доступные results | Чтение не запускает модели и не ранжирует |
| Удалить | DELETE выбранного ID → `204` → обновить историю | Успех только после очистки; другие варианты и корпус сохраняются |
| Ошибка очистки | DELETE → `500 DELETE_FAILED` → показать причину | GET `404` скрытой записи не доказывает завершённое физическое удаление |
