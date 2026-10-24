# Сопоставление критериев с проверками

2026-10-23.48 заголовков Scenario/Scenario Outline из
[исходного API](../corpus-optimization/local-test-stand-api-examples.md), раздел12
и дополнение12.10. Номер строки — локатор текущей утверждённой версии, не новый ID.

Это evidence pytest/Node и ручной сверки, **не запуск Gherkin runner и не приёмка
реальной системы**. Исходные @draft/@not_executed не переписывались. MODEL_FREE
означает проверку поведения на искусственных данных; PARTIAL называет оставшуюся
нативную зависимость. Все Examples сверяются с параметрическими тестами и общими
наборами соответствующего модуля, а не с одним единственным case в строке.
В колонке «Тест» имя приведено без общего префикса test_. Строка указывает
основное свидетельство; связанные случаи перечислены в [coverage](coverage.md).

| № | Исходный сценарий | Тест | Граница evidence |
|---|---|---|---|
| 1 | Допуск с целым совместимым корпусом (стр.893) | [test_stand_catalog.py](../../tests/test_stand_catalog.py), `ready_admission_requires_one_complete_photo_per_source` | PARTIAL: синтетический каталог; реальные542/674 и модели не проверены |
| 2 | Некорректный корпус закрывает поиск (стр.903) | [test_stand_catalog.py](../../tests/test_stand_catalog.py), `catalog_refuses_unpinned_ambiguous_or_inconsistent_source` | PARTIAL: искусственные нарушения; реальный frozen corpus не проверен |
| 3 | Активное задание закрывает новый запуск (стр.915) | [test_stand_application.py](../../tests/test_stand_application.py), `accept_is_durable_before_worker_and_duplicate_lookup_precedes_busy` | MODEL_FREE |
| 4 | Просмотр доступен при неподтверждённой очистке (стр.922) | [test_stand_views.py](../../tests/test_stand_views.py), `status_separates_ui_lock_from_cleanup_and_readiness` | MODEL_FREE |
| 5 | Health не заменяет проверку готовности (стр.930) | [test_stand_read_api.py](../../tests/test_stand_read_api.py), `status_is_public_and_active_terminal_record_does_not_lock_ui` | MODEL_FREE |
| 6 | Недоступная БД отражается в health (стр.938) | [test_stand_api.py](../../tests/test_stand_api.py), `transport_redacts_unexpected_failures_and_legacy_health` | MODEL_FREE |
| 7 | Приём поддерживаемого изображения (стр.954) | [test_stand_openapi.py](../../tests/test_stand_openapi.py), `both_supported_upload_formats_match_frozen_contract` | MODEL_FREE |
| 8 | Отклонение недопустимого файла до ML (стр.968) | [test_stand_api.py](../../tests/test_stand_api.py), `invalid_upload_never_creates_job_or_artifact` | MODEL_FREE |
| 9 | Проверка ограничения декодирования (стр.980) | [test_stand_contracts.py](../../tests/test_stand_contracts.py), `image_limits_close_before_decode_or_model` | MODEL_FREE |
| 10 | Успешная первичная проверка рассчитывает весь результат (стр.986) | [test_stand_calculation.py](../../tests/test_stand_calculation.py), `initial_calculation_reuses_crops_three_embeddings_and_full_fourteen_orders` | PARTIAL: fake SDK; полный порядок542 отдельно в ranking tests |
| 11 | Повтор принятой команды возвращает прежнюю проверку (стр.1006) | [test_stand_application.py](../../tests/test_stand_application.py), `accept_is_durable_before_worker_and_duplicate_lookup_precedes_busy` | MODEL_FREE |
| 12 | Конфликт содержимого одного ключа (стр.1017) | [test_stand_api.py](../../tests/test_stand_api.py), `conflict_and_busy_never_publish_unused_upload` | MODEL_FREE |
| 13 | Вторая вкладка не запускает параллельное задание (стр.1024) | [test_stand_delete.py](../../tests/test_stand_delete.py), `concurrent_same_key_commits_one_command_check_and_job` | MODEL_FREE |
| 14 | Потеря ответа не создаёт новый запуск (стр.1031) | [test_stand_application.py](../../tests/test_stand_application.py), `accept_is_durable_before_worker_and_duplicate_lookup_precedes_busy` | MODEL_FREE |
| 15 | Старый ключ не восстанавливает удалённую проверку (стр.1038) | [test_stand_delete.py](../../tests/test_stand_delete.py), `sql_delete_parent_preserves_child_query_assets_and_tombstone` | MODEL_FREE |
| 16 | Переключение комбинаций читает готовые выдачи (стр.1056) | [test_stand_views.py](../../tests/test_stand_views.py), `full_rank_18_is_read_without_recomputing_and_control_uses_source_row` | MODEL_FREE |
| 17 | Обе формулы используют одно назначение (стр.1064) | [test_stand_ranking.py](../../tests/test_stand_ranking.py), `two_formulas_share_assignment_and_use_different_denominators` | MODEL_FREE |
| 18 | Пустое назначение соблюдает численный контракт (стр.1073) | [test_stand_ranking.py](../../tests/test_stand_ranking.py), `sparse_selection_preserves_original_ordinals_and_excluded_photo` | PARTIAL: EXCLUDED имеет pairs пуст и scores null; общий контракт пустого назначения ещё требует frozen replay055 |
| 19 | Top-10 и контрольная позиция берутся из одного полного рейтинга (стр.1080) | [test_stand_read_api.py](../../tests/test_stand_read_api.py), `results_control_position_and_scoped_image_urls` | MODEL_FREE |
| 20 | Малый допустимый набор не выдается за полный top-10 (стр.1089) | [test_stand_views.py](../../tests/test_stand_views.py), `small_complete_rankings_are_not_partial` | MODEL_FREE |
| 21 | Контрольная строка не влияет на поиск (стр.1101) | [test_stand_views.py](../../tests/test_stand_views.py), `control_status_does_not_change_saved_orders` | MODEL_FREE |
| 22 | Недоступный рейтинг не выдаётся за результат (стр.1116) | [test_stand_views.py](../../tests/test_stand_views.py), `active_and_terminal_without_results_are_distinct` | MODEL_FREE |
| 23 | Разбор относится к конкретному фото и комбинации (стр.1137) | [test_stand_read_api.py](../../tests/test_stand_read_api.py), `candidate_read_is_bound_to_combination_and_exposes_no_refs` | MODEL_FREE |
| 24 | Чтение связанного файла (стр.1145) | [test_stand_query_completion.py](../../tests/test_stand_query_completion.py), `finished_query_has_readable_masks_vectors_selection_and_public_urls` | MODEL_FREE |
| 25 | Чужой файл недоступен через проверку (стр.1152) | [test_stand_read_api.py](../../tests/test_stand_read_api.py), `results_control_position_and_scoped_image_urls` | MODEL_FREE |
| 26 | Чтение выбора восстанавливает участие областей (стр.1158) | [test_stand_recalculation.py](../../tests/test_stand_recalculation.py), `http_mask_selection_recalc_excluded_and_restore` | MODEL_FREE |
| 27 | Принятие и расчёт нового варианта (стр.1177) | [test_stand_recalculation.py](../../tests/test_stand_recalculation.py), `recalc_admits_immutable_variant_before_execution_and_key_replay_precedes_busy` | MODEL_FREE |
| 28 | Пустой запрос отклоняется (стр.1189) | [test_stand_recalculation.py](../../tests/test_stand_recalculation.py), `http_rejects_invalid_full_selection_before_accept` | MODEL_FREE |
| 29 | Недопустимые ссылки выбора отклоняются (стр.1196) | [test_stand_recalculation.py](../../tests/test_stand_recalculation.py), `invalid_references_do_not_accept_or_launch` | MODEL_FREE |
| 30 | Пустой override исключает фото только из варианта (стр.1209) | [test_stand_recalculation.py](../../tests/test_stand_recalculation.py), `recalc_uses_saved_vectors_excludes_and_restores_without_changing_original` | MODEL_FREE |
| 31 | Отказ записи до принятия не запускает вычисления (стр.1218) | [test_stand_recalculation.py](../../tests/test_stand_recalculation.py), `sql_variant_accept_rollback_never_starts_worker` | MODEL_FREE |
| 32 | Недоступные векторы не восстанавливаются скрытым ML (стр.1225) | [test_stand_recalculation.py](../../tests/test_stand_recalculation.py), `missing_vectors_or_failed_accept_never_trigger_fallback_models` | MODEL_FREE |
| 33 | Возврат полного выбора восстанавливает исходный результат (стр.1232) | [test_stand_recalculation.py](../../tests/test_stand_recalculation.py), `recalc_uses_saved_vectors_excludes_and_restores_without_changing_original` | MODEL_FREE |
| 34 | Конечные исходы остаются различимыми (стр.1251) | [test_stand_worker.py](../../tests/test_stand_worker.py), `error_event_preserves_allowed_outcome` | PARTIAL: outcome events/NO_NAILS/limit/timeout на fake; реальные RSS/MPS не измерены |
| 35 | Расчёт завершён, но финальная запись не удалась (стр.1266) | [test_stand_application.py](../../tests/test_stand_application.py), `complete_in_memory_survives_final_history_failure_and_is_not_partial` | MODEL_FREE |
| 36 | История открывает сохранённые условия без вычислений (стр.1274) | [test_stand_history.py](../../tests/test_stand_history.py), `sql_restart_and_missing_file_open_variant_without_computation` | MODEL_FREE |
| 37 | Перезапуск сохраняет завершённую историю (стр.1283) | [test_stand_history_repository.py](../../tests/test_stand_history_repository.py), `startup_preserves_terminal_result_and_artifacts` | MODEL_FREE |
| 38 | Перезапуск обнаруживает прерванную проверку (стр.1289) | [test_stand_history.py](../../tests/test_stand_history.py), `sql_interrupted_history_after_restart_does_not_resume` | MODEL_FREE |
| 39 | Удаление родителя сохраняет варианты (стр.1309) | [test_stand_delete.py](../../tests/test_stand_delete.py), `sql_delete_parent_preserves_child_query_assets_and_tombstone` | MODEL_FREE |
| 40 | Повтор удаления отсутствующей записи безопасен (стр.1318) | [test_stand_delete.py](../../tests/test_stand_delete.py), `sql_delete_parent_preserves_child_query_assets_and_tombstone` | MODEL_FREE |
| 41 | Активное задание блокирует удаление (стр.1324) | [test_stand_delete.py](../../tests/test_stand_delete.py), `http_delete_busy_failure_and_confirmed_empty_response` | MODEL_FREE |
| 42 | Ошибка удаления не выдается за успех (стр.1331) | [test_stand_delete.py](../../tests/test_stand_delete.py), `http_delete_busy_failure_and_confirmed_empty_response` | MODEL_FREE |
| 43 | Операции стенда не изменяют корпус (стр.1339) | [test_stand_delete.py](../../tests/test_stand_delete.py), `sql_last_variant_removes_owned_files_metadata_but_preserves_corpus` | NOT_EXECUTED на реальном корпусе; тест сохраняет синтетический CORPUS asset |
| 44 | Страницы группы доступны после удаления root (стр.1401) | [test_stand_history.py](../../tests/test_stand_history.py), `sql_group_entries_exceed_page_keep_variants_when_root_hidden` | MODEL_FREE |
| 45 | Ошибка не скрывает подтверждённые части (стр.1410) | [test_stand_read_api.py](../../tests/test_stand_read_api.py), `read_endpoints_preserve_partial_and_unsaved_complete` | MODEL_FREE |
| 46 | Полный результат из памяти не считается сохранённым (стр.1420) | [test_stand_views.py](../../tests/test_stand_views.py), `complete_unsaved_result_is_not_partial` | MODEL_FREE |
| 47 | Повтор удаления завершает незавершённую очистку (стр.1429) | [test_stand_delete.py](../../tests/test_stand_delete.py), `restart_resumes_unlink_before_progress_commit` | MODEL_FREE |
| 48 | Повтор после restart читает прежнюю квитанцию (стр.1437) | [test_stand_composition.py](../../tests/test_stand_composition.py), `composed_startup_recovers_sql_and_duplicate_does_not_launch_worker` | MODEL_FREE: SQL restart/receipt; preflight моделей подменён |

## Что ещё выполнить

- 052/055/056 завершены. Один реальный цикл UC-012→UC-013 проверен по HTTP/SQL;
  [результаты и пределы](quickstart.md#успешный-цикл056-23октября).
- Проверка одного фото не закрывает все48 Gherkin на реальных данных и качество
  поиска. Gherkin runner не запускался; model-free evidence сохраняет свой статус.
- Итоговое независимое review/evidence и приёмка владельцем:057.
  Самопроверка и успешный ограниченный цикл не заменяют пользовательскую приёмку.

## Дополнительная сверка HTTP

[test_stand_openapi.py](../../tests/test_stand_openapi.py) проверяет ответы всех11
операций по зафиксированному [OpenAPI](contracts/openapi.json), включая required/null,
enums, полную/частичную выдачу, страницы истории, повтор и204 без тела. Схема не
генерируется из проверяемых Pydantic-классов. Использован jsonschema Draft202012;
в runtime dependency он не добавлен. Дубли одиночных query-параметров отклоняются,
JSON-команда требует application/json и UTF-8 до создания нового задания.


Поведение второй вкладки, потери ответа, повторного key и reload дополнительно
проверено в [stand_ui_search.test.mjs](../../tests/stand_ui_search.test.mjs),
[stand_ui_masks.test.mjs](../../tests/stand_ui_masks.test.mjs) и
[stand_ui_delete.test.mjs](../../tests/stand_ui_delete.test.mjs). Это тесты контроллера;
ручная Mac-проверка и её границы зафиксированы в [прогрессе](implementation-progress.md).


## Продолжение23октября: исправлен bootstrap после повтор056

По SRC-107 повторный INITIAL завершился FAILED доML; read-back
FAILED/SAVED/cleanupCONFIRMED, server/worker остановлены, leases освобождены,
grant отозван. Причина: повторный src в sys.path давал inventory105 вместо104.
Worker исправлен без ослабления точной сверки; регрессия RED→GREEN,
3unittest PASS,55related PASS/15SKIP и отдельные14process PASS. Независимое
review0/0/0. Новый профиль прошёл изолированную проверку сборки доML;
SDK/веса не загружались. [Результат, SHA и следующий допуск](quickstart.md#повтор056-и-исправление-запуска-worker-23октября).
055 PASS,55/57;056/057 открыты. Новый SHA требует отдельного утверждения,
active environment TEMPLATE_NOT_RUNNABLE, grant отсутствует. Третьей попытки нет.
