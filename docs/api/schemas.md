[API: навигация](../api.md) · [Операции](operations.md) · [Модели](schemas.md) · [Ошибки](errors.md)

# Модели сообщений

Таблицы получены из существующего OpenAPI. «Обязательно» означает присутствие поля;
тип `null` отдельно разрешает пустое значение. Пропущенное поле и `null` не равнозначны.
Ссылки типов ведут к общему описанию модели. Полная машинная схема — [OpenAPI](../openapi.json).

## Индекс

[Combination](#Combination) · [Formula](#Formula) · [State](#State) · [Stage](#Stage) · [Outcome](#Outcome) · [HistoryStatus](#HistoryStatus) · [CleanupStatus](#CleanupStatus) · [ErrorData](#ErrorData) · [Error](#Error) · [Accepted](#Accepted) · [Status](#Status) · [HistoryItem](#HistoryItem) · [Group](#Group) · [GroupPage](#GroupPage) · [GroupEntriesPage](#GroupEntriesPage) · [Region](#Region) · [Query](#Query) · [ProcessingSnapshot](#ProcessingSnapshot) · [Check](#Check) · [Expected](#Expected) · [RankedItem](#RankedItem) · [Ranking](#Ranking) · [MatchLink](#MatchLink) · [ResultBase](#ResultBase) · [Pair](#Pair) · [Candidate](#Candidate) · [CandidateOverride](#CandidateOverride) · [Recalculate](#Recalculate) · [MaskSelection](#MaskSelection) · [Health](#Health) · [LegacyHealthError](#LegacyHealthError) · [Results](#Results)

<a id="Combination"></a>

## Combination

Допустимые значения: `openclip`, `dinov2`, `siglip2`, `openclip_dinov2`, `openclip_siglip2`, `dinov2_siglip2`, `openclip_dinov2_siglip2`.

<a id="Formula"></a>

## Formula

Допустимые значения: `all_query_regions`, `assigned_pairs`.

<a id="State"></a>

## State

Допустимые значения: `QUEUED`, `RUNNING`, `COMPLETED`, `FAILED`, `INTERRUPTED`.

<a id="Stage"></a>

## Stage

Допустимые значения: `WAITING`, `LOCALIZATION`, `EMBEDDING`, `RANKING`, `SAVING`, `FINISHED`.

<a id="Outcome"></a>

## Outcome

Допустимые значения: `OK`, `NO_NAILS`, `REGION_COUNT_LIMIT`, `TIMEOUT`, `RESOURCE_STOP`, `TECHNICAL_ERROR`, `RESTART_INTERRUPTED`.

<a id="HistoryStatus"></a>

## HistoryStatus

Допустимые значения: `SAVED`, `PARTIAL`, `FAILED`.

<a id="CleanupStatus"></a>

## CleanupStatus

Допустимые значения: `NOT_REQUIRED`, `NOT_STARTED`, `IN_PROGRESS`, `CONFIRMED`, `UNCONFIRMED`.

<a id="ErrorData"></a>

## ErrorData

| Поле | Тип | Обязательно | Ограничения и смысл |
|---|---|---|---|
| `code` | string | Да | По типу поля |
| `message` | string | Да | По типу поля |
| `details` | object | Да | По типу поля |

Лишние поля объекта запрещены.

<a id="Error"></a>

## Error

| Поле | Тип | Обязательно | Ограничения и смысл |
|---|---|---|---|
| `error` | [ErrorData](schemas.md#ErrorData) | Да | По типу поля |

Лишние поля объекта запрещены.

<a id="Accepted"></a>

## Accepted

| Поле | Тип | Обязательно | Ограничения и смысл |
|---|---|---|---|
| `id` | string | Да | `minLength=1` |
| `kind` | string | Да | `enum=["INITIAL", "MASK_RECALCULATION"]` |
| `parent_photo_check_id` | string / null | Да | Связь с предыдущей проверкой; не требует живого родителя. |
| `root_photo_check_id` | string | Да | `minLength=1`; Общий корень группы; исходная запись может быть удалена. |
| `state` | [State](schemas.md#State) | Да | По типу поля |
| `stage` | [Stage](schemas.md#Stage) | Да | По типу поля |
| `created_at` | string | Да | `format="date-time"` |
| `status_url` | string | Да | Адрес чтения состояния проверки. |

Лишние поля объекта запрещены.

<a id="Status"></a>

## Status

| Поле | Тип | Обязательно | Ограничения и смысл |
|---|---|---|---|
| `ready` | boolean | Да | Готовность стенда; не заменяет can_start. |
| `can_start` | boolean | Да | Можно ли принять новый запуск сейчас. |
| `block_reason` | string / null | Да | По типу поля |
| `active_photo_check_id` | string / null | Да | ID активной проверки или null. |
| `ui_locked` | boolean | Да | Признак блокировки интерфейса. |
| `corpus` | object | Да | Лишние поля запрещены |
| `corpus.version` | string | Да в объекте | `minLength=1` |
| `corpus.ready_count` | integer | Да в объекте | `minimum=0` |
| `models_ready` | boolean | Да | По типу поля |
| `cleanup_status` | [CleanupStatus](schemas.md#CleanupStatus) | Да | Состояние освобождения ресурсов, отдельно от результата. |

Лишние поля объекта запрещены.

<a id="HistoryItem"></a>

## HistoryItem

| Поле | Тип | Обязательно | Ограничения и смысл |
|---|---|---|---|
| `id` | string | Да | `minLength=1` |
| `kind` | string | Да | `enum=["INITIAL", "MASK_RECALCULATION"]` |
| `parent_photo_check_id` | string / null | Да | Связь с предыдущей проверкой; не требует живого родителя. |
| `root_photo_check_id` | string | Да | `minLength=1`; Общий корень группы; исходная запись может быть удалена. |
| `created_at` | string | Да | `format="date-time"` |
| `state` | [State](schemas.md#State) | Да | По типу поля |
| `outcome` | [Outcome](schemas.md#Outcome) / null | Да | По типу поля |
| `expected_source_row_input` | string / null | Да | Исходная контрольная строка; не фильтр каталога. |
| `duration_ms` | integer / null | Да | По типу поля |
| `thumbnail_url` | string / null | Да | По типу поля |

Лишние поля объекта запрещены.

<a id="Group"></a>

## Group

| Поле | Тип | Обязательно | Ограничения и смысл |
|---|---|---|---|
| `root_photo_check_id` | string | Да | `minLength=1`; Общий корень группы; исходная запись может быть удалена. |
| `root_deleted` | boolean | Да | По типу поля |
| `check_count` | integer | Да | `minimum=1` |
| `latest_created_at` | string | Да | `format="date-time"` |

Лишние поля объекта запрещены.

<a id="GroupPage"></a>

## GroupPage

| Поле | Тип | Обязательно | Ограничения и смысл |
|---|---|---|---|
| `groups` | array&lt;[Group](schemas.md#Group)&gt; | Да | По типу поля |
| `next_cursor` | string / null | Да | Непрозрачный cursor; null означает конец. |

Лишние поля объекта запрещены.

<a id="GroupEntriesPage"></a>

## GroupEntriesPage

| Поле | Тип | Обязательно | Ограничения и смысл |
|---|---|---|---|
| `group` | object | Да | Лишние поля запрещены |
| `group.root_photo_check_id` | string | Да в объекте | `minLength=1` |
| `group.root_deleted` | boolean | Да в объекте | По типу поля |
| `group.check_count` | integer | Да в объекте | `minimum=1` |
| `items` | array&lt;[HistoryItem](schemas.md#HistoryItem)&gt; | Да | По типу поля |
| `next_cursor` | string / null | Да | Непрозрачный cursor; null означает конец. |

Лишние поля объекта запрещены.

<a id="Region"></a>

## Region

| Поле | Тип | Обязательно | Ограничения и смысл |
|---|---|---|---|
| `ordinal` | integer | Да | `minimum=1` |
| `enabled` | boolean | Да | По типу поля |
| `mask_url` | string / null | Да | По типу поля |
| `crop_url` | string / null | Да | По типу поля |

Лишние поля объекта запрещены.

<a id="Query"></a>

## Query

| Поле | Тип | Обязательно | Ограничения и смысл |
|---|---|---|---|
| `original_url` | string / null | Да | По типу поля |
| `regions` | array&lt;[Region](schemas.md#Region)&gt; | Да | По типу поля |
| `completeness` | string | Да | `enum=["COMPLETE", "PARTIAL"]`; Полнота доступных данных, отдельно от сохранности истории. |

Лишние поля объекта запрещены.

<a id="ProcessingSnapshot"></a>

## ProcessingSnapshot

| Поле | Тип | Обязательно | Ограничения и смысл |
|---|---|---|---|
| `id` | string | Да | `minLength=1` |
| `fingerprint` | string | Да | По типу поля |
| `models` | array&lt;object&gt; | Да | `minItems=3`; `maxItems=3` |
| `decode_profile` | object | Да | По типу поля |
| `localization_profile` | object | Да | По типу поля |
| `crop_profile` | object | Да | По типу поля |
| `matching_revision` | string | Да | `minLength=1` |
| `formula_revisions` | object | Да | Лишние поля запрещены |
| `formula_revisions.all_query_regions` | string | Да в объекте | `minLength=1` |
| `formula_revisions.assigned_pairs` | string | Да в объекте | `minLength=1` |
| `tie_break` | object | Да | По типу поля |

Лишние поля объекта запрещены.

<a id="Check"></a>

## Check

| Поле | Тип | Обязательно | Ограничения и смысл |
|---|---|---|---|
| `id` | string | Да | `minLength=1` |
| `kind` | string | Да | `enum=["INITIAL", "MASK_RECALCULATION"]` |
| `parent_photo_check_id` | string / null | Да | Связь с предыдущей проверкой; не требует живого родителя. |
| `root_photo_check_id` | string | Да | `minLength=1`; Общий корень группы; исходная запись может быть удалена. |
| `state` | [State](schemas.md#State) | Да | По типу поля |
| `stage` | [Stage](schemas.md#Stage) | Да | По типу поля |
| `outcome` | [Outcome](schemas.md#Outcome) / null | Да | По типу поля |
| `created_at` | string | Да | `format="date-time"` |
| `started_at` | string / null | Да | По типу поля |
| `finished_at` | string / null | Да | По типу поля |
| `elapsed_ms` | integer | Да | `minimum=0` |
| `duration_ms` | integer / null | Да | По типу поля |
| `cleanup_status` | [CleanupStatus](schemas.md#CleanupStatus) | Да | Состояние освобождения ресурсов, отдельно от результата. |
| `history_status` | [HistoryStatus](schemas.md#HistoryStatus) | Да | Подтверждение записи истории, отдельно от исполнения. |
| `expected_source_row_input` | string / null | Да | Исходная контрольная строка; не фильтр каталога. |
| `corpus_version` | string | Да | `minLength=1` |
| `query_representation_id` | string | Да | `minLength=1` |
| `processing` | [ProcessingSnapshot](schemas.md#ProcessingSnapshot) | Да | По типу поля |
| `available_combinations` | array&lt;[Combination](schemas.md#Combination)&gt; | Да | `uniqueItems=true`; Комбинации, чьи части доступны для чтения. |
| `query` | [Query](schemas.md#Query) | Да | По типу поля |
| `error` | [ErrorData](schemas.md#ErrorData) / null | Да | По типу поля |
| `current_model` | string / null | Да | Текущая модель либо null; не процент готовности. |

Лишние поля объекта запрещены.

<a id="Expected"></a>

## Expected

| Поле | Тип | Обязательно | Ограничения и смысл |
|---|---|---|---|
| `input` | string / null | Да | По типу поля |
| `source_row` | integer / null | Да | По типу поля |
| `status` | string | Да | `enum=["NOT_PROVIDED", "INVALID", "UNKNOWN", "DEFERRED", "NO_NAILS", "READY", "EXCLUDED_FROM_CHECK"]` |
| `message` | string / null | Да | По типу поля |

Лишние поля объекта запрещены.

<a id="RankedItem"></a>

## RankedItem

| Поле | Тип | Обязательно | Ограничения и смысл |
|---|---|---|---|
| `rank` | integer | Да | `minimum=1` |
| `candidate_id` | string | Да | `minLength=1` |
| `source_row` | integer | Да | `minimum=1` |
| `score` | number | Да | Оценка сходства; не вероятность тождества товара. |
| `photo_url` | string | Да | По типу поля |

Лишние поля объекта запрещены.

<a id="Ranking"></a>

## Ranking

| Поле | Тип | Обязательно | Ограничения и смысл |
|---|---|---|---|
| `formula` | [Formula](schemas.md#Formula) | Да | По типу поля |
| `expected_rank` | integer / null | Да | Позиция контроля вне/внутри top-10; null при отсутствии позиции. |
| `items` | array&lt;[RankedItem](schemas.md#RankedItem)&gt; | Да | `maxItems=10` |

Лишние поля объекта запрещены.

<a id="MatchLink"></a>

## MatchLink

| Поле | Тип | Обязательно | Ограничения и смысл |
|---|---|---|---|
| `candidate_id` | string | Да | `minLength=1` |
| `catalog_photo_id` | string | Да | `minLength=1` |

Лишние поля объекта запрещены.

<a id="ResultBase"></a>

## ResultBase

| Поле | Тип | Обязательно | Ограничения и смысл |
|---|---|---|---|
| `photo_check_id` | string | Да | `minLength=1` |
| `combination` | [Combination](schemas.md#Combination) | Да | По типу поля |
| `corpus_version` | string | Да | `minLength=1` |
| `outcome` | [Outcome](schemas.md#Outcome) / null | Да | По типу поля |
| `candidate_count` | integer | Да | `minimum=0`; Число допустимых товаров, а не число уже обработанных. |
| `expected` | [Expected](schemas.md#Expected) | Да | По типу поля |
| `history_status` | [HistoryStatus](schemas.md#HistoryStatus) | Да | Подтверждение записи истории, отдельно от исполнения. |
| `rankings` | array&lt;[Ranking](schemas.md#Ranking)&gt; | Да | `maxItems=2` |
| `completeness` | string | Да | `enum=["COMPLETE", "PARTIAL"]`; Полнота доступных данных, отдельно от сохранности истории. |
| `ranking_status` | string | Да | `enum=["COMPLETE", "INSUFFICIENT_CANDIDATES", "PARTIAL"]` |
| `available_matches` | array&lt;[MatchLink](schemas.md#MatchLink)&gt; | Нет | Доступные сопоставления; обязательно для PARTIAL Results. |
| `missing_parts` | array&lt;string&gt; | Нет | Явно недоступные части; обязательно для PARTIAL Results. |

Лишние поля объекта запрещены.

<a id="Pair"></a>

## Pair

| Поле | Тип | Обязательно | Ограничения и смысл |
|---|---|---|---|
| `query_region` | integer | Да | `minimum=1` |
| `candidate_region` | integer | Да | `minimum=1` |
| `similarity` | number | Да | По типу поля |
| `per_model_similarity` | object | Да | По типу поля |

Лишние поля объекта запрещены.

<a id="Candidate"></a>

## Candidate

| Поле | Тип | Обязательно | Ограничения и смысл |
|---|---|---|---|
| `photo_check_id` | string | Да | `minLength=1` |
| `candidate_id` | string | Да | `minLength=1` |
| `source_row` | integer | Да | `minimum=1` |
| `catalog_photo_id` | string | Да | `minLength=1` |
| `match_status` | string | Да | `enum=["MATCHED", "EXCLUDED"]` |
| `combination` | [Combination](schemas.md#Combination) | Да | По типу поля |
| `original_url` | string / null | Да | По типу поля |
| `regions` | array&lt;[Region](schemas.md#Region)&gt; | Да | По типу поля |
| `pairs` | array&lt;[Pair](schemas.md#Pair)&gt; | Да | По типу поля |
| `excluded_query_regions` | array&lt;integer&gt; | Да | `uniqueItems=true` |
| `excluded_candidate_regions` | array&lt;integer&gt; | Да | `uniqueItems=true` |
| `unmatched_query_regions` | array&lt;integer&gt; | Да | `uniqueItems=true` |
| `unmatched_candidate_regions` | array&lt;integer&gt; | Да | `uniqueItems=true` |
| `scores` | object | Да | Лишние поля запрещены |
| `scores.all_query_regions` | number / null | Да в объекте | По типу поля |
| `scores.assigned_pairs` | number / null | Да в объекте | По типу поля |

Лишние поля объекта запрещены.

<a id="CandidateOverride"></a>

## CandidateOverride

| Поле | Тип | Обязательно | Ограничения и смысл |
|---|---|---|---|
| `catalog_photo_id` | string | Да | `minLength=1` |
| `enabled_region_ordinals` | array&lt;integer&gt; | Да | `uniqueItems=true`; Полный набор включённых исходных номеров областей. |

Лишние поля объекта запрещены.

<a id="Recalculate"></a>

## Recalculate

| Поле | Тип | Обязательно | Ограничения и смысл |
|---|---|---|---|
| `query` | object | Да | Лишние поля запрещены |
| `query.enabled_region_ordinals` | array&lt;integer&gt; | Да в объекте | `minItems=1`; `uniqueItems=true` |
| `candidate_overrides` | array&lt;[CandidateOverride](schemas.md#CandidateOverride)&gt; | Да | Полные замены выбора для перечисленных фото; отсутствие override сохраняет стандартный выбор. |

Лишние поля объекта запрещены.

<a id="MaskSelection"></a>

## MaskSelection

| Поле | Тип | Обязательно | Ограничения и смысл |
|---|---|---|---|
| `photo_check_id` | string | Да | `minLength=1` |
| `scope` | string | Да | `enum=["PHOTO_CHECK_ONLY"]` |
| `corpus_version` | string | Да | `minLength=1` |
| `query` | object | Да | Лишние поля запрещены |
| `query.available_region_ordinals` | array&lt;integer&gt; | Да в объекте | `uniqueItems=true` |
| `query.enabled_region_ordinals` | array&lt;integer&gt; | Да в объекте | `uniqueItems=true` |
| `candidate_overrides` | array&lt;[CandidateOverride](schemas.md#CandidateOverride)&gt; | Да | Полные замены выбора для перечисленных фото; отсутствие override сохраняет стандартный выбор. |

Лишние поля объекта запрещены.

<a id="Health"></a>

## Health

| Поле | Тип | Обязательно | Ограничения и смысл |
|---|---|---|---|
| `status` | string | Да | `enum=["ok"]` |
| `database` | string | Да | `enum=["ok"]` |

Лишние поля объекта запрещены.

<a id="LegacyHealthError"></a>

## LegacyHealthError

| Поле | Тип | Обязательно | Ограничения и смысл |
|---|---|---|---|
| `detail` | string | Да | По типу поля |

Лишние поля объекта запрещены.

<a id="Results"></a>

## Results

Базовые поля: [ResultBase](#ResultBase). Дополнительные условия схемы:

| Условие | Ограничение |
|---|---|
| `completeness=PARTIAL` | Обязательны `available_matches`, `missing_parts`; `ranking_status=PARTIAL` |
| Иначе | Ровно два рейтинга; `ranking_status=COMPLETE` или `INSUFFICIENT_CANDIDATES` |

Для COMPLETE две формулы различны по прикладному контракту. Неполный порядок
не выдаётся за рейтинг. Схема полей и межполевая проверка приложения дополняют друг друга.
