# Прикладные контракты и границы

2026-10-21. DRAFT. Порты принадлежат search/stand_ports.py; реализации —
infrastructure. Это описание требуемых договоров, не готовые Protocol-классы.

| Порт / операция | Вход → выход | Гарантия |
|---|---|---|
| Оркестратор проверки:accept_initial | Фото/ref, контрольный ввод, command key → ID/отказ | Допуск, snapshot и запись до worker; input JPEG/PNG20MiB, decoded 2359296, без второй команды |
| Оркестратор проверки:accept_recalculation | base ID, полный Selection, key → новый ID/отказ | Подтверждённые исходные данные, неизменные зависимости, >=1 query region, без ML |
| Чтение:status/history/check/results/match/assets | Непрозрачные IDs/query → plain DTO/разрешённые bytes | Не вызывает ML/matching; только свои зависимости; current in-memory result раньше persisted history |
| Удаление | check ID → confirmed/pending/error | Общий guard, сохранение вариантов, идемпотентная очистка,204 только после подтверждения |
| History | Lookup/accept/persist/read/mark-delete/finish-delete | Short TX; key digest включает kind/base/содержимое; конфликт версий не перезаписывает чужие данные |
| Artifacts | Read/prepare/verify/publish/release | Внутренние refs, bytes/digest/profile, scopes/uses; CORPUS read-only |
| Catalog | Frozen manifest → profiles/записи/области/vectors |22 shards по 40MiB; source mapping однозначен;542 только READY; DEFERRED/NO_NAILS доступны для control |
| Execution | Принятый ID/immutable snapshot/runtime package → события/outcome/cleanup | Один active job, нет очереди ожидания; только свои процессы; отсутствие достоверного cleanup закрывает допуск |
| Localization / Embedding | RGB/profile или crops/model/profile → области/vectors | Существующие роли NailLocalizationPort/NailEmbeddingPort, без tensor/SDK в core |
| Clock / Observation | Профиль → монотонное время/достоверный сигнал | Unknown/stale не становятся OK; пределы не повышаются |

Worker — host сценария расчёта, а не владелец продуктовых правил. Он читает
каталог/фото через порты, получает representations для всех трёх моделей,
затем численное ядро строит 14 полных рейтингов. Для recalc локализация,
декодирование новых кропов и кодирование не вызываются.

Composition root в main/worker соединяет зависимости. Core не импортирует
FastAPI, SQLAlchemy, pathlib, subprocess или PyTorch и не получает HTTP response,
ORM-row, tensor, PID handle или абсолютный путь от клиента. Строки refs —
непрозрачные идентичности, разрешаемые адаптером, не инструкции файловой системе.
Существующие порты расширяются только после contract tests, не по похожему имени.
