# Хранение данных стенда

2026-10-21. DRAFT физической проекции. Канонический смысл данных —
[логическая модель v0.4](../corpus-optimization/local-test-stand-data-model.md).
Ни таблицы, ни миграция не созданы. Источники моделей/корпуса не переимпортируются.

## Предлагаемые таблицы

| Таблица | Ключи и данные | Ограничения |
|---|---|---|
| stand_corpus | corpus_version TEXT PK; manifest_ref/digest, profiles JSONB NOT NULL | Immutable; digest SHA-256; источник source_row закреплён manifest, неизвестный workbook digest не выдумывается |
| stand_processing | id TEXT PK; fingerprint, profiles JSONB NOT NULL | Immutable;3 модели с фактическими revision/dimension и decode/localization/crop/matching/formula/tie-break |
| stand_query | id TEXT PK; processing_id FK; payload JSONB NOT NULL | Оригинал, геометрия, regions/vectors по asset IDs. Пустой regions до локализации/NO_NAILS отличим от недоступности по completeness/outcome |
| stand_groups | group_id TEXT PK; root_id TEXT UNIQUE; corpus/query/processing FKs; control JSONB NOT NULL | root_id не FK на живой check. Общие зависимости/контроль неизменны, query.processing совпадает с group.processing |
| stand_checks | id TEXT PK; group_id FK; kind/state/stage/outcome; selection JSONB nullable; timestamps; history/cleanup; diagnostics JSONB; delete_state ACTIVE/PENDING; delete_plan JSONB nullable | parent_id TEXT nullable без FK. INITIAL:selection null до валидной локализации; recalc:полный выбор с >=1 областью запроса до принятия. Одно QUEUED/RUNNING на экземпляр |
| stand_commands | key TEXT PK; digest; kind; base_id nullable; check_id TEXT; deleted BOOLEAN | Ключ глобален на экземпляр; check_id не обязательный FK на живую запись. Команда immutable, deleted меняется при удалении, квитанция не содержит фото/результатов; автоматического TTL нет |
| stand_units | check_id FK; combination; kind MATCH/RANKING; unit_key; asset_id FK; digest | PK(check_id,combination,kind,unit_key). MATCH key=catalog_photo_id; RANKING key=formula. Только целая проверенная единица; никакого частичного порядка с окончательными рангами |
| stand_assets | id TEXT PK; kind; scope STAND/CORPUS; content_ref nullable; digest/MIME/bytes nullable; availability | Internal content_ref не принимается от клиента. bytes>=0, digest указанного алгоритма. CORPUS никогда не удаляется cleanup истории |
| stand_asset_uses | asset_id FK; check_id FK nullable; query_id FK nullable | Ровно один владелец check/query; UNIQUE пары asset+владелец. SQL/cleanup защищают от удаления файла с оставшимся пользователем |

delete_state и delete_plan — внутренние поля удаления, не новые публичные
статусы задания. У ACTIVE plan=null. У PENDING plan обязателен: ID выбранного
check, затронутые group/query, список asset ID/internal ref, scope, действие
release/retain и подтверждённый прогресс очистки каждого файла. Он сохраняется
в PostgreSQL до снятия uses и не зависит от памяти HTTP/worker.

FK удаления метаданных исполняются явно сценарием: DB cascade к вариантам
не задаётся. shared query/его assets сохраняются, пока на него ссылается группа.
Группа без записей не выдаётся в истории. После последнего check освобождаются
её ссылки, ненужные query/assets; shared processing/corpus не являются фото
удалённой проверки и могут оставаться. Квитанции не возвращают пользовательские данные.
Переиспользование физического файла по digest допустимо только с корректным
учётом uses; дедупликация не обязательна для первой реализации.

## Поля внутри значений

| Значение | Проверка |
|---|---|
| Region | ordinal — уникальный Integer>0 в своём представлении; geometry и mask/crop asset refs достаточны для наложения; исходные номера не меняются |
| Vector | model_key/revision, dimension>0, asset_ref и digest; ровно три модели каждой области полного представления, размерность и численный контракт прежние |
| Selection | query_enabled_region_ordinals:у recalc непустой уникальный набор; candidate_overrides:полный список изменений, каждый photo ID уникален и из закреплённого READY-корпуса |
| Override | enabled_region_ordinals обязателен, [] исключает фото. Отсутствие override включает все исходные области, не наследует выбор родителя |
| Match | Снимки/выбор/комбинация/фото согласованы; пары взаимно-однозначны и только из включённых областей; excluded не смешивается с unmatched; score конечный |
| Ranking | formula — all_query_regions/assigned_pairs; каждый товар один раз, ranks 1..candidate_count непрерывны; score=Match.scores[formula], expected_rank=ранг контрольного товара |
| Control | Ввод сохраняется текстом/null; source_row положительный/null; status обязателен. rank положительный/null, не 0; INVALID/UNKNOWN/DEFERRED/NO_NAILS не блокируют поиск |

Одна комбинация использует одно назначение для двух формул. Полный рейтинг
хранится в immutable-файле; top-10 и позиция читаются из него, не вычисляются
заново при GET. Match/Ranking проходят контроль до регистрации stand_units.
SQL constraints закрепляют типы/ключи/enum; межобъектные равенства проверяет
ядро, адаптер не получает право менять смысл правил.

## Запись и удаление

1. Admission guard исключает гонки start/delete. Lookup квитанции до BUSY.
2. Входные файлы проверены; одной короткой транзакцией пишутся check, command,
   ссылки и допуск. При ошибке guard освобождается, worker не начинается.
3. Worker отдаёт plain данные/ссылки проверенных parts. Файл публикуется до
   ссылки SQL; неподтверждённый файл — orphan, не готовый результат.
4. При ошибке финальной записи проверенный результат может остаться в памяти:
   COMPLETE и history_status FAILED совместимы, долговечность не обещается.
5. Под общим admission guard одна короткая транзакция фиксирует PENDING,
   полный delete_plan, deleted у квитанции и снимает uses выбранной записи.
   После последней записи группы план включает освобождаемые group/query uses.
   GET скрывает запись только после commit; при rollback всё остаётся ACTIVE.
6. Cleanup читает сохранённый план. Перед unlink повторно проверяет отсутствие
   любых uses под тем же guard; CORPUS и общие файлы сохраняет. Каждый успешный
   шаг отмечает в плане. Повторное отсутствие уже удалённого файла допустимо
   после проверки его ожидаемой внутренней идентичности. Новые ссылки на
   удаляемый объект в PENDING запрещены.
7. Только после подтверждения плана одной транзакцией удаляет stand_units,
   затем stand_checks и ненужные group/query, их uses и метаданные освобождённых
   assets в порядке FK. Квитанция с deleted сохраняется. До этого check и план
   остаются в БД; сбой/restart продолжает их очистку, 204 выдаётся только в конце.

GET скрытой записи 404 не доказывает завершённую очистку. Отметка и блокировка
uses предотвращают удаление общего файла, пока другой вариант им пользуется.
Состояния и восстановление — [lifecycle.md](contracts/lifecycle.md).
