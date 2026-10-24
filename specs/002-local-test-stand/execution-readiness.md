# Подготовка реального запуска

2026-10-23. **055 PASS /056 PASS /057 OWNER_REVIEW_PENDING**.
По SRC-109 выполнены один INITIAL и один перерасчёт; SQL подтвердил обе записи
COMPLETED/OK/SAVED/cleanupCONFIRMED. Grant отозван, server/worker остановлены,
leases освобождены. [Результат и ограничения](quickstart.md#успешный-цикл056-23октября).
Активный environment TEMPLATE_NOT_RUNNABLE; постоянная активация не выполнена.

Сессия приёмки24октября по SRC-111 временно запущена до24.10.2026 10:35МСК;
[правила и наблюдение запуска](quickstart.md#пользовательская-приёмка-24октября).
Это отдельное окно допуска для владельца, не постоянная активация. После срока
актуальный статус определяется частным state.json, а не словом READY в документе.

## Текущее состояние

| Часть | Что подтвердить | Текущее состояние |
|---|---|---|
| Контур | Отдельная БД стенда, database/user, частный Settings/environment и право применить9 таблиц | Отдельная БД запущена на loopback54331; полная цепочка до0011 применена;После первого INITIAL SQLread-back FAILED/SAVED/cleanupCONFIRMED; повторный INITIAL также FAILED/SAVED/cleanupCONFIRMED по HTTP |
| Каталог | Конкретный frozen manifest и SHA,542 READY/674,22 shards, source mapping, совместимые profiles и read-only assets root | Индекс из утверждённого отчёта и SHA ledger привязаны;22parts/674/542 по metadata; SHA22 частей и metadata проверены; replay055 PASS70orders/37940rows |
| Модели | Локальный model_root,3 snapshot/manifest SHA и фактические файлы; MPS | Найден один owner-owned root с3 совпавшими manifest identity; привязка есть; Один реальный INITIAL с тремя моделями завершён; post-run static SHA совпали |
| Локализация | Частный localization_runtime_ref с SHA, processing snapshot и decode/crop profiles | Полностью подготовлены под текущий inventory; config/pins проверены; локализация одного фото прошла в056 |
| Код и окружение | code_inventory_ref, runtime_environment_ref, claims_ref и их SHA | Все три ref заполнены и закреплены SHA текущего кода/окружения; claims не дают разрешения запуска |
| Приватные данные | Четыре непересекающихся owner-owned root с правами700; control JSON600, собственный runtime lease | Права проверены;6654 image copies/SHA read-back,542 original input SHA совпали |
| Время | overall/http/db, stop_grace/kill_wait/cleanup_reserve и возраст resource observation | 1200/330/5с, stop5/kill5/cleanup30с, свежесть5с; пакетSRC-109 завершён; нового допуска нет |
| Память и обмен | RSS/MPS ceilings, max_wire_bytes/max_vector_bytes и согласованные ceilings | RSS/MPS6GiB, exchange40MiB/vectors1MiB; наблюдавшиеся samples одного цикла приведены в quickstart, новых лимитов нет |
| Утверждение | Отдельный grant точного profile SHA, action PHOTO_CHECK_INITIAL, конечный expires_at | ДопускSRC-109 исполнен и исчерпан, grant отозван; нового допуска нет |

Модельные pins и внутренние пределы20MiB/2359296 pixels/10 regions/1 admission
уже закреплены. Их наличие не определяет безопасные RSS/MPS и сроки выполнения.
Execution package связывает input_set/semantic_profile/code/model/runtime/claims
шестью SHA; частные абсолютные пути и DSN не добавляются в этот документ или Git.
Пароли не нужны в чате: частный environment читает существующий Settings.

## Порядок проверки

1. Выбрать частный контур, проверить структуру/права и заполнить профиль. Это
   подготовка без загрузки SDK/весов, без чтения всего корпуса и без запуска worker.
2. Сверить конкретные файлы, pins и лимиты. Применение миграции к выбранной БД —
   отдельное действие по допуску; успешные tmpfs-тесты не являются этим действием.
3. Предъявить владельцу готовый профиль по SHA и точный объём replay/ML-пробы.
4. После допуска055: model-free replay реальных frozen vectors,14 рейтингов,
   ordinal/tie/empty assignment и corpus checksum. Это parity, не оценка качества.
5. После допуска056: ограниченный UC-012/013 на Mac, RSS/MPS/deadline/cleanup,
   локальность network, read-back и штатный stop. Затем итоговое review057 и приёмка.

Команды запуска и завершения — в [quickstart](quickstart.md#запуск-и-штатное-завершение).
До этого пакет model-free готов к следующему этапу, но стенд не объявляется
эксплуатационно готовым. Следующий вход — явный допуск точного кандидата и ограниченного055/056.


## Новое частное окружение —23октября

По ответу владельца «Нужно подготовить новое окружение» создана отдельная
внешняя директория product-search-stand. Приватные пути, пароль и env в Git
не записаны. Состояние **PREPARED_NOT_ACTIVATED**; задача052 остаётся открытой.

Подготовлены Python3.12.14 с35 базовыми distributions, отдельные config/data/logs
и четыре непересекающихся root. Зависимости ограничены версиями проверенного
окружения; прежняя .venv не менялась. Новые Settings/target задают loopback8001
для приложения и54331 для БД. В момент проверки порты были свободны, они не
зарезервированы. Compose использует ранее доступный imageID с pull_policy never,
отдельный persistent named volume и лимиты БД256MiB/1CPU; это не лимиты ML-задания.
Конфигурация проверена установленной командой docker-compose config --quiet;
плагина docker compose в этом окружении нет. Контейнер/volume не создавались.

Проверены owner/mode700 директорий и600 конфигов, pip check,94 source hashes,
соответствие draft profile SHA environment и отказ STAND_NOT_READY до engine/
child. Code/model identity SHA заполнены; это не доказательство наличия весов.
Owner authorization не создан. Локальные файлы preparation-report.json и README
содержат результаты и инструкции. SDK моделей не установлены.

Чистая установка выявила runtime-зависимость httpx, прежде объявленную только
в dev. Стандартный unittest воспроизвёл отказ bootstrap; после переноса httpx
в основные зависимости проба проходит без pytest/ML и SQL/worker IO. Связанный
набор20PASS/1SQLskip; независимое review PASS0/0/0.

На Mac подтверждено16GiB физической RAM; это не измерение пика и не основание
назначить RSS/MPS ceilings. Для завершения052 ещё нужны выбранные локальные
веса/корпус и localization/processing/runtime/claims bindings, конечные согласованные
лимиты. Проверка055/056 и активация по-прежнему не выполнялись.


## Разрешённый запуск новой БД —23октября

После сообщения владельца «Разрешаю» исполнитель выполнил создание нового
выделенного PostgreSQL и миграции; разрешение не использовалось как ML-grant.
Статус окружения **DATABASE_READY_ML_BLOCKED**. Новый контейнер healthy, только
loopback54331, свой persistent volume,256MiB/1CPU/128pids; прежние БД не менялись.

До DDL проверены labels/image/port/volume, точные database/user и отсутствие
пользовательских таблиц. Выполнена штатная Alembic-цепочка0001–0011, без stamp
пропущенных предшественников. Всего42 таблицы с прежними базовыми/служебными;
из них9 stand_* — это не расширение модели стенда до42 сущностей. Их столбцы,
типы, nullable, check/FK и unique-active index сверены с frozen metadata.
Синтетическая запись прочитана и откачена; все9 таблиц остаются пустыми.
Миграционный журнал и отчёты хранятся в частном окружении.

Загрузка graph в base-only Python выявила ещё одну миграционную зависимость:
pgvector импортируется0005, но не был объявлен. Новый stdlib smoke сначала FAIL,
после pgvector>=0.4,<1 — PASS. Использован ранее наблюдённый pin0.5.0, добавился
numpy как его зависимость. Теперь37 базовых distributions; shared .venv не менялась.
2 unittest PASS в новом окружении; связанный pytest24PASS/2SQLskip, независимое
packaging review PASS0/0/0. SQL готовность отдельно проверил исполнитель.

Найден и привязан каталог3 моделей: проверены только metadata manifests и private
root, не хеши весов. По точному пути из approved unified-674 report найден индекс;
SHA индекса и ledger закреплены. Реестр хеширован потоково, не десериализован;
у22 частей проверены имена/наличие/права/размер<=40MiB. Данные индекса сообщают
674 фото/542READY/3082regions/9246vectors; тела частей не читались и это не parity.
Старые approvals не использовались. Исторические локализаторные maps неполны:
ссылка runtime_profile отсутствует на диске. Localizer/processing/runtime/claims,
ресурсные лимиты и corpus assets ещё требуют подготовки.052 остаётся открытой.

БД и volume оставлены для следующего этапа. Приложение/worker/SDK не запускались;
профиль TEMPLATE_NOT_RUNNABLE, grant отсутствует,055/056/057 не закрыты.


## Продолжение23октября: зависимости ML и размер lock-файла

Установлены SDK в отдельную частную Python3.12.14: torch2.13.0,
torchvision0.28.0, transformers4.44.2, numpy2.2.5, lang-sam0.2.1 и sam-2 1.0.
Оба VCS revision совпали с исходным manifest. OpenCLIP3.3.0 подобран resolver
вместе с остальными зависимостями; это новый закреплённый runtime, а не прежняя
среда локализатора. Всего104 distributions. Exact versions, pip reports и VCS
commits сохранены приватно. Shared .venv не менялась.

pip check и импорты SDK прошли в subprocess с запрещёнными socket connect и
HF/Transformers offline. Конструкторы моделей и inference не вызывались;
веса, MPS и численная совместимость этим не проверены. Конфигурации DINOv2 и
SigLIP используют классы, доступные в закреплённом Transformers. Private code
inventory и SHA чернового профиля обновлены после изменения реализации.
Runtime environment привязан по SHA,2bootstrap unittest в новой среде PASS.

Обнаружен воспроизводимый дефект preflight: фактический dependency lock172505
bytes превышал общий control cap64KiB. Для lock введён отдельный предел1MiB;
config/runtime_profile сохраняют64KiB, SHA/size/fingerprint checks сохранены.
TDD: допустимый lock сначала FAIL, после исправления PASS; oversized и tampered
lock отклоняются. Связанный итог32PASS/1SQLskip. Независимое read-only review:
0Critical/0Major/0Minor, отдельные2теста PASS. Ruff/check/format и diff-check PASS.

052 остаётся частичной,53/57. Прежний runtime_profile локализатора отсутствует;
нужны новый manifest под установленный inventory, processing/claims bindings,
согласованные ресурсные лимиты и corpus assets. Профиль TEMPLATE_NOT_RUNNABLE,
точный owner grant не создан.055/056/057 открыты. Установка SDK не означает
прохождение этих этапов. Приложение/worker/ML не запускались, БД не менялась.


## Продолжение23октября: полный неподписанный профиль

052 завершена как подготовка,54/57 строк tasks. [Профиль и предложение лимитов](quickstart.md#подготовленный-профиль-23октября-ожидает-допуска).
Статические checksums моделей/локализатора и все bindings проверены; веса не
десериализованы. Кандидат SHA `aabf27a11067b0d0c71323c19459e6aa4a665d6383ece13acbfb9b548037e6b7`. Authorization отсутствует,
active environment остаётся на TEMPLATE_NOT_RUNNABLE. Лимиты только предложены
по историческому bounded package;055/056/057 не исполнялись и остаются открытыми.

Изображения найдены по каноническим относительным ссылкам frozen root:
6654 файла/326.5MiB скопированы в private root, SHA read-back PASS,542 original
input SHA совпали. Исторические checkpoint locators не использованы как источник.
Metadata-prefix проверка22 частей и их streaming SHA выполнены; численные
значения frozen shards не десериализовывались в этом шаге. В начале исследования
исполнитель ошибочно читал исходные JSON-экспорты целиком для схемы; это включило
их vector fields. После замеченной ошибки использованы только metadata prefixes.
Численный replay и ML не выполнялись. Ошибка учтена без переобозначения её
metadata-only evidence.

Обнаружены и исправлены два integration дефекта: source.catalog_photo_id не
учитывался reader; legacy image paths не подходили safe file/HTTP refs.
Преобразование image refs скрыто в catalog adapter, frozen bytes/IDs/vectors
не менялись. Общий реестр отклоняет разные refs на один token. Два основных
регрессионных теста и найденная review коллизия прошли RED→GREEN.
Related47PASS/1SQLskip, повторное review после Major PASS0/0/0 с15 catalog PASS.
Прежний полный490 не повторялся и не суммируется с этими прогонами.
APoSD mini, upstream commit893a88a6fce3a80c565bf39ac65021b43a8b2990:
решение о хранении refs остаётся в адаптере, домен/API не получают файловые пути.
Проверены Ruff/format/diff-check; исходная .venv не менялась, БД не менялась.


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
