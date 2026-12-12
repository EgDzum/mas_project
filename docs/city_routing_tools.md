# Городские маршруты в ToolRegistry

Общий реестр получает `RoutingService` и доверенный `RouteEvidence` через явные параметры. Один и тот же интерфейс доступен независимо от архитектуры планировщика. Снимок `helsinki_2026_12_19` задаёт координаты, валюту, граф Valhalla 3.9.3 и версии OSM/GTFS. Старые `TransferItem` и `search_transfers` продолжают использовать исходный каталог Нижнего Новгорода. Роли, порядок вызовов и методика сравнения архитектур сохранены.

## Контракты инструментов

Режимы `walk`, `public_transport`, `car` соответствуют `pedestrian`, `multimodal`, `auto`. Для отеля координаты разрешаются по `StayItem.location_id`; для мест, ресторанов и терминалов используются их физические ID. Базовые ID не меняются. Точки `hsl_kauppatori_ferry_approach` и `hsl_suomenlinna_ferry_approach` дополнительно загружаются из `data/helsinki/routing_access.json`.

| Инструмент | Строгие аргументы | Ответ |
| --- | --- | --- |
| `get_route` | `origin_id`, `destination_id`, `mode`, `departure_datetime`, `options` | Сохранённый маршрут с ID, временем, длиной, пешей нагрузкой, пересадками и графом |
| `compare_routes` | Та же пара, время и ограничения, до 3 различных значений в `modes` | Запись с `route` или `error` для каждого режима |
| `get_route_matrix` | `origin_ids`, `destination_ids`, `mode` (`walk` или `car`) | До 8×8 ячеек времени и расстояния, `null` для недостижимых пар, `preselection_only: true` |
| `get_route_details` | `route_id` | Повторное чтение того же компактного результата из SQLite |
| `calculate_transport_fare` | От 1 до 16 различных сохранённых `route_ids` | `status`, `currency`, `total_minor`, `tickets`. Число взрослых берётся из запроса, тарифные зоны выводятся из доказательств маршрута. |

Отправление задаётся ISO 8601 со смещением и точностью до минуты. `options` принимает `null` или объект со всеми шестью ключами. Любой из шести параметров может быть `null`. Дополнительные поля, недопустимые типы, дубликаты в массивах, неверные даты и неизвестные ID отклоняются.

```json
{
  "origin_id": "station_helsinki_central",
  "destination_id": "hel_place_017",
  "mode": "walk",
  "departure_datetime": "2026-12-19T10:50+02:00",
  "options": null
}
```

Фактический результат этого вызова из живой проверки. Дробные секунды сохранены, целые минуты округлены вверх.

```json
{
  "route_id": "route_318a643fbc405a008459d2300847778edc65625aeb8318120c62f42b15cf20ba",
  "origin_id": "station_helsinki_central",
  "destination_id": "hel_place_017",
  "requested_mode": "walk",
  "actual_mode": "walk",
  "departure_datetime": "2026-12-19T10:50:00+02:00",
  "arrival_datetime": "2026-12-19T11:00:03.176000+02:00",
  "duration_seconds": 603.176,
  "duration_minutes": 11,
  "distance_meters": 846,
  "walking_distance_meters": 846,
  "walking_duration_seconds": 603.176,
  "maximum_continuous_walking_distance": 846,
  "transfers_count": 0,
  "status": "ok",
  "diagnostics": [],
  "transit_segments": [],
  "provenance": {
    "valhalla_version": "3.9.3",
    "tileset_last_modified": 1796991847,
    "osm_changeset": 14477297478,
    "osm_sha256": "0005ff57c1b99545f6044f74f9a7d41e0772d5aa9a29ee81bfbac420dbd0da69",
    "gtfs_sha256": "57b24f5ec5b6b3e9fb836274ed84aba7647ed3b76accec0f5f56c5e16d9c9e8c",
    "source": "valhalla"
  }
}
```

Ограничения и предпочтения для мультимодального запроса можно передать как `{"max_walking_distance_m":1000,"max_continuous_walking_distance_m":500,"max_walking_duration_seconds":900,"use_bus":null,"use_rail":0.9,"use_transfers":1}`. При `compare_routes` транспортные предпочтения применяются к `public_transport`; пешие ограничения проверяются для каждого результата. Если Valhalla возвращает ходьбу при мультимодальном режиме, ответ содержит `requested_mode: public_transport`, `actual_mode: walk` и `status: walk_only`. Геометрия хранится в SQLite и отсутствует в ответах общего ToolRegistry. `car` даёт время и длину поездки, причём цена такси и доступность транспорта остаются неизвестными.

Другие допустимые JSON-вызовы, по одному объекту на инструмент в порядке строк таблицы после `get_route`.

```jsonl
{"origin_id":"station_helsinki_central","destination_id":"hel_food_022","departure_datetime":"2026-12-20T08:00+02:00","modes":["walk","car","public_transport"],"options":null}
{"origin_ids":["station_helsinki_central"],"destination_ids":["hel_place_001"],"mode":"walk"}
{"route_id":"route_318a643fbc405a008459d2300847778edc65625aeb8318120c62f42b15cf20ba"}
{"route_ids":["route_a93d9eabe17e3c2588dfa68117db75a1826a9660143dc75f61ae5fc7b3d46864","route_ed2aac23fc504ff9bd51b03b238bff51f942dad301fada7d8d82e7c815c9b1d9"]}
```

Ответ `get_route_details` совпадает с `get_route`. Матрица содержит только пару идентификаторов, вложенные `cells` с `distance_m` и `duration_seconds` и происхождение снимка. Повторный расчёт окончательного маршрута требует `get_route`. Для режима `public_transport` матрица отвечает `{"error":"unsupported_operation","message":"Valhalla does not offer multimodal matrices"}` до HTTP. Реальный ответ 442 сериализуется как `{"error":"route_not_found","message":"/route: No path could be found for input","http_status":400,"error_code":442}`. При сравнении такая ошибка относится к конкретному режиму. Вызов, прерванный лимитом, записывается как `tool_limit` и завершает выполнение агента по существующему правилу `LimitExceeded`.

Сокращённые реальные ответы `compare_routes` и `get_route_matrix` на первый и второй запрос выше. Успешные результаты сравнения включают те же поля маршрута, что и `get_route`. У матрицы также есть `provenance`.

```jsonl
{"results":[{"mode":"walk","route":{"status":"unscheduled_ferry","actual_mode":"osm_ferry","distance_meters":11583,"duration_seconds":7643.756}},{"mode":"car","route":{"status":"ok","distance_meters":10963,"duration_seconds":807.37}},{"mode":"public_transport","route":{"status":"ok","distance_meters":10384,"duration_seconds":1394.109}}]}
{"status":"ok","preselection_only":true,"mode":"walk","origin_ids":["station_helsinki_central"],"destination_ids":["hel_place_001"],"cells":[[{"distance_m":197,"duration_seconds":146.0}]]}
```

В `Runtime` отдельно записываются `tools`, `routing_tools`, `valhalla_http_attempts` и `route_cache_hits`. Лимит `valhalla_http_attempts` по умолчанию 120. Статус графа и каждая попытка после временной ошибки входят в счётчик. Кеш маршрута всё равно сверяет текущий граф одним `/status`, а SQLite-чтение деталей и оценка тарифа обходятся без HTTP. `compare_routes` проходит через тот же лимит для каждого физического запроса, матрица отправляет один пакетный запрос к `/sources_to_targets` между двумя запросами статуса.

## PlanEvent и независимая проверка

У динамического `transfer` поле `reference_id` содержит `route_` и 64 hex-символа. Событие также требует `origin_id`, `destination_id`, `mode`; `quantity` равно числу взрослых. Статический `transfer` сохраняет старую схему. Пример события из контрольного фрагмента.

```json
{
  "id":"city-1", "type":"transfer", "day":1, "quantity":2,
  "label":"Saved city transfer",
  "reference_id":"route_318a643fbc405a008459d2300847778edc65625aeb8318120c62f42b15cf20ba",
  "origin_id":"station_helsinki_central", "destination_id":"hel_place_017", "mode":"walk",
  "start_at":"2026-12-19T10:50:00+02:00", "end_at":"2026-12-19T11:00:03.176000+02:00"
}
```

ID воспроизводится из нормализованного запроса, координат, города, часового пояса, точной минуты, версии нормализации и происхождения графа. SQLite хранит неизменяемый payload и SHA-256. Повторная сохранённая запись под тем же ключом возвращает исходный результат. Проверка повторно читает доверенный store, сверяет хеш, ID, координаты, режим, граф и период GTFS. `Evaluator` использует тот же `RouteEvidence`, поэтому редактирование полей плана или подстановка неизвестного ID не подтверждает маршрут.

Динамическое событие должно начинаться в сохранённый момент отправления и заканчиваться не раньше фактического прибытия. Проверяются точные направления, физическая непрерывность с предыдущим и следующим событием, пересечения времени и дневной пеший лимит. При переходе через полночь ходьба разбивается по местным датам. Если известен только суммарный пеший участок мультимодального маршрута, для каждой затронутой даты используется верхняя граница. `schedule_unverified`, неизвестное время или неизвестный тариф дают неполноту проверки, а превышенный пеший лимит даёт нарушение. `walk_only` учитывается как ходьба без транспортной платы.

## Расчёт HSL

Для каждого подтверждённого сегмента используется реальная линия и цепочка остановок из `transit_info`. Локальный HSL GTFS содержит `stops.zone_id`, `trips`, `stop_times`, `shapes` и `fare_rules`. Одна пара остановок или даже все зоны остановок ещё не доказывают зоны, через которые проходит трасса между ними. Геометрия Valhalla для общественного транспорта тоже не заменяет проверенную трассу GTFS и актуальные границы зон. Сейчас подтверждён коридор линии 19 Kauppatori–Suomenlinna с двумя точными GTFS ID и официальным требованием зоны A. Для остальных сегментов без подтверждённого покрытия возвращается `unconfirmed_segment_zones_or_times`. [Тарифные зоны HSL](https://www.hsl.fi/en/tickets-and-fares/hsl-area-and-zones) · [Открытые геоданные и GTFS](https://www.hsl.fi/en/hsl/open-data) · [Линия 19 и тариф](https://www.hsl.fi/en/travelling/visitors/suomenlinna)

В расчёт входят взрослые разовые билеты и продукты на 24/48 часов из snapshot. Срок проверяется на каждой новой посадке. Поездку можно завершить после истечения срока, если срок был действующим на посадке. Для парома и метро билет должен быть действующим до входа в платную зону. Когда её точное время отсутствует, расчёт консервативно требует активацию к началу маршрута или к высадке из предыдущего транспорта. При продолжении в том же транспортном средстве тарифная зона объединяется без новой посадки. Для AB используется срок 80 минут из тарифного каталога и общего правила HSL. На англоязычной странице Суоменлинны встречается 90 минут, эта несогласованность остаётся отмеченной. [Сроки и пересадки](https://www.hsl.fi/en/travelling/ticket-validity-and-interchanging) · [Дневные билеты](https://www.hsl.fi/en/tickets-and-fares/day-tickets/prices-of-day-tickets-in-the-hsl-area) · [Страница Суоменлинны](https://www.hsl.fi/en/travelling/visitors/suomenlinna)

Оптимизатор перебирает покрытия последовательности посадок действующими билетами, с запоминанием состояний и целыми евроцентами. Каждый купленный билет может покрыть несколько сохранённых маршрутов. Стоимость одного комплекта умножается на взрослых один раз, а в бюджете создаётся одна строка на каждую покупку. Бесконтактная оплата, fare cap, внешние ранее купленные билеты, специальные продукты и комбинации нескольких билетов для одного сегмента остаются вне этого расчёта. Автомобильный маршрут не получает вымышленную стоимость. Поле `cost` Valhalla не используется.

Фрагмент фактического ответа расчёта на 19 декабря. Один билет на взрослого действовал с 12:45 до 14:05, покрыв посадки в 13:00 и 14:00, а прибытие второго рейса после истечения срока допустимо.

```json
{
  "status":"ok", "currency":"EUR", "total_minor":660,
  "tickets":[{"fare_id":"hsl_ab_single","valid_from":"2026-12-19T12:45:00+02:00",
    "expires_at":"2026-12-19T14:05:00+02:00","adults":2,"unit_minor":330,"cost_minor":660,
    "route_ids":["route_a93d9eabe17e3c2588dfa68117db75a1826a9660143dc75f61ae5fc7b3d46864","route_ed2aac23fc504ff9bd51b03b238bff51f942dad301fada7d8d82e7c815c9b1d9"]}]
}
```

## Проверки и проблемные направления

- 19 и 20 декабря цепочка «центральный вокзал → Hotel F6 → Karl Fazer Café → Ateneum» построилась пешком на фактических точках каталогов. Длины 898, 365 и 418 м соответственно. Матрица, сравнение режимов, кеш и отдельное чтение из SQLite проверены через ToolRegistry.
- Запрос `multimodal` от `hel_place_032` до `hel_place_018` в 12:45 на обе даты вернул HTTP 400 / 442. Обратный запрос также дал 442. `/locate` привязал точку рынка примерно в 6 м к Pohjoisesplanadi. Из десяти соседних узлов OSM восемь маршрутизируются к музею с паромом, но не соединяются с исходной точкой рынка без дорожного парома. Два узла дают сухопутные маршруты 177–180 м от рынка, но дают 442 в мультимодальном запросе к музею. Известный подход к причалу нельзя подставить как молчаливую коррекцию. Связность вокруг платной зоны остаётся ограничением графа, подтверждённой сухопутной стыковки с исходной точкой рынка пока нет.
- От отдельного `hsl_kauppatori_ferry_approach` до музея построен маршрут 3 149 м, 2 211,802 с. Обратная последовательность от музея до островного подхода содержит отдельно учтённые 562 м и 397,096 с ходьбы, затем маршрут с паромом до Kauppatori 2 738 м и 2 124 с. Эти маршруты проверены на обе даты. Городской фрагмент туда и обратно с сохранёнными отправлениями дал **6,60 EUR за двоих** и одну строку оплаты в расчёте.
- Контрольный фрагмент **19 декабря** без LLM содержит две сохранённые прогулки, посещение Torikorttelit 11:05–11:50 и Old Market Hall 12:00–12:45. Независимый `validate_city_fragment` вернул `passed`, **14,89 мин ходьбы и 0 EUR**. Это проверка окон, непрерывности и цены городского фрагмента. Строгая валидность полной поездки по-прежнему зависит от наличия и полной цены проживания, межгородских билетов, бронирований и других фактов из [аудита датасета](helsinki_dataset.md).

## Команды проверки

```powershell
.\.venv\Scripts\python.exe -B scripts/test_offline.py
.\.venv\Scripts\python.exe -B -m unittest -v tests.integration_route_tools tests.integration_routing
.\.venv\Scripts\python.exe -B scripts/check_city_fragment.py --fragment infrastructure/valhalla/.local/city-fragment-check.json --store infrastructure/valhalla/.local/city-fragment-routes.sqlite
```

Живой тест сохраняет JSON и небольшой SQLite с маршрутами контрольных фрагментов в игнорируемой `.local`. Последняя команда открывает SQLite только для чтения и повторяет проверку без сети. Для паромных фрагментов замените имя JSON на `hsl-ferry-check-19.json` или `hsl-ferry-check-20.json`, SQLite тот же. Все три файла повторно проверены без сети.

Исходный offline-набор имел 173 теста и один сбой из-за `api_enabled=true` в пользовательском `configs/llm.toml`. `configs/pilot.example.toml` теперь явно использует `configs/llm.offline.toml`, сохраняя исходную проверку `false` и пользовательский файл. Итоговый результат — **179 из 179 offline-тестов**, включая шесть новых, и **9 из 9 живых тестов локальной Valhalla**, включая три новых. Платных вызовов LLM не было.

Для полного плана передайте `--plan plan.json --scenario scenario.json --store routes.sqlite`. Команда выполнит общий валидатор и вернёт его код результата. Для собственной оценки альтернатив передайте тот же независимо открытый `RouteEvidence` в `Evaluator.evaluate(..., route_evidence=evidence)`.

Следующий этап — дать одинаковый доступ к маршрутам в предусмотренных стадиях Fixed Workflow, Single Agent и Simple MAS, добавить согласованные правила передачи динамических ссылок между ролями и настроить сохранение отдельных доказательств для экспериментальных прогонов. До сравнения на полном маршруте следует подтвердить тарифные зоны других HSL коридоров и проверить связь пешеходного графа со входом в платную зону Kauppatori.
