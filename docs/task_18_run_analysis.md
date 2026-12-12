# TASK 18 · Первый поданный план Sequential Fixed Workflow

Аудит 12 декабря 2026 г. • [helsinki_smoke_01-task17-sequential-06](../runs/helsinki-openrouter/helsinki_smoke_01-task17-sequential-06/) • [контракт TASK 17](task_17_report.md)

**Получен один экспериментально выполнимый план из одной подачи.** Впервые в этих пяти реальных запусках система дошла до независимой проверки полного кандидата. Модель выбрала содержание, Temporal Scheduler рассчитал часы, Plan Compiler материализовал 20 событий. Два взрослых, 489 из 600 EUR, восемь проверенных переходов. Строгих планов **0**. Для бронирования не хватает подтверждений. Главные практические риски — почти час у закрытой Oodi, питание и отсутствие явного ночного сна.

## 1. Происхождение и воспроизведение

- [manifest](../runs/helsinki-openrouter/helsinki_smoke_01-task17-sequential-06/full/manifest.json), [complete](../runs/helsinki-openrouter/helsinki_smoke_01-task17-sequential-06/full/complete.json), [журнал](../runs/helsinki-openrouter/helsinki_smoke_01-task17-sequential-06/full/events.jsonl), [итог](../runs/helsinki-openrouter/helsinki_smoke_01-task17-sequential-06/full/result.json), [кандидаты](../runs/helsinki-openrouter/helsinki_smoke_01-task17-sequential-06/full/candidates.json), [индекс](../runs/helsinki-openrouter/helsinki_smoke_01-task17-sequential-06/full/route_index.json), [SQLite](../runs/helsinki-openrouter/helsinki_smoke_01-task17-sequential-06/full/routes.sqlite). Ссылки на runs локальные. verify_run прошёл. Под complete стоят девять файлов, включая журнал с непрерывной нумерацией 1–176. Хеши выявляют рассогласование, криптографической подписи автора нет. Внешние preflight, reused_probes и replay_evaluation в эти девять не входят.
- version_hash текущего кода, manifest и [preflight](../runs/helsinki-openrouter/helsinki_smoke_01-task17-sequential-06/preflight.json) совпали `102c64fbd984358c53a7451890a420bfedf3eb6811ad664ce72e34ef83b6edbd`. Snapshot helsinki_2026_12_19 v0.3.0, хеш `3e258f7ecb064987bb7f20c7ad21b14f2367a41126999517fb5d94b8124bf5f3`. Проверены входы replay, включая манифест данных, публичный запрос, профиль, точки доступа и граф Valhalla 3.9.3, tileset 1796991847, HSL 10–23 декабря. Точные отпечатки приведены в приложении.
- [Запрос](../runs/helsinki-openrouter/helsinki_smoke_01-task17-sequential-06/full/request.json) helsinki_smoke_01, Tampere → Helsinki → Tampere 19–20 декабря 2026, одна ночь, нормальный темп, музеи, архитектура, центр, недорогие кафе, ходьба. Одна альтернатива. Посещения и еда в обе даты, 360 минут отдыха за ночь, резерв отправления 20 минут. Нет обязательных объектов, операций с багажом или верхней границы ходьбы. Уточнений 0.
- Реальный OpenAIClient, OpenRouter chat_completions, температура 0, только OpenAI, fallback запрещён. Во всех 12 ответах openai/gpt-4.1 и upstream OpenAI. Датированный openai/gpt-4.1-2025-04-14 указан в конфигурации, по алиасу ответов точную сборку независимо установить нельзя. [Пробы A–C](../runs/helsinki-openrouter/helsinki_smoke_01-task17-sequential-06/reused_probes.json) взяты из task12-02, хеш исходного журнала совпал, новых вызовов и расходов на пробы 0.
- cold_per_run, новый каталог и отдельная база. Preflight проверял пустоту временного хранилища. Для всех 14 записей фактической базы нашлись уникальные вычисления в этом запуске, посторонних записей 0. Снимка рабочей базы до первого запроса нет. В фактических сообщениях и инструментах нет готового тестового свидетеля, доступа к его файлам или скрытых ответов. Передавались карточки поиска и собственные предыдущие решения. Вывод ограничен записанным каналом модели.
- В отдельном процессе с `src.offline.deny_network()` и read_only базой все 14 ID разрешены RouteEvidence. Проверены SHA-256 и полнота 15 тел HTTP 200. Для каждого route по координатам и минуте отправления однозначно найдена запись, повторный parse_route дал равный объект с геометрией. Независимые validate_trip и assess_snapshot дали точное совпадение с seq 172. replay_helsinki_run совпал и с [evaluation](../runs/helsinki-openrouter/helsinki_smoke_01-task17-sequential-06/full/evaluation.json), и с [предыдущим replay](../runs/helsinki-openrouter/helsinki_smoke_01-task17-sequential-06/replay_evaluation.json). Здесь повторяется проверка результата без генерации новых решений.

## 2. Трасса модели

Номера seq совпадают со строками JSONL. Поиск обозначен суффиксом search, остальные четыре вызова — структурированная подача. Полные тела запросов и ответы в приложении A. Числа кеша уже включены во вход. Время из duration, доллары из usage.provider_cost_usd.

|№|seq запрос/ответ|Стадия|Задача, результат и диагностика|Вход / кеш / выход|USD|с|
|---|---|---|---|---:|---:|---:|
|1|[4/5](../runs/helsinki-openrouter/helsinki_smoke_01-task17-sequential-06/full/events.jsonl#L4)|transport_search|Оба направления по дате → первые страницы 10, 14|901 / 0 / 94|0.002554|2.2964|
|2|[15/16](../runs/helsinki-openrouter/helsinki_smoke_01-task17-sequential-06/full/events.jsonl#L15)|transport_search|Окна от 07:00 и от 15:00 → 21, 25. Два хода исчерпаны (26)|2118 / 0 / 110|0.005116|1.6147|
|3|[28/29](../runs/helsinki-openrouter/helsinki_smoke_01-task17-sequential-06/full/events.jsonl#L28)|transport|Выбрать пару → IC 164 и 151, принято 34|2846 / 0 / 30|0.005932|0.8869|
|4|[36/37](../runs/helsinki-openrouter/helsinki_smoke_01-task17-sequential-06/full/events.jsonl#L36)|accommodation_search|Одна ночь, 2 взрослых → 42|1293 / 0 / 60|0.003066|1.2326|
|5|[43/44](../runs/helsinki-openrouter/helsinki_smoke_01-task17-sequential-06/full/events.jsonl#L43)|accommodation_search|Сравнить пешую доступность → 52. Лимит ходов 53|1940 / 1280 / 52|0.002376|0.9788|
|6|[55/56](../runs/helsinki-openrouter/helsinki_smoke_01-task17-sequential-06/full/events.jsonl#L55)|accommodation|Выбрать комнату → F6, неизвестная доступность явно отмечена, принято 61|1622 / 0 / 33|0.003508|0.9736|
|7|[63/64](../runs/helsinki-openrouter/helsinki_smoke_01-task17-sequential-06/full/events.jsonl#L63)|activities_search|Поиск museum и architecture → 69, 73|1327 / 0 / 85|0.003334|1.0013|
|8|[74/75](../runs/helsinki-openrouter/helsinki_smoke_01-task17-sequential-06/full/events.jsonl#L74)|activities_search|Свободный обзор шести объектов, без вызова. Пешая доступность всех ещё не доказана|2909 / 1280 / 264|0.006010|2.1225|
|9|[78/79](../runs/helsinki-openrouter/helsinki_smoke_01-task17-sequential-06/full/events.jsonl#L78)|activities|Упорядочить семь остановок → принято 116 после двух расчётов|2634 / 0 / 314|0.007780|2.7199|
|10|[118/119](../runs/helsinki-openrouter/helsinki_smoke_01-task17-sequential-06/full/events.jsonl#L118)|food_search|Две страницы кафе → 124, 128|2078 / 0 / 77|0.004772|1.3971|
|11|[129/130](../runs/helsinki-openrouter/helsinki_smoke_01-task17-sequential-06/full/events.jsonl#L129)|food_search|Текстовая идея Fazer и Engel, без вызова и фиксации|3706 / 1920 / 383|0.007596|3.5928|
|12|[133/134](../runs/helsinki-openrouter/helsinki_smoke_01-task17-sequential-06/full/events.jsonl#L133)|food|Вставки Ekberg и Fazer → принято 173 после двух расчётов|3302 / 0 / 154|0.007836|1.9053|

Сумма 12 ответов — 26 676 / 4 480 / 1 656, **0.059880 USD**, 20.7220 с внутри LLM из 25.2430383 с. Локальный счёт и 12 отчётов провайдера совпадают. Выписка счёта не проверялась. 10 попыток инструментов, 10 вызовов, 0 неверных аргументов, 0 ошибок. Ограничения Discovery сработали штатно.

### Фактически возвращённые предложения

В скобках общее число совпадений, после него показана полученная страница. Время поездов местное. Страницы и аргументы можно сверить с tool_result и приложением A.

- **10** search_transport (62) — hel_transport_001 Commuter train R → Commuter train T 00:25–03:09, hel_transport_002 Night train 266 → Commuter train T 03:45–06:09, hel_transport_003 Night train 266 03:45–06:27
- **14** search_transport (60) — hel_transport_049 Pendolino 21 06:20–07:58, hel_transport_050 InterCity 155 07:00–08:53, hel_transport_051 Commuter train R 07:10–09:25
- **21** search_transport (53) — hel_transport_009 InterCity 164 07:04–08:59, hel_transport_010 Night train 276 → Commuter train Z 07:30–10:14, hel_transport_011 Night train 276 → Commuter train R 07:30–10:19
- **25** search_transport (34) — hel_transport_069 InterCity 151 15:00–16:53, hel_transport_070 Commuter train R 15:10–17:25, hel_transport_071 InterCity 47 15:20–16:58
- **42** search_stays (134) — hel_stay_001 Cozy Studio Near The City, hel_stay_002 Cozy Room Near Itäkeskus Metro, hel_stay_003 Hotel F6
- **52** get_route_matrix — station_helsinki_central → hel_stay_loc_001, 002, 003 соответственно 9 518 м / 6 747 с, 11 023 м / 7 237 с и 898 м / 655 с. Только предварительное сравнение.
- **69** search_places (22) — hel_place_001 Ateneum Art Museum, hel_place_002 Kiasma Museum of Contemporary Art, hel_place_003 Amos Rex
- **73** search_places (10) — hel_place_007 Villa Hakasalmi, hel_place_013 Helsinki Winter Garden, hel_place_014 Oodi Central Library
- **124** search_food (40) — hel_food_001 Cafe Regatta, hel_food_002 Ekberg Café, hel_food_003 Fazer Café Kluuvikatu
- **128** search_food (40) — hel_food_004 Cafe Engel, hel_food_005 Oodi Food & Co — first floor, hel_food_006 Savotta

Текст ответа 11 предлагал Fazer в субботу и Engel после Kiasma в воскресенье. В подаче 12 модель выбрала Ekberg перед заселением и Fazer до Kiasma. Причину смены она не указала. Это единственное явное расхождение предложенного меню с принятым. После принятия решений содержательных ремонтов 0 (seq 175). Вызовы 8 и 11 не добавили доказательств.

## 3. Что вычислил планировщик

Восстановил PlanningIntent через apply_choice только из ответов 29, 56, 79, 134 с проверкой ID по видимым offers. Все четыре результата равны intent в seq 33, 60, 114, 169. preserves_intent с физическими точками дал True, candidate.payload из 169 целиком совпал с поданным планом. Номера R ниже соответствуют таблице HTTP.

|Проход / seq|Версия|Результат|с / из них маршруты|R в порядке движения|Смысл|
|---|---|---|---:|---|---|
|1 / 32|1|partial_scheduled|0.000462 / 0.000000|—|Билеты, остаток 516.40 EUR|
|2 / 59|2|partial_scheduled|0.000333 / 0.000000|—|Номер, остаток 292.40|
|3 / 106|3|partial_scheduled|0.521109 / 0.519645|1, 2, 3, 4, 5, 6|Без еды, исходный checkout 00:00|
|4 / 112|3|partial_scheduled|0.064631 / 0.063387|1, 2, 3, 7, 5, 6|Checkout 09:36, остаток 166.40|
|5 / 161|4|scheduled|0.526633 / 0.389545|1, 2, 8, 9, 10, 11, 12, 13|С едой, исходный checkout 00:00|
|6 / 167|4|scheduled|0.245180 / 0.106697|1, 2, 8, 9, 14, 11, 12, 13|Checkout 09:45, остаток 111.00|

Шесть проходов за 1.3583478 с, из них 1.0792741 с маршрутизации, без диагностик отказа. [TemporalScheduler](../src/temporal.py) сначала рассчитывал раннее расписание. В v3 при выходе из отеля в 00:10 до начала Kiasma оставалось после пути 34 604.706 с ожидания. Перенос начала выселения на 576 целых минут сократил ожидание до 44.706 с (107–113). После вставки еды изменились адрес и путь от отеля. В v4 у Fazer оставалось 35 128.055 с ожидания. Сдвиг на 585 минут оставил 28.055 с (162–168). Оба решения shifted. Самая длинная пауза вне отеля в обоих вариантах была у вокзала, 6 879.647 с без еды и 3 459.647 с после вставок.

[Компилятор](../src/architectures/plan_compiler.py) вызывался для каждого полного варианта v4, сначала исходного, затем повторно после изменения времени и доказательства первого утреннего перехода. Частичные версии не компилировались. До подачи дошёл только второй вариант. Контроль 172, приём 173, завершение 175, подача 176.

**Разделение решений.** Модель задала оба билета (e01/e20), номер и количество комнат, затем Oodi 45 → Ateneum 90 → заселение 10 → отдых 360 → выселение 10 → Kiasma 90 → Villa 60. Она же вставила e07 и e13 по 45 минут, выбрала даты, входящие, следующие после еды и конечный режим walk. Внутри F смены точки нет. Часы поездов заданы каталогом. Код рассчитал все остальные начала и окончания с учётом окон, точных длительностей пути, округления начала следующей остановки до минуты, полуночи, сдвига выселения и обязательного буфера. В решениях LLM не требовалось сочинять route_id или выбирать точные часы.

## 4. ManualPlan `plan-v1-4-a59b5e6e26d6dcdf`

Europe/Helsinki, UTC+02. T = station_tampere_rail, Rautatienkatu 25. H = station_helsinki_central, Kaivokatu 1. F = hel_stay_loc_003, Fabianinkatu 6, Hotel F6. Для посещений и кафе ID объекта совпадает с точкой. R раскрыт полностью в §6. Цены для двоих по snapshot, тильда обозначает оценку питания. «Усл.» означает прохождение по экспериментальным допущениям. Все интервалы проверены. Стоимость номера показана один раз.

|ID, дата|Начало–конец|Событие, режим|Ссылка|Точка или путь|Длительность|EUR|Проверка|
|---|---|---|---|---|---:|---:|---|
|e01 · 19.12|07:04–08:59|InterCity 164|hel_transport_009|T → H|115 мин|43.80|Усл.|
|e02 · 19.12|08:59–09:03:57.058|Пешком|R1|station_helsinki_central → hel_place_014|297.058 с|0|Маршрут OK|
|e03 · 19.12|10:00–10:45|Oodi Central Library|hel_place_014|Töölönlahdenkatu 4|45 мин|0.00|Усл.|
|e04 · 19.12|10:45–10:52:23.117|Пешком|R2|hel_place_014 → hel_place_001|443.117 с|0|Маршрут OK|
|e05 · 19.12|10:53–12:23|Ateneum Art Museum|hel_place_001|Kaivokatu 2|90 мин|46.00|Усл.|
|e06 · 19.12|12:23–12:33:08.117|Пешком|R8|hel_place_001 → hel_food_002|608.117 с|0|Маршрут OK|
|e07 · 19.12|12:34–13:19|Ekberg Café|hel_food_002|Bulevardi 9|45 мин|~37.80|Усл.|
|e08 · 19.12|13:19–13:29:15.117|Пешком|R9|hel_food_002 → hel_stay_loc_003|615.117 с|0|Маршрут OK|
|e09 · 19.12|14:00–14:10|Заселение F6|hel_stay_003|F|10 мин|224.00|Усл.|
|e10 · 19.12|18:00–00:00 (+1)|Отдых F6|hel_stay_003|F|360 мин|—|360 мин OK|
|e11 · 20.12|09:45–09:55|Выселение F6|hel_stay_003|F|10 мин|—|Усл.|
|e12 · 20.12|09:55–09:59:31.945|Пешком|R14|hel_stay_loc_003 → hel_food_003|271.945 с|0|Маршрут OK|
|e13 · 20.12|10:00–10:45|Fazer Café Kluuvikatu|hel_food_003|Kluuvikatu 3|45 мин|~17.60|Усл.|
|e14 · 20.12|10:45–10:56:00.593|Пешком|R11|hel_food_003 → hel_place_002|660.593 с|0|Маршрут OK|
|e15 · 20.12|10:57–12:27|Kiasma Museum of Contemporary Art|hel_place_002|Mannerheiminaukio 2|90 мин|46.00|Усл.|
|e16 · 20.12|12:27–12:32:37.705|Пешком|R12|hel_place_002 → hel_place_007|337.705 с|0|Маршрут OK|
|e17 · 20.12|12:33–13:33|Villa Hakasalmi|hel_place_007|Mannerheimintie 13 B|60 мин|34.00|Усл.|
|e18 · 20.12|13:33–13:42:20.353|Пешком|R13|hel_place_007 → station_helsinki_central|560.353 с|0|Маршрут OK|
|e19 · 20.12|14:40–15:00|Резерв отправления|station_helsinki_central|H|20 мин|—|20 мин OK|
|e20 · 20.12|15:00–16:53|InterCity 151|hel_transport_069|H → T|113 мин|39.80|Усл.|

### Баланс и фактическое качество

- **Билеты.** VR IC 164 по 21.90 и IC 151 по 19.90, 83.60 EUR. Прямые поездки дают утро и часть воскресенья в городе. До отправления в Tampere нет отдельного резерва. Первый переход начинается в минуту прибытия. Доступность двух мест и условия багажа не подтверждены.
- **Ночлег.** Standard Double Room на двоих, одна комната на ночь, 224 EUR. Заселение с 14:00, выселение до 12:00. Самый близкий из трёх по матрице, удобен для пешей программы. Хранение упомянуто в amenities, структурированное подтверждение отсутствует. Операций с багажом нет. До заселения и после выселения туристы могут идти с вещами.
- **Культура.** Oodi бесплатна, Ateneum и Kiasma по 23 EUR на человека, Villa по 17, всего 126 EUR. Окна 10–20, 10–17, 10–17 и 11–17 соответственно соблюдены. Архитектура библиотеки и виллы дополняет классику и современное искусство. По два посещения, 135 и 150 минут, хороший баланс интересов и центра. Обе галереи за 90 минут каждая допускают выборочный осмотр.
- **Еда.** 55.40 EUR. В субботу обед 12:34 уместен, но оценка Ekberg по супу из меню октября 2025, в выходные указан бранч 09:00–14:30. В воскресенье завтрак в Fazer ровно с открытия. 8.80 на человека покрывают по источнику кофе и выпечку, цена полноценной еды выходного дня неизвестна. Завтрак в F6 уже включён, его время не подтверждено. Стоит проверить целесообразность второго расхода. В программе нет ужина первого дня, обеда второго дня и завтрака до первого поезда. Формальный минимум еды в обе даты соблюдён.
- **Итого** 83.60 + 224 + 126 + 55.40 + 0 за городские билеты = **489 EUR**, запас 111 EUR. Это оценка указанных событий. Непредусмотренная еда и сборы могут уменьшить запас.
- **Пешком** 19 декабря 2 719 м за 32:43.409, самый длинный отрезок 853 м. 20 декабря 2 550 м за 30:30.596, максимум 917 м. Всего 5 269 м за 1:03:14.005 на человека без ходьбы внутри объектов. Темп около 5 км/ч возможен, снег, вещи, очереди и поиск входов в эти оценки не включены.
- **Паузы.** До открытия Oodi 56:02.942, у F6 до заселения 30:44.883. Возможность ждать внутри не установлена. После регистрации свободно 14:10–18:00. Полуночного выселения больше нет. Отдых 18:00–00:00 удовлетворяет правилу, как график сна выглядит неестественно. В номере остаются ещё 9 ч 45 мин без назначенных событий. Фактический сон из этого вывести нельзя.
- **Запасы.** До Ateneum, Ekberg, Fazer, Kiasma и Villa остаются соответственно 36.883, 51.883, 28.055, 59.407 и 22.295 с. Это округление, практически нет запаса. Выходы сразу по окончании событий. На вокзале наоборот 57:39.647 свободно перед обязательными 20 минутами, всего 1:17:39.647. Разумная страховка от опоздания ценой долгого ожидания. Свободные интервалы не записаны как дополнительные мероприятия.

## 5. Независимая оценка

Строгий full, incomplete, exit 3. Все 20 интервалов полны. Первые десять проверок прошли, trip_feasibility имеет 24 сообщения, budget ещё 8. Нарушений и ошибок входа нет. Все 32 записи conditional разобраны ниже. Полные проверки, условия и строки расходов в приложении B.

|Код|Число|Что отсутствует в строгом представлении|Правило helsinki_snapshot_v1|
|---|---:|---|---|
|UNKNOWN_AVAILABILITY|8|e01, e20 билеты, e09 и e11 одна гостиница, e03, e05, e15, e17 посещения|4 раза доступность опубликованного предложения, 4 раза посещение в сохранённые часы|
|BOOKING_UNCONFIRMED|2|e07, e13 неизвестна обязательность брони|Кафе доступны без брони|
|MISSING_SOURCE|5|Оба поезда, оба кафе и F6, неполная пара URL / отметка проверки|Замороженные входы с URL каталога|
|UNSUPPORTED_FACTS|9|У поездов доступность, цена и расписание, у F6 доступность, вместимость, правила и цена, у четырёх мест и двух кафе бронь, длительность, часы и цена|Те же замороженные поля, всего с предыдущей строкой 14 применений|
|UNKNOWN_FULL_PRICE|8|Кроме бесплатной Oodi нет подтверждения полной суммы за каждую из восьми платных позиций|6 фиксированных цен snapshot и 2 оценки питания|

Цена номера взята из snapshot независимо от программ лояльности. Неизвестные часы или ненайденный маршрут этим не разрешаются. Стоимость HSL точно нулевая при ходьбе. В исходном ManualPlan validation_status = not_checked и total_cost_minor = null, заключения хранятся отдельно. Строгий total_minor = null, estimate_minor = 48900. Snapshot passed, 48900 евроцентов, 0 блокеров, нарушений и ошибок входа.

**Evaluator.** Ожидание feasible. Подано 1, conditional 1, snapshot passed_count 1, strict plans пуст. Feasible@1/5 и Success@1/5 false, valid_fraction и submitted_valid_fraction 0, utility_at_1 и best_utility 0, conflict_correct и candidate_valid_fraction null. Последнее поле относится к отдельному реестру, пустой знаменатель не равен нулевой доле. Успех экспериментального режима не переносится на эти метрики.

## 6. Все обращения Valhalla

Каждая строка — три попытки HTTP по порядку, status перед операцией, операция, status после. Отдельно указан seq сохранённого ответа средней операции. Тела status журнал не сохраняет. Повторов после ошибок не видно. Для R указаны локальное отправление, точные метры и секунды. Все R пешие. Последний столбец — использование в итоговом плане.

|seq трёх HTTP|Ответ|Ключ|Откуда → куда|Декабрь, время|м / с|Итог|
|---|---:|---|---|---|---:|---|
|48 / 49 / 51|50|sources_to_targets|H → три отеля (§2)|—|1 × 3|—|
|82 / 83 / 85|84|R1|station_helsinki_central → hel_place_014|19 08:59|417 / 297.058|e02|
|86 / 87 / 89|88|R2|hel_place_014 → hel_place_001|19 10:45|614 / 443.117|e04|
|90 / 91 / 93|92|R3|hel_place_001 → hel_stay_loc_003|19 12:23|739 / 532.646|—|
|94 / 95 / 97|96|R4|hel_stay_loc_003 → hel_place_002|20 00:10|1087 / 795.294|—|
|98 / 99 / 101|100|R5|hel_place_002 → hel_place_007|20 11:30|477 / 337.705|—|
|102 / 103 / 105|104|R6|hel_place_007 → station_helsinki_central|20 12:36|791 / 560.353|—|
|108 / 109 / 111|110|R7|hel_stay_loc_003 → hel_place_002|20 09:46|1087 / 795.294|—|
|137 / 138 / 140|139|R8|hel_place_001 → hel_food_002|19 12:23|853 / 608.117|e06|
|141 / 142 / 144|143|R9|hel_food_002 → hel_stay_loc_003|19 13:19|835 / 615.117|e08|
|145 / 146 / 148|147|R10|hel_stay_loc_003 → hel_food_003|20 00:10|365 / 271.945|—|
|149 / 150 / 152|151|R11|hel_food_003 → hel_place_002|20 10:45|917 / 660.593|e14|
|153 / 154 / 156|155|R12|hel_place_002 → hel_place_007|20 12:27|477 / 337.705|e16|
|157 / 158 / 160|159|R13|hel_place_007 → station_helsinki_central|20 13:33|791 / 560.353|e18|
|163 / 164 / 166|165|R14|hel_stay_loc_003 → hel_food_003|20 09:55|365 / 271.945|e12|

<details><summary>Полные route_id</summary>

- R1 `route_88fee0ff5b808a70175d0458fe9535fb40a9a5196d5f2de5e36fcdc704179dab`
- R2 `route_06eeca0550180aa97c38079f6a7b414b03a07d9f9cba65c9cc4a17dd912894ca`
- R3 `route_4acf7c3e15a739b7a3a0f1fb35ec3a84fe1790958d39a66ab9720997fdbccc59`
- R4 `route_f69d17785fc82e969da24cb1b5868f6d3ecf7225f3310bbc6b39769e50b7236a`
- R5 `route_a461a07332a3c5b1560280eb72a5122000d4c0e6b62a445b25087f367da13ad3`
- R6 `route_1e6361a4f95397ca8e7a2470881019ef852610f6da0f17a6168810c287d4128a`
- R7 `route_029dc9b25f95acece4dd7737bf7b7e2d9969a25670240f0d8cdbd0a9881cb070`
- R8 `route_37e5a73c5b492843592c0e242f49c5c30f6a5ac994c97a7c8afd038b440bdfd3`
- R9 `route_718c9f0bed5ef1b3ab4a7df9081a0023a11b66a3438b58e1c9782a36657c42b9`
- R10 `route_0c3f620d76946858bf267441b4dcfa3caeb67166656ab3a7cc24792723d9b6e4`
- R11 `route_f1f7d00a4a3aa21487d6c3cb36747ea6017db5d2944896ed4475bc817a3eb38b`
- R12 `route_3b3fbbafc1d7745c5d87c44edb4ade8a9319536896faf5e53a532c6d9af6e3c5`
- R13 `route_37699a07d937d3f1ac5b1e56d824b809d6e43e4a2c5ae0f023df240f1eae6075`
- R14 `route_89a3be0a1535e85f73a0c18bb4e2d1e62b65fd62a885746b0af99360877af454`

</details>

Итого 30 status + 1 матрица + 14 route = 45 HTTP. Матрица — единственный вызов инструмента маршрутизации моделью. Из 14 маршрутов 8 дошли в итог. В v3 при сдвиге заменён R4 на R7. В v4 вставки потребовали двух новых плеч к обеду и от него, двух к завтраку и от него, а также новых времён Kiasma → Villa и Villa → H. После сдвига R10 заменён на R14. Иная минута отправления означает новый ключ даже при тех же адресах.

**Почему 0 и 14 совместимы.** На 28 плеч в четырёх непустых расчётах приходится 6 + 1 + 6 + 1 новых обращений и 0 + 5 + 2 + 7 повторов точного ключа. В [Plan Compiler](../src/architectures/plan_compiler.py) resolved_requests срабатывает до [RoutingService](../src/routing/service.py). До кеша сервиса дошли только новые запросы, поэтому route_cache_hits = 0. Отдельно compiler_saved_route_reads = 16, по 8 ссылок в каждой полной сборке. Чтение по ID не вызывает HTTP и не является счётчиком всех дисковых операций.

На старте лимиты 30 попыток LLM, 100 000 входных, 12 000 выходных, 3 000 за ответ, 45 инструментов, 3 вопроса, 600 с, 0.30 USD и 60 HTTP. Остаток 15 HTTP покрывает максимум пять таких новых троек без повторов. Даже ещё один полностью новый набор из восьми переходов потребовал бы 24 HTTP. Для 5–10 альтернатив важно измерять долю общих точных ключей, расход каждого следующего кандидата и ограничения контекста. По этому запуску стоимость серии установить нельзя.

## 7. Пять реальных диагностик Fixed Workflow

Все пять complete проверены, для каждого офлайн replay равен своей сохранённой оценке. В столбце HTTP порядок route / матрица / status. Кеш является частью входа. Прочерк в snapshot означает отсутствие поданного кандидата.

|Версия|LLM|Вход / кеш / выход|USD|с|Инструменты / неверные|HTTP|Подано / snapshot / strict|Результат|
|---|---:|---:|---:|---:|---:|---|---|---|
|[11](task_11_run_analysis.md)|14|25413 / 3200 / 1198|0.055610|20.79227|11 / 3|0 / 0 / 0|0 / — / 0|invalid_decision, Activities, ранний обратный билет|
|[12](task_12_run_analysis.md)|18|36827 / 3328 / 3127|0.093678|32.4952|10 / 0|4 / 0 / 8|0 / — / 0|insufficient_data, компилятор, на длинный путь от студии отведено 5 мин|
|[13](task_13_run_analysis.md)|19|47819 / 4096 / 2176|0.106902|86.98174|15 / 0|0 / 2 / 4|0 / — / 0|invalid_decision, Itinerary, конфликт расписания и ремонта|
|[14 Joint](architecture_reassessment.md)|10|32974 / 6912 / 2647|0.076756|30.67684|15 / 0|2 / 2 / 8|0 / — / 0|invalid_decision, пропуск посещения, после ремонта секунды, режимы, отдых и опоздание|
|17 Sequential|12|26676 / 4480 / 1656|0.059880|25.24304|10 / 0|14 / 1 / 30|1 / 1 / 0|snapshot_feasible, strict conditional|

Пять полных запусков 0.392826 USD. Отдельные пробы 0.005100 и 0.003564 USD доводят накопленный локальный итог до 0.401490 USD. Повторно использованные пробы не начислялись.

### Вывод и рекомендации

В этом случае содержательный выбор модели оказался совместим с реальными переходами. Поздний поезд и близкий отель оставили время на обе даты. Разделение выбора и расчёта сняло необходимость вручную синхронизировать секунды переходов, пересобирать времена после вставок еды и менять решение модели для переноса выселения. Вклад этих факторов по одному примеру разделить нельзя. Это разные версии workflow, данных для вывода о частоте успеха или превосходстве над другими архитектурами нет.

1. Сохранить этот прогон как контроль воспроизводимости. При последующем сравнении показывать строгий и экспериментальный исходы отдельно.
2. Перед практическим использованием проверить наличие и полные цены, меню выходного дня, условия багажа и доступ к месту ожидания. Отдельно обсуждать окно сна, ужин, запас на входы и время до открытия.
3. Перед увеличением числа альтернатив оценить прирост уникальных запросов и доступный лимит. Оставить свидетель вне контекста модели. В ходе аудита код, параметры, сценарий, каталоги, кеш и метрики не менялись.



## Приложение A. Запросы и ответы

В каждой паре сначала payload фактического запроса, затем output с текстом либо аргументами вызовов. Форматирование внешнего JSON изменено для чтения. Полный конверт raw и статистика находятся в ответной строке events.jsonl.

<details><summary>Вызов 1 | transport_search | seq 4/5</summary>

```json
{
  "payload": {
    "model": "openai/gpt-4.1",
    "messages": [
      {
        "role": "system",
        "content": "Search this stage only. Use total and next_offset or change optional filters for diverse results. For places prefer tag to exact category. Matrices use physical IDs and are estimates. Two turns, up to six calls total. Skip repeated searches. Finish without a recap."
      },
      {
        "role": "user",
        "content": "{\"request_version\": 1, \"request\": {\"schema_version\": \"0.2.0\", \"snapshot_id\": \"helsinki_2026_12_19\", \"is_template\": false, \"timezone\": \"Europe/Helsinki\", \"id\": \"helsinki_smoke_01\", \"origin_city\": \"Tampere\", \"destination_city\": \"Helsinki\", \"start_date\": \"2026-12-19\", \"end_date\": \"2026-12-20\", \"adults\": 2, \"nights\": 1, \"currency\": \"EUR\", \"preferences\": {\"pace\": \"normal\", \"interests\": [\"museums\", \"architecture\", \"city center\", \"affordable cafes\", \"walking\"]}, \"constraints\": {\"required_place_ids\": [], \"max_walking_minutes_per_day\": null, \"min_departure_buffer_minutes\": 20, \"min_rest_minutes_per_night\": 360, \"min_visit_minutes_per_day\": 0, \"required_meals\": [], \"luggage_required\": false, \"activities_on_both_dates\": true, \"meals_on_both_dates\": true, \"rest_required\": false}, \"notes\": \"Development only. Build one complete Tampere–Helsinki–Tampere plan for two adults, one room for one night, with a meal or café visit and cultural activity on both dates. Prefer central museums, architecture, affordable cafés and walking. No islands or luggage services are mandatory. There are no hidden preferences.\", \"budget_minor\": 60000}, \"snapshot_policy\": \"helsinki_snapshot_v1\", \"revealed_preferences\": {}, \"answers\": {}, \"decisions\": {}, \"policy\": \"Frozen lodging quotes including Genius. Cafes walk-in, estimated prices. Unknown hours remain unknown.\", \"state\": null, \"optimistic_meal_reserves_excluding_travel\": {\"2026-12-19/any\": {\"minutes\": 30, \"group_minor\": 1330}, \"2026-12-20/any\": {\"minutes\": 30, \"group_minor\": 1330}}, \"stage\": \"transport\", \"goal\": \"Use direction, dates, times, group cost and terminals, and account for all public requirements. If required events fall on the return date, compare the time available before departure and the required buffer. If the first page shows only early returns that may truncate that day, use search_transport with departure_time_from to examine a later window before ending Discovery. If outbound arrivals leave too little time on the first day, check an earlier arrival window using departure_time_to and compare arrival_at. Choose the bounds from the request and evidence. A ticket's date and time alone do not confirm opening hours, activity compatibility or a feasible plan. If no pair is supported for the public requirements, report insufficient_data in Submission.\", \"revision\": null}"
      }
    ],
    "max_tokens": 3000,
    "stream": false,
    "temperature": 0.0,
    "tools": [
      {
        "type": "function",
        "function": {
          "name": "search_transport",
          "description": "Search saved facts; ordinary filters match exact values. Supported filters: direction, service_date, mode, id, departure_time_from, departure_time_to. Search each direction separately with limit 2 or 3. Use departure_time_from and departure_time_to as inclusive local HH:MM bounds to find suitable departures before paging. Example: {\"direction\":\"return\",\"departure_time_from\":\"15:00\"}. Mode values are train and bus. Seat class, seat inventory, refundability and baggage inclusion are unknown. Model page size is capped at 3. Use next_offset to continue. Start with {} or one documented filter when unsure; never invent fields or translate saved values.",
          "parameters": {
            "type": "object",
            "properties": {
              "filters_json": {
                "type": "string",
                "description": "JSON object of optional exact filters. Use {} to browse."
              },
              "offset": {
                "type": "integer",
                "minimum": 0
              },
              "limit": {
                "type": "integer",
                "minimum": 1,
                "maximum": 20
              }
            },
            "required": [
              "filters_json",
              "offset",
              "limit"
            ],
            "additionalProperties": false
          },
          "strict": true
        }
      },
      {
        "type": "function",
        "function": {
          "name": "get_item",
          "description": "Get one uniquely identified catalog object. For lodging pass the offer_id from search_stays as id. The location_id identifies a physical point for route tools.",
          "parameters": {
            "type": "object",
            "properties": {
              "id": {
                "type": "string"
              }
            },
            "required": [
              "id"
            ],
            "additionalProperties": false
          },
          "strict": true
        }
      }
    ],
    "provider": {
      "order": [
        "openai"
      ],
      "only": [
        "openai"
      ],
      "require_parameters": true,
      "allow_fallbacks": false
    }
  },
  "output": [
    {
      "type": "function_call",
      "name": "search_transport",
      "arguments": "{\"filters_json\":\"{\\\"direction\\\":\\\"outbound\\\",\\\"service_date\\\":\\\"2026-12-19\\\"}\",\"offset\":0,\"limit\":3}",
      "call_id": "call_tx6ox3nIk7Sb8RmoEFtwdQJH"
    },
    {
      "type": "function_call",
      "name": "search_transport",
      "arguments": "{\"filters_json\":\"{\\\"direction\\\":\\\"return\\\",\\\"service_date\\\":\\\"2026-12-20\\\"}\",\"offset\":0,\"limit\":3}",
      "call_id": "call_HpXV4uQYQauzW6ezvtBvxM1e"
    }
  ]
}
```

</details>

<details><summary>Вызов 2 | transport_search | seq 15/16</summary>

```json
{
  "payload": {
    "model": "openai/gpt-4.1",
    "messages": [
      {
        "role": "system",
        "content": "Search this stage only. Use total and next_offset or change optional filters for diverse results. For places prefer tag to exact category. Matrices use physical IDs and are estimates. Two turns, up to six calls total. Skip repeated searches. Finish without a recap."
      },
      {
        "role": "user",
        "content": "{\"request_version\": 1, \"request\": {\"schema_version\": \"0.2.0\", \"snapshot_id\": \"helsinki_2026_12_19\", \"is_template\": false, \"timezone\": \"Europe/Helsinki\", \"id\": \"helsinki_smoke_01\", \"origin_city\": \"Tampere\", \"destination_city\": \"Helsinki\", \"start_date\": \"2026-12-19\", \"end_date\": \"2026-12-20\", \"adults\": 2, \"nights\": 1, \"currency\": \"EUR\", \"preferences\": {\"pace\": \"normal\", \"interests\": [\"museums\", \"architecture\", \"city center\", \"affordable cafes\", \"walking\"]}, \"constraints\": {\"required_place_ids\": [], \"max_walking_minutes_per_day\": null, \"min_departure_buffer_minutes\": 20, \"min_rest_minutes_per_night\": 360, \"min_visit_minutes_per_day\": 0, \"required_meals\": [], \"luggage_required\": false, \"activities_on_both_dates\": true, \"meals_on_both_dates\": true, \"rest_required\": false}, \"notes\": \"Development only. Build one complete Tampere–Helsinki–Tampere plan for two adults, one room for one night, with a meal or café visit and cultural activity on both dates. Prefer central museums, architecture, affordable cafés and walking. No islands or luggage services are mandatory. There are no hidden preferences.\", \"budget_minor\": 60000}, \"snapshot_policy\": \"helsinki_snapshot_v1\", \"revealed_preferences\": {}, \"answers\": {}, \"decisions\": {}, \"policy\": \"Frozen lodging quotes including Genius. Cafes walk-in, estimated prices. Unknown hours remain unknown.\", \"state\": null, \"optimistic_meal_reserves_excluding_travel\": {\"2026-12-19/any\": {\"minutes\": 30, \"group_minor\": 1330}, \"2026-12-20/any\": {\"minutes\": 30, \"group_minor\": 1330}}, \"stage\": \"transport\", \"goal\": \"Use direction, dates, times, group cost and terminals, and account for all public requirements. If required events fall on the return date, compare the time available before departure and the required buffer. If the first page shows only early returns that may truncate that day, use search_transport with departure_time_from to examine a later window before ending Discovery. If outbound arrivals leave too little time on the first day, check an earlier arrival window using departure_time_to and compare arrival_at. Choose the bounds from the request and evidence. A ticket's date and time alone do not confirm opening hours, activity compatibility or a feasible plan. If no pair is supported for the public requirements, report insufficient_data in Submission.\", \"revision\": null}"
      },
      {
        "role": "assistant",
        "content": null,
        "tool_calls": [
          {
            "id": "call_tx6ox3nIk7Sb8RmoEFtwdQJH",
            "type": "function",
            "function": {
              "name": "search_transport",
              "arguments": "{\"filters_json\":\"{\\\"direction\\\":\\\"outbound\\\",\\\"service_date\\\":\\\"2026-12-19\\\"}\",\"offset\":0,\"limit\":3}"
            }
          },
          {
            "id": "call_HpXV4uQYQauzW6ezvtBvxM1e",
            "type": "function",
            "function": {
              "name": "search_transport",
              "arguments": "{\"filters_json\":\"{\\\"direction\\\":\\\"return\\\",\\\"service_date\\\":\\\"2026-12-20\\\"}\",\"offset\":0,\"limit\":3}"
            }
          }
        ]
      },
      {
        "role": "tool",
        "tool_call_id": "call_tx6ox3nIk7Sb8RmoEFtwdQJH",
        "content": "{\"total\":62,\"offset\":0,\"next_offset\":3,\"filters\":{\"direction\":\"outbound\",\"service_date\":\"2026-12-19\"},\"query_id\":\"df1656308c9e352f7f19a2a417d2aaf17b69e1bfcaf495a737380ce65e72ecf4\",\"items\":[{\"id\":\"hel_transport_001\",\"name\":\"Commuter train R → Commuter train T\",\"price\":{\"amount\":\"18.30 EUR/adult\",\"kind\":\"listed\",\"mandatory_fees_included\":null,\"group\":\"36.60 EUR/group (2 adults)\"},\"mode\":\"train\",\"direction\":\"outbound\",\"service_date\":\"2026-12-19\",\"departure_at\":\"2026-12-19T00:25:00+02:00\",\"arrival_at\":\"2026-12-19T03:09:00+02:00\",\"availability_status\":\"unknown\",\"carrier\":\"VR\",\"connections\":[\"Commuter train R\",\"Commuter train T\"],\"from_id\":\"station_tampere_rail\",\"to_id\":\"station_helsinki_central\",\"baggage_included\":null,\"refundable\":null},{\"id\":\"hel_transport_002\",\"name\":\"Night train 266 → Commuter train T\",\"price\":{\"amount\":\"15.90 EUR/adult\",\"kind\":\"listed\",\"mandatory_fees_included\":null,\"group\":\"31.80 EUR/group (2 adults)\"},\"mode\":\"train\",\"direction\":\"outbound\",\"service_date\":\"2026-12-19\",\"departure_at\":\"2026-12-19T03:45:00+02:00\",\"arrival_at\":\"2026-12-19T06:09:00+02:00\",\"availability_status\":\"unknown\",\"carrier\":\"VR\",\"connections\":[\"Night train 266\",\"Commuter train T\"],\"from_id\":\"station_tampere_rail\",\"to_id\":\"station_helsinki_central\",\"baggage_included\":null,\"refundable\":null},{\"id\":\"hel_transport_003\",\"name\":\"Night train 266\",\"price\":{\"amount\":\"15.90 EUR/adult\",\"kind\":\"listed\",\"mandatory_fees_included\":null,\"group\":\"31.80 EUR/group (2 adults)\"},\"mode\":\"train\",\"direction\":\"outbound\",\"service_date\":\"2026-12-19\",\"departure_at\":\"2026-12-19T03:45:00+02:00\",\"arrival_at\":\"2026-12-19T06:27:00+02:00\",\"availability_status\":\"unknown\",\"carrier\":\"VR\",\"connections\":null,\"from_id\":\"station_tampere_rail\",\"to_id\":\"station_helsinki_central\",\"baggage_included\":null,\"refundable\":null}]}"
      },
      {
        "role": "tool",
        "tool_call_id": "call_HpXV4uQYQauzW6ezvtBvxM1e",
        "content": "{\"total\":60,\"offset\":0,\"next_offset\":3,\"filters\":{\"direction\":\"return\",\"service_date\":\"2026-12-20\"},\"query_id\":\"e8ac46e112a3b3235f6d29da5faa5a99b6d2002983235ed4ca5c5cc68b5a92a0\",\"items\":[{\"id\":\"hel_transport_049\",\"name\":\"Pendolino 21\",\"price\":{\"amount\":\"34.90 EUR/adult\",\"kind\":\"listed\",\"mandatory_fees_included\":null,\"group\":\"69.80 EUR/group (2 adults)\"},\"mode\":\"train\",\"direction\":\"return\",\"service_date\":\"2026-12-20\",\"departure_at\":\"2026-12-20T06:20:00+02:00\",\"arrival_at\":\"2026-12-20T07:58:00+02:00\",\"availability_status\":\"unknown\",\"carrier\":\"VR\",\"connections\":null,\"from_id\":\"station_helsinki_central\",\"to_id\":\"station_tampere_rail\",\"baggage_included\":null,\"refundable\":null},{\"id\":\"hel_transport_050\",\"name\":\"InterCity 155\",\"price\":{\"amount\":\"16.90 EUR/adult\",\"kind\":\"listed\",\"mandatory_fees_included\":null,\"group\":\"33.80 EUR/group (2 adults)\"},\"mode\":\"train\",\"direction\":\"return\",\"service_date\":\"2026-12-20\",\"departure_at\":\"2026-12-20T07:00:00+02:00\",\"arrival_at\":\"2026-12-20T08:53:00+02:00\",\"availability_status\":\"unknown\",\"carrier\":\"VR\",\"connections\":null,\"from_id\":\"station_helsinki_central\",\"to_id\":\"station_tampere_rail\",\"baggage_included\":null,\"refundable\":null},{\"id\":\"hel_transport_051\",\"name\":\"Commuter train R\",\"price\":{\"amount\":\"18.30 EUR/adult\",\"kind\":\"listed\",\"mandatory_fees_included\":null,\"group\":\"36.60 EUR/group (2 adults)\"},\"mode\":\"train\",\"direction\":\"return\",\"service_date\":\"2026-12-20\",\"departure_at\":\"2026-12-20T07:10:00+02:00\",\"arrival_at\":\"2026-12-20T09:25:00+02:00\",\"availability_status\":\"unknown\",\"carrier\":\"VR\",\"connections\":null,\"from_id\":\"station_helsinki_central\",\"to_id\":\"station_tampere_rail\",\"baggage_included\":null,\"refundable\":null}]}"
      }
    ],
    "max_tokens": 3000,
    "stream": false,
    "temperature": 0.0,
    "tools": [
      {
        "type": "function",
        "function": {
          "name": "search_transport",
          "description": "Search saved facts; ordinary filters match exact values. Supported filters: direction, service_date, mode, id, departure_time_from, departure_time_to. Search each direction separately with limit 2 or 3. Use departure_time_from and departure_time_to as inclusive local HH:MM bounds to find suitable departures before paging. Example: {\"direction\":\"return\",\"departure_time_from\":\"15:00\"}. Mode values are train and bus. Seat class, seat inventory, refundability and baggage inclusion are unknown. Model page size is capped at 3. Use next_offset to continue. Start with {} or one documented filter when unsure; never invent fields or translate saved values.",
          "parameters": {
            "type": "object",
            "properties": {
              "filters_json": {
                "type": "string",
                "description": "JSON object of optional exact filters. Use {} to browse."
              },
              "offset": {
                "type": "integer",
                "minimum": 0
              },
              "limit": {
                "type": "integer",
                "minimum": 1,
                "maximum": 20
              }
            },
            "required": [
              "filters_json",
              "offset",
              "limit"
            ],
            "additionalProperties": false
          },
          "strict": true
        }
      },
      {
        "type": "function",
        "function": {
          "name": "get_item",
          "description": "Get one uniquely identified catalog object. For lodging pass the offer_id from search_stays as id. The location_id identifies a physical point for route tools.",
          "parameters": {
            "type": "object",
            "properties": {
              "id": {
                "type": "string"
              }
            },
            "required": [
              "id"
            ],
            "additionalProperties": false
          },
          "strict": true
        }
      }
    ],
    "provider": {
      "order": [
        "openai"
      ],
      "only": [
        "openai"
      ],
      "require_parameters": true,
      "allow_fallbacks": false
    }
  },
  "output": [
    {
      "type": "function_call",
      "name": "search_transport",
      "arguments": "{\"filters_json\":\"{\\\"direction\\\":\\\"outbound\\\",\\\"service_date\\\":\\\"2026-12-19\\\",\\\"departure_time_from\\\":\\\"07:00\\\"}\",\"offset\":0,\"limit\":3}",
      "call_id": "call_rBvl0JVsdQLhN3Zfw1cFHdcf"
    },
    {
      "type": "function_call",
      "name": "search_transport",
      "arguments": "{\"filters_json\":\"{\\\"direction\\\":\\\"return\\\",\\\"service_date\\\":\\\"2026-12-20\\\",\\\"departure_time_from\\\":\\\"15:00\\\"}\",\"offset\":0,\"limit\":3}",
      "call_id": "call_7HBki42S7KduzA8GRv0oHq8y"
    }
  ]
}
```

</details>

<details><summary>Вызов 3 | transport | seq 28/29</summary>

```json
{
  "payload": {
    "model": "openai/gpt-4.1",
    "messages": [
      {
        "role": "system",
        "content": "Choose only the current stage from shown offers. Never generate transfers, exact times or route IDs. Respect previous choices and pending obligations. Use confirmed hours and quoted group costs. Unknowns remain uncertain. If impossible, return insufficient_data with null decision and a reason."
      },
      {
        "role": "user",
        "content": "{\"request_version\":1,\"request\":{\"schema_version\":\"0.2.0\",\"snapshot_id\":\"helsinki_2026_12_19\",\"is_template\":false,\"timezone\":\"Europe/Helsinki\",\"id\":\"helsinki_smoke_01\",\"origin_city\":\"Tampere\",\"destination_city\":\"Helsinki\",\"start_date\":\"2026-12-19\",\"end_date\":\"2026-12-20\",\"adults\":2,\"nights\":1,\"currency\":\"EUR\",\"preferences\":{\"pace\":\"normal\",\"interests\":[\"museums\",\"architecture\",\"city center\",\"affordable cafes\",\"walking\"]},\"constraints\":{\"required_place_ids\":[],\"max_walking_minutes_per_day\":null,\"min_departure_buffer_minutes\":20,\"min_rest_minutes_per_night\":360,\"min_visit_minutes_per_day\":0,\"required_meals\":[],\"luggage_required\":false,\"activities_on_both_dates\":true,\"meals_on_both_dates\":true,\"rest_required\":false},\"notes\":\"Development only. Build one complete Tampere–Helsinki–Tampere plan for two adults, one room for one night, with a meal or café visit and cultural activity on both dates. Prefer central museums, architecture, affordable cafés and walking. No islands or luggage services are mandatory. There are no hidden preferences.\",\"budget_minor\":60000},\"snapshot_policy\":\"helsinki_snapshot_v1\",\"revealed_preferences\":{},\"answers\":{},\"decisions\":{},\"policy\":\"Frozen lodging quotes including Genius. Cafes walk-in, estimated prices. Unknown hours remain unknown.\",\"state\":null,\"optimistic_meal_reserves_excluding_travel\":{\"2026-12-19/any\":{\"minutes\":30,\"group_minor\":1330},\"2026-12-20/any\":{\"minutes\":30,\"group_minor\":1330}},\"stage\":\"transport\",\"goal\":\"Use direction, dates, times, group cost and terminals, and account for all public requirements. If required events fall on the return date, compare the time available before departure and the required buffer. If the first page shows only early returns that may truncate that day, use search_transport with departure_time_from to examine a later window before ending Discovery. If outbound arrivals leave too little time on the first day, check an earlier arrival window using departure_time_to and compare arrival_at. Choose the bounds from the request and evidence. A ticket's date and time alone do not confirm opening hours, activity compatibility or a feasible plan. If no pair is supported for the public requirements, report insufficient_data in Submission.\",\"revision\":null,\"offers\":[{\"id\":\"hel_transport_001\",\"name\":\"Commuter train R → Commuter train T\",\"price\":{\"amount\":\"18.30 EUR/adult\",\"kind\":\"listed\",\"mandatory_fees_included\":null,\"group\":\"36.60 EUR/group (2 adults)\"},\"mode\":\"train\",\"direction\":\"outbound\",\"service_date\":\"2026-12-19\",\"departure_at\":\"2026-12-19T00:25:00+02:00\",\"arrival_at\":\"2026-12-19T03:09:00+02:00\",\"availability_status\":\"unknown\",\"carrier\":\"VR\",\"connections\":[\"Commuter train R\",\"Commuter train T\"],\"from_id\":\"station_tampere_rail\",\"to_id\":\"station_helsinki_central\",\"baggage_included\":null,\"refundable\":null,\"evidence_seq\":10},{\"id\":\"hel_transport_002\",\"name\":\"Night train 266 → Commuter train T\",\"price\":{\"amount\":\"15.90 EUR/adult\",\"kind\":\"listed\",\"mandatory_fees_included\":null,\"group\":\"31.80 EUR/group (2 adults)\"},\"mode\":\"train\",\"direction\":\"outbound\",\"service_date\":\"2026-12-19\",\"departure_at\":\"2026-12-19T03:45:00+02:00\",\"arrival_at\":\"2026-12-19T06:09:00+02:00\",\"availability_status\":\"unknown\",\"carrier\":\"VR\",\"connections\":[\"Night train 266\",\"Commuter train T\"],\"from_id\":\"station_tampere_rail\",\"to_id\":\"station_helsinki_central\",\"baggage_included\":null,\"refundable\":null,\"evidence_seq\":10},{\"id\":\"hel_transport_003\",\"name\":\"Night train 266\",\"price\":{\"amount\":\"15.90 EUR/adult\",\"kind\":\"listed\",\"mandatory_fees_included\":null,\"group\":\"31.80 EUR/group (2 adults)\"},\"mode\":\"train\",\"direction\":\"outbound\",\"service_date\":\"2026-12-19\",\"departure_at\":\"2026-12-19T03:45:00+02:00\",\"arrival_at\":\"2026-12-19T06:27:00+02:00\",\"availability_status\":\"unknown\",\"carrier\":\"VR\",\"connections\":null,\"from_id\":\"station_tampere_rail\",\"to_id\":\"station_helsinki_central\",\"baggage_included\":null,\"refundable\":null,\"evidence_seq\":10},{\"id\":\"hel_transport_049\",\"name\":\"Pendolino 21\",\"price\":{\"amount\":\"34.90 EUR/adult\",\"kind\":\"listed\",\"mandatory_fees_included\":null,\"group\":\"69.80 EUR/group (2 adults)\"},\"mode\":\"train\",\"direction\":\"return\",\"service_date\":\"2026-12-20\",\"departure_at\":\"2026-12-20T06:20:00+02:00\",\"arrival_at\":\"2026-12-20T07:58:00+02:00\",\"availability_status\":\"unknown\",\"carrier\":\"VR\",\"connections\":null,\"from_id\":\"station_helsinki_central\",\"to_id\":\"station_tampere_rail\",\"baggage_included\":null,\"refundable\":null,\"evidence_seq\":14},{\"id\":\"hel_transport_050\",\"name\":\"InterCity 155\",\"price\":{\"amount\":\"16.90 EUR/adult\",\"kind\":\"listed\",\"mandatory_fees_included\":null,\"group\":\"33.80 EUR/group (2 adults)\"},\"mode\":\"train\",\"direction\":\"return\",\"service_date\":\"2026-12-20\",\"departure_at\":\"2026-12-20T07:00:00+02:00\",\"arrival_at\":\"2026-12-20T08:53:00+02:00\",\"availability_status\":\"unknown\",\"carrier\":\"VR\",\"connections\":null,\"from_id\":\"station_helsinki_central\",\"to_id\":\"station_tampere_rail\",\"baggage_included\":null,\"refundable\":null,\"evidence_seq\":14},{\"id\":\"hel_transport_051\",\"name\":\"Commuter train R\",\"price\":{\"amount\":\"18.30 EUR/adult\",\"kind\":\"listed\",\"mandatory_fees_included\":null,\"group\":\"36.60 EUR/group (2 adults)\"},\"mode\":\"train\",\"direction\":\"return\",\"service_date\":\"2026-12-20\",\"departure_at\":\"2026-12-20T07:10:00+02:00\",\"arrival_at\":\"2026-12-20T09:25:00+02:00\",\"availability_status\":\"unknown\",\"carrier\":\"VR\",\"connections\":null,\"from_id\":\"station_helsinki_central\",\"to_id\":\"station_tampere_rail\",\"baggage_included\":null,\"refundable\":null,\"evidence_seq\":14},{\"id\":\"hel_transport_009\",\"name\":\"InterCity 164\",\"price\":{\"amount\":\"21.90 EUR/adult\",\"kind\":\"listed\",\"mandatory_fees_included\":null,\"group\":\"43.80 EUR/group (2 adults)\"},\"mode\":\"train\",\"direction\":\"outbound\",\"service_date\":\"2026-12-19\",\"departure_at\":\"2026-12-19T07:04:00+02:00\",\"arrival_at\":\"2026-12-19T08:59:00+02:00\",\"availability_status\":\"unknown\",\"carrier\":\"VR\",\"connections\":null,\"from_id\":\"station_tampere_rail\",\"to_id\":\"station_helsinki_central\",\"baggage_included\":null,\"refundable\":null,\"evidence_seq\":21},{\"id\":\"hel_transport_010\",\"name\":\"Night train 276 → Commuter train Z\",\"price\":{\"amount\":\"24.90 EUR/adult\",\"kind\":\"listed\",\"mandatory_fees_included\":null,\"group\":\"49.80 EUR/group (2 adults)\"},\"mode\":\"train\",\"direction\":\"outbound\",\"service_date\":\"2026-12-19\",\"departure_at\":\"2026-12-19T07:30:00+02:00\",\"arrival_at\":\"2026-12-19T10:14:00+02:00\",\"availability_status\":\"unknown\",\"carrier\":\"VR\",\"connections\":[\"Night train 276\",\"Commuter train Z\"],\"from_id\":\"station_tampere_rail\",\"to_id\":\"station_helsinki_central\",\"baggage_included\":null,\"refundable\":null,\"evidence_seq\":21},{\"id\":\"hel_transport_011\",\"name\":\"Night train 276 → Commuter train R\",\"price\":{\"amount\":\"21.10 EUR/adult\",\"kind\":\"listed\",\"mandatory_fees_included\":null,\"group\":\"42.20 EUR/group (2 adults)\"},\"mode\":\"train\",\"direction\":\"outbound\",\"service_date\":\"2026-12-19\",\"departure_at\":\"2026-12-19T07:30:00+02:00\",\"arrival_at\":\"2026-12-19T10:19:00+02:00\",\"availability_status\":\"unknown\",\"carrier\":\"VR\",\"connections\":[\"Night train 276\",\"Commuter train R\"],\"from_id\":\"station_tampere_rail\",\"to_id\":\"station_helsinki_central\",\"baggage_included\":null,\"refundable\":null,\"evidence_seq\":21},{\"id\":\"hel_transport_069\",\"name\":\"InterCity 151\",\"price\":{\"amount\":\"19.90 EUR/adult\",\"kind\":\"listed\",\"mandatory_fees_included\":null,\"group\":\"39.80 EUR/group (2 adults)\"},\"mode\":\"train\",\"direction\":\"return\",\"service_date\":\"2026-12-20\",\"departure_at\":\"2026-12-20T15:00:00+02:00\",\"arrival_at\":\"2026-12-20T16:53:00+02:00\",\"availability_status\":\"unknown\",\"carrier\":\"VR\",\"connections\":null,\"from_id\":\"station_helsinki_central\",\"to_id\":\"station_tampere_rail\",\"baggage_included\":null,\"refundable\":null,\"evidence_seq\":25},{\"id\":\"hel_transport_070\",\"name\":\"Commuter train R\",\"price\":{\"amount\":\"18.30 EUR/adult\",\"kind\":\"listed\",\"mandatory_fees_included\":null,\"group\":\"36.60 EUR/group (2 adults)\"},\"mode\":\"train\",\"direction\":\"return\",\"service_date\":\"2026-12-20\",\"departure_at\":\"2026-12-20T15:10:00+02:00\",\"arrival_at\":\"2026-12-20T17:25:00+02:00\",\"availability_status\":\"unknown\",\"carrier\":\"VR\",\"connections\":null,\"from_id\":\"station_helsinki_central\",\"to_id\":\"station_tampere_rail\",\"baggage_included\":null,\"refundable\":null,\"evidence_seq\":25},{\"id\":\"hel_transport_071\",\"name\":\"InterCity 47\",\"price\":{\"amount\":\"34.90 EUR/adult\",\"kind\":\"listed\",\"mandatory_fees_included\":null,\"group\":\"69.80 EUR/group (2 adults)\"},\"mode\":\"train\",\"direction\":\"return\",\"service_date\":\"2026-12-20\",\"departure_at\":\"2026-12-20T15:20:00+02:00\",\"arrival_at\":\"2026-12-20T16:58:00+02:00\",\"availability_status\":\"unknown\",\"carrier\":\"VR\",\"connections\":null,\"from_id\":\"station_helsinki_central\",\"to_id\":\"station_tampere_rail\",\"baggage_included\":null,\"refundable\":null,\"evidence_seq\":25}],\"searches\":[{\"tool\":\"search_transport\",\"seq\":10,\"filters\":{\"direction\":\"outbound\",\"service_date\":\"2026-12-19\"},\"total\":62,\"offset\":0,\"next_offset\":3},{\"tool\":\"search_transport\",\"seq\":14,\"filters\":{\"direction\":\"return\",\"service_date\":\"2026-12-20\"},\"total\":60,\"offset\":0,\"next_offset\":3},{\"tool\":\"search_transport\",\"seq\":21,\"filters\":{\"departure_time_from\":\"07:00\",\"direction\":\"outbound\",\"service_date\":\"2026-12-19\"},\"total\":53,\"offset\":0,\"next_offset\":3},{\"tool\":\"search_transport\",\"seq\":25,\"filters\":{\"departure_time_from\":\"15:00\",\"direction\":\"return\",\"service_date\":\"2026-12-20\"},\"total\":34,\"offset\":0,\"next_offset\":3}],\"estimates\":[]}"
      }
    ],
    "max_tokens": 3000,
    "stream": false,
    "temperature": 0.0,
    "response_format": {
      "type": "json_schema",
      "json_schema": {
        "name": "result",
        "strict": true,
        "schema": {
          "type": "object",
          "properties": {
            "status": {
              "type": "string",
              "enum": [
                "completed",
                "insufficient_data"
              ]
            },
            "decision": {
              "anyOf": [
                {
                  "type": "object",
                  "properties": {
                    "outbound_id": {
                      "type": "string",
                      "minLength": 1,
                      "maxLength": 128
                    },
                    "return_id": {
                      "type": "string",
                      "minLength": 1,
                      "maxLength": 128
                    }
                  },
                  "required": [
                    "outbound_id",
                    "return_id"
                  ],
                  "additionalProperties": false
                },
                {
                  "type": "null"
                }
              ]
            },
            "unresolved": {
              "type": "array",
              "items": {
                "type": "string",
                "minLength": 1
              },
              "maxItems": 5
            }
          },
          "required": [
            "status",
            "decision",
            "unresolved"
          ],
          "additionalProperties": false
        }
      }
    },
    "provider": {
      "order": [
        "openai"
      ],
      "only": [
        "openai"
      ],
      "require_parameters": true,
      "allow_fallbacks": false
    }
  },
  "output": [
    {
      "role": "assistant",
      "content": "{\"status\":\"completed\",\"decision\":{\"outbound_id\":\"hel_transport_009\",\"return_id\":\"hel_transport_069\"},\"unresolved\":[]}"
    }
  ]
}
```

</details>

<details><summary>Вызов 4 | accommodation_search | seq 36/37</summary>

```json
{
  "payload": {
    "model": "openai/gpt-4.1",
    "messages": [
      {
        "role": "system",
        "content": "Search this stage only. Use total and next_offset or change optional filters for diverse results. For places prefer tag to exact category. Matrices use physical IDs and are estimates. Two turns, up to six calls total. Skip repeated searches. Finish without a recap."
      },
      {
        "role": "user",
        "content": "{\"request_version\": 1, \"request\": {\"schema_version\": \"0.2.0\", \"snapshot_id\": \"helsinki_2026_12_19\", \"is_template\": false, \"timezone\": \"Europe/Helsinki\", \"id\": \"helsinki_smoke_01\", \"origin_city\": \"Tampere\", \"destination_city\": \"Helsinki\", \"start_date\": \"2026-12-19\", \"end_date\": \"2026-12-20\", \"adults\": 2, \"nights\": 1, \"currency\": \"EUR\", \"preferences\": {\"pace\": \"normal\", \"interests\": [\"museums\", \"architecture\", \"city center\", \"affordable cafes\", \"walking\"]}, \"constraints\": {\"required_place_ids\": [], \"max_walking_minutes_per_day\": null, \"min_departure_buffer_minutes\": 20, \"min_rest_minutes_per_night\": 360, \"min_visit_minutes_per_day\": 0, \"required_meals\": [], \"luggage_required\": false, \"activities_on_both_dates\": true, \"meals_on_both_dates\": true, \"rest_required\": false}, \"notes\": \"Development only. Build one complete Tampere–Helsinki–Tampere plan for two adults, one room for one night, with a meal or café visit and cultural activity on both dates. Prefer central museums, architecture, affordable cafés and walking. No islands or luggage services are mandatory. There are no hidden preferences.\", \"budget_minor\": 60000}, \"snapshot_policy\": \"helsinki_snapshot_v1\", \"revealed_preferences\": {}, \"answers\": {}, \"decisions\": {}, \"policy\": \"Frozen lodging quotes including Genius. Cafes walk-in, estimated prices. Unknown hours remain unknown.\", \"state\": {\"version\": 1, \"arrival\": \"2026-12-19T08:59:00+02:00\", \"departure\": \"2026-12-20T15:00:00+02:00\", \"terminal_in\": \"station_helsinki_central\", \"terminal_out\": \"station_helsinki_central\", \"cutoff\": \"2026-12-20T14:40:00+02:00\", \"buffer_minutes\": 20, \"stay_location\": null, \"check_in_from\": null, \"check_out_until\": null, \"rest_minutes_per_night\": 360, \"remaining_minor\": 51640, \"currency\": \"EUR\", \"walking_minutes\": {}, \"transport\": {\"outbound_id\": \"hel_transport_009\", \"return_id\": \"hel_transport_069\"}, \"stay\": null, \"return_mode\": null, \"obligations\": [[\"missing_stay\", \"Select a stay\", []], [\"missing_check_in\", \"check_in\", []], [\"missing_check_out\", \"check_out\", []], [\"insufficient_rest\", \"360\", [\"2026-12-19\"]], [\"daily_visit_missing\", \"Include a visit on 2026-12-19\", [\"activities\"]], [\"daily_meal_missing\", \"Include a meal on 2026-12-19\", [\"activities\"]], [\"daily_visit_missing\", \"Include a visit on 2026-12-20\", [\"activities\"]], [\"daily_meal_missing\", \"Include a meal on 2026-12-20\", [\"activities\"]]], \"potential_gaps\": [[\"station_helsinki_central\", \"2026-12-19T08:59:00+02:00\", \"2026-12-20T14:40:00+02:00\"]], \"ordered_stops\": []}, \"optimistic_meal_reserves_excluding_travel\": {\"2026-12-19/any\": {\"minutes\": 30, \"group_minor\": 1330}, \"2026-12-20/any\": {\"minutes\": 30, \"group_minor\": 1330}}, \"stage\": \"accommodation\", \"goal\": \"The budget is an upper bound, not a goal to minimize spending. Compare room price, location, travel time, walking preference, pace and remaining budget. If useful, compare shortlisted location_ids to arrival or return terminals with routing tools. Use offer_id only for the lodging quote. Without route evidence, describe accessibility as unknown; a neighborhood label does not prove access to the city center.\", \"revision\": null}"
      }
    ],
    "max_tokens": 3000,
    "stream": false,
    "temperature": 0.0,
    "tools": [
      {
        "type": "function",
        "function": {
          "name": "search_stays",
          "description": "Search saved facts; ordinary filters match exact values. Supported filters: city, check_in_date, check_out_date, room_type, room_capacity_adults, id, min_capacity. Use offer_id in selected_stay and location_id for routes. Use min_capacity for at least that many adults per room. Room inventory is unverified. Model page size is capped at 3. Use next_offset to continue. Start with {} or one documented filter when unsure; never invent fields or translate saved values.",
          "parameters": {
            "type": "object",
            "properties": {
              "filters_json": {
                "type": "string",
                "description": "JSON object of optional exact filters. Use {} to browse."
              },
              "offset": {
                "type": "integer",
                "minimum": 0
              },
              "limit": {
                "type": "integer",
                "minimum": 1,
                "maximum": 20
              }
            },
            "required": [
              "filters_json",
              "offset",
              "limit"
            ],
            "additionalProperties": false
          },
          "strict": true
        }
      },
      {
        "type": "function",
        "function": {
          "name": "get_item",
          "description": "Get one uniquely identified catalog object. For lodging pass the offer_id from search_stays as id. The location_id identifies a physical point for route tools.",
          "parameters": {
            "type": "object",
            "properties": {
              "id": {
                "type": "string"
              }
            },
            "required": [
              "id"
            ],
            "additionalProperties": false
          },
          "strict": true
        }
      },
      {
        "type": "function",
        "function": {
          "name": "get_route_matrix",
          "description": "Undated shortlist only. At most 64 pairs. No saved routes.",
          "parameters": {
            "type": "object",
            "properties": {
              "origin_ids": {
                "type": "array",
                "items": {
                  "type": "string",
                  "minLength": 1,
                  "maxLength": 128
                },
                "minItems": 1,
                "maxItems": 8
              },
              "destination_ids": {
                "type": "array",
                "items": {
                  "type": "string",
                  "minLength": 1,
                  "maxLength": 128
                },
                "minItems": 1,
                "maxItems": 8
              },
              "mode": {
                "type": "string",
                "enum": [
                  "walk",
                  "car"
                ]
              }
            },
            "required": [
              "origin_ids",
              "destination_ids",
              "mode"
            ],
            "additionalProperties": false
          },
          "strict": true
        }
      }
    ],
    "provider": {
      "order": [
        "openai"
      ],
      "only": [
        "openai"
      ],
      "require_parameters": true,
      "allow_fallbacks": false
    }
  },
  "output": [
    {
      "type": "function_call",
      "name": "search_stays",
      "arguments": "{\"filters_json\":\"{\\\"city\\\":\\\"Helsinki\\\",\\\"check_in_date\\\":\\\"2026-12-19\\\",\\\"check_out_date\\\":\\\"2026-12-20\\\",\\\"room_capacity_adults\\\":2}\",\"offset\":0,\"limit\":3}",
      "call_id": "call_hrw3yA43pBO60p3e5GKg51tt"
    }
  ]
}
```

</details>

<details><summary>Вызов 5 | accommodation_search | seq 43/44</summary>

```json
{
  "payload": {
    "model": "openai/gpt-4.1",
    "messages": [
      {
        "role": "system",
        "content": "Search this stage only. Use total and next_offset or change optional filters for diverse results. For places prefer tag to exact category. Matrices use physical IDs and are estimates. Two turns, up to six calls total. Skip repeated searches. Finish without a recap."
      },
      {
        "role": "user",
        "content": "{\"request_version\": 1, \"request\": {\"schema_version\": \"0.2.0\", \"snapshot_id\": \"helsinki_2026_12_19\", \"is_template\": false, \"timezone\": \"Europe/Helsinki\", \"id\": \"helsinki_smoke_01\", \"origin_city\": \"Tampere\", \"destination_city\": \"Helsinki\", \"start_date\": \"2026-12-19\", \"end_date\": \"2026-12-20\", \"adults\": 2, \"nights\": 1, \"currency\": \"EUR\", \"preferences\": {\"pace\": \"normal\", \"interests\": [\"museums\", \"architecture\", \"city center\", \"affordable cafes\", \"walking\"]}, \"constraints\": {\"required_place_ids\": [], \"max_walking_minutes_per_day\": null, \"min_departure_buffer_minutes\": 20, \"min_rest_minutes_per_night\": 360, \"min_visit_minutes_per_day\": 0, \"required_meals\": [], \"luggage_required\": false, \"activities_on_both_dates\": true, \"meals_on_both_dates\": true, \"rest_required\": false}, \"notes\": \"Development only. Build one complete Tampere–Helsinki–Tampere plan for two adults, one room for one night, with a meal or café visit and cultural activity on both dates. Prefer central museums, architecture, affordable cafés and walking. No islands or luggage services are mandatory. There are no hidden preferences.\", \"budget_minor\": 60000}, \"snapshot_policy\": \"helsinki_snapshot_v1\", \"revealed_preferences\": {}, \"answers\": {}, \"decisions\": {}, \"policy\": \"Frozen lodging quotes including Genius. Cafes walk-in, estimated prices. Unknown hours remain unknown.\", \"state\": {\"version\": 1, \"arrival\": \"2026-12-19T08:59:00+02:00\", \"departure\": \"2026-12-20T15:00:00+02:00\", \"terminal_in\": \"station_helsinki_central\", \"terminal_out\": \"station_helsinki_central\", \"cutoff\": \"2026-12-20T14:40:00+02:00\", \"buffer_minutes\": 20, \"stay_location\": null, \"check_in_from\": null, \"check_out_until\": null, \"rest_minutes_per_night\": 360, \"remaining_minor\": 51640, \"currency\": \"EUR\", \"walking_minutes\": {}, \"transport\": {\"outbound_id\": \"hel_transport_009\", \"return_id\": \"hel_transport_069\"}, \"stay\": null, \"return_mode\": null, \"obligations\": [[\"missing_stay\", \"Select a stay\", []], [\"missing_check_in\", \"check_in\", []], [\"missing_check_out\", \"check_out\", []], [\"insufficient_rest\", \"360\", [\"2026-12-19\"]], [\"daily_visit_missing\", \"Include a visit on 2026-12-19\", [\"activities\"]], [\"daily_meal_missing\", \"Include a meal on 2026-12-19\", [\"activities\"]], [\"daily_visit_missing\", \"Include a visit on 2026-12-20\", [\"activities\"]], [\"daily_meal_missing\", \"Include a meal on 2026-12-20\", [\"activities\"]]], \"potential_gaps\": [[\"station_helsinki_central\", \"2026-12-19T08:59:00+02:00\", \"2026-12-20T14:40:00+02:00\"]], \"ordered_stops\": []}, \"optimistic_meal_reserves_excluding_travel\": {\"2026-12-19/any\": {\"minutes\": 30, \"group_minor\": 1330}, \"2026-12-20/any\": {\"minutes\": 30, \"group_minor\": 1330}}, \"stage\": \"accommodation\", \"goal\": \"The budget is an upper bound, not a goal to minimize spending. Compare room price, location, travel time, walking preference, pace and remaining budget. If useful, compare shortlisted location_ids to arrival or return terminals with routing tools. Use offer_id only for the lodging quote. Without route evidence, describe accessibility as unknown; a neighborhood label does not prove access to the city center.\", \"revision\": null}"
      },
      {
        "role": "assistant",
        "content": null,
        "tool_calls": [
          {
            "id": "call_hrw3yA43pBO60p3e5GKg51tt",
            "type": "function",
            "function": {
              "name": "search_stays",
              "arguments": "{\"filters_json\":\"{\\\"city\\\":\\\"Helsinki\\\",\\\"check_in_date\\\":\\\"2026-12-19\\\",\\\"check_out_date\\\":\\\"2026-12-20\\\",\\\"room_capacity_adults\\\":2}\",\"offset\":0,\"limit\":3}"
            }
          }
        ]
      },
      {
        "role": "tool",
        "tool_call_id": "call_hrw3yA43pBO60p3e5GKg51tt",
        "content": "{\"total\":134,\"offset\":0,\"next_offset\":3,\"filters\":{\"check_in_date\":\"2026-12-19\",\"check_out_date\":\"2026-12-20\",\"city\":\"Helsinki\",\"room_capacity_adults\":2},\"query_id\":\"da4d29b7157175fc924fb1c1723d8cafa660a9040d5020ef389c4c646abbf7c5\",\"items\":[{\"name\":\"Cozy Studio Near The City\",\"price\":{\"amount\":\"62.00 EUR/offer\",\"kind\":\"listed\",\"mandatory_fees_included\":null},\"offer_id\":\"hel_stay_001\",\"room_type\":\"Studio Apartment\",\"room_capacity_adults\":2,\"requested_adults\":2,\"requested_rooms\":1,\"check_in_date\":\"2026-12-19\",\"check_out_date\":\"2026-12-20\",\"check_in_from\":\"15:00\",\"check_out_until\":\"11:00\",\"availability_status\":\"unknown\",\"breakfast_included\":false,\"luggage_storage_available\":null,\"location_id\":\"hel_stay_loc_001\",\"accommodation_type\":\"apartment\",\"amenities\":\"wifi; kitchenette; private bathroom; parking\",\"free_cancellation\":false},{\"name\":\"Cozy Room Near Itäkeskus Metro\",\"price\":{\"amount\":\"48.00 EUR/offer\",\"kind\":\"listed\",\"mandatory_fees_included\":null},\"offer_id\":\"hel_stay_002\",\"room_type\":\"Budget Double Room\",\"room_capacity_adults\":2,\"requested_adults\":2,\"requested_rooms\":1,\"check_in_date\":\"2026-12-19\",\"check_out_date\":\"2026-12-20\",\"check_in_from\":\"17:00\",\"check_out_until\":\"12:00\",\"availability_status\":\"unknown\",\"breakfast_included\":true,\"luggage_storage_available\":null,\"location_id\":\"hel_stay_loc_002\",\"accommodation_type\":\"guesthouse\",\"amenities\":\"wifi; shared kitchen; shared bathroom; refrigerator; microwave\",\"free_cancellation\":true},{\"name\":\"Hotel F6\",\"price\":{\"amount\":\"224.00 EUR/offer\",\"kind\":\"listed\",\"mandatory_fees_included\":null},\"offer_id\":\"hel_stay_003\",\"room_type\":\"Standard Double Room\",\"room_capacity_adults\":2,\"requested_adults\":2,\"requested_rooms\":1,\"check_in_date\":\"2026-12-19\",\"check_out_date\":\"2026-12-20\",\"check_in_from\":\"14:00\",\"check_out_until\":\"12:00\",\"availability_status\":\"unknown\",\"breakfast_included\":true,\"luggage_storage_available\":null,\"location_id\":\"hel_stay_loc_003\",\"accommodation_type\":\"hotel\",\"amenities\":\"wifi; luggage storage; 24h reception; air conditioning; private bathroom\",\"free_cancellation\":false}]}"
      }
    ],
    "max_tokens": 3000,
    "stream": false,
    "temperature": 0.0,
    "tools": [
      {
        "type": "function",
        "function": {
          "name": "search_stays",
          "description": "Search saved facts; ordinary filters match exact values. Supported filters: city, check_in_date, check_out_date, room_type, room_capacity_adults, id, min_capacity. Use offer_id in selected_stay and location_id for routes. Use min_capacity for at least that many adults per room. Room inventory is unverified. Model page size is capped at 3. Use next_offset to continue. Start with {} or one documented filter when unsure; never invent fields or translate saved values.",
          "parameters": {
            "type": "object",
            "properties": {
              "filters_json": {
                "type": "string",
                "description": "JSON object of optional exact filters. Use {} to browse."
              },
              "offset": {
                "type": "integer",
                "minimum": 0
              },
              "limit": {
                "type": "integer",
                "minimum": 1,
                "maximum": 20
              }
            },
            "required": [
              "filters_json",
              "offset",
              "limit"
            ],
            "additionalProperties": false
          },
          "strict": true
        }
      },
      {
        "type": "function",
        "function": {
          "name": "get_item",
          "description": "Get one uniquely identified catalog object. For lodging pass the offer_id from search_stays as id. The location_id identifies a physical point for route tools.",
          "parameters": {
            "type": "object",
            "properties": {
              "id": {
                "type": "string"
              }
            },
            "required": [
              "id"
            ],
            "additionalProperties": false
          },
          "strict": true
        }
      },
      {
        "type": "function",
        "function": {
          "name": "get_route_matrix",
          "description": "Undated shortlist only. At most 64 pairs. No saved routes.",
          "parameters": {
            "type": "object",
            "properties": {
              "origin_ids": {
                "type": "array",
                "items": {
                  "type": "string",
                  "minLength": 1,
                  "maxLength": 128
                },
                "minItems": 1,
                "maxItems": 8
              },
              "destination_ids": {
                "type": "array",
                "items": {
                  "type": "string",
                  "minLength": 1,
                  "maxLength": 128
                },
                "minItems": 1,
                "maxItems": 8
              },
              "mode": {
                "type": "string",
                "enum": [
                  "walk",
                  "car"
                ]
              }
            },
            "required": [
              "origin_ids",
              "destination_ids",
              "mode"
            ],
            "additionalProperties": false
          },
          "strict": true
        }
      }
    ],
    "provider": {
      "order": [
        "openai"
      ],
      "only": [
        "openai"
      ],
      "require_parameters": true,
      "allow_fallbacks": false
    }
  },
  "output": [
    {
      "type": "function_call",
      "name": "get_route_matrix",
      "arguments": "{\"origin_ids\":[\"station_helsinki_central\"],\"destination_ids\":[\"hel_stay_loc_001\",\"hel_stay_loc_002\",\"hel_stay_loc_003\"],\"mode\":\"walk\"}",
      "call_id": "call_2Klnj2E9yYwGHR5YOkbhdRdl"
    }
  ]
}
```

</details>

<details><summary>Вызов 6 | accommodation | seq 55/56</summary>

```json
{
  "payload": {
    "model": "openai/gpt-4.1",
    "messages": [
      {
        "role": "system",
        "content": "Choose only the current stage from shown offers. Never generate transfers, exact times or route IDs. Respect previous choices and pending obligations. Use confirmed hours and quoted group costs. Unknowns remain uncertain. If impossible, return insufficient_data with null decision and a reason."
      },
      {
        "role": "user",
        "content": "{\"request_version\":1,\"request\":{\"schema_version\":\"0.2.0\",\"snapshot_id\":\"helsinki_2026_12_19\",\"is_template\":false,\"timezone\":\"Europe/Helsinki\",\"id\":\"helsinki_smoke_01\",\"origin_city\":\"Tampere\",\"destination_city\":\"Helsinki\",\"start_date\":\"2026-12-19\",\"end_date\":\"2026-12-20\",\"adults\":2,\"nights\":1,\"currency\":\"EUR\",\"preferences\":{\"pace\":\"normal\",\"interests\":[\"museums\",\"architecture\",\"city center\",\"affordable cafes\",\"walking\"]},\"constraints\":{\"required_place_ids\":[],\"max_walking_minutes_per_day\":null,\"min_departure_buffer_minutes\":20,\"min_rest_minutes_per_night\":360,\"min_visit_minutes_per_day\":0,\"required_meals\":[],\"luggage_required\":false,\"activities_on_both_dates\":true,\"meals_on_both_dates\":true,\"rest_required\":false},\"notes\":\"Development only. Build one complete Tampere–Helsinki–Tampere plan for two adults, one room for one night, with a meal or café visit and cultural activity on both dates. Prefer central museums, architecture, affordable cafés and walking. No islands or luggage services are mandatory. There are no hidden preferences.\",\"budget_minor\":60000},\"snapshot_policy\":\"helsinki_snapshot_v1\",\"revealed_preferences\":{},\"answers\":{},\"decisions\":{},\"policy\":\"Frozen lodging quotes including Genius. Cafes walk-in, estimated prices. Unknown hours remain unknown.\",\"state\":{\"version\":1,\"arrival\":\"2026-12-19T08:59:00+02:00\",\"departure\":\"2026-12-20T15:00:00+02:00\",\"terminal_in\":\"station_helsinki_central\",\"terminal_out\":\"station_helsinki_central\",\"cutoff\":\"2026-12-20T14:40:00+02:00\",\"buffer_minutes\":20,\"stay_location\":null,\"check_in_from\":null,\"check_out_until\":null,\"rest_minutes_per_night\":360,\"remaining_minor\":51640,\"currency\":\"EUR\",\"walking_minutes\":{},\"transport\":{\"outbound_id\":\"hel_transport_009\",\"return_id\":\"hel_transport_069\"},\"stay\":null,\"return_mode\":null,\"obligations\":[[\"missing_stay\",\"Select a stay\",[]],[\"missing_check_in\",\"check_in\",[]],[\"missing_check_out\",\"check_out\",[]],[\"insufficient_rest\",\"360\",[\"2026-12-19\"]],[\"daily_visit_missing\",\"Include a visit on 2026-12-19\",[\"activities\"]],[\"daily_meal_missing\",\"Include a meal on 2026-12-19\",[\"activities\"]],[\"daily_visit_missing\",\"Include a visit on 2026-12-20\",[\"activities\"]],[\"daily_meal_missing\",\"Include a meal on 2026-12-20\",[\"activities\"]]],\"potential_gaps\":[[\"station_helsinki_central\",\"2026-12-19T08:59:00+02:00\",\"2026-12-20T14:40:00+02:00\"]],\"ordered_stops\":[]},\"optimistic_meal_reserves_excluding_travel\":{\"2026-12-19/any\":{\"minutes\":30,\"group_minor\":1330},\"2026-12-20/any\":{\"minutes\":30,\"group_minor\":1330}},\"stage\":\"accommodation\",\"goal\":\"The budget is an upper bound, not a goal to minimize spending. Compare room price, location, travel time, walking preference, pace and remaining budget. If useful, compare shortlisted location_ids to arrival or return terminals with routing tools. Use offer_id only for the lodging quote. Without route evidence, describe accessibility as unknown; a neighborhood label does not prove access to the city center.\",\"revision\":null,\"offers\":[{\"name\":\"Cozy Studio Near The City\",\"price\":{\"amount\":\"62.00 EUR/offer\",\"kind\":\"listed\",\"mandatory_fees_included\":null},\"offer_id\":\"hel_stay_001\",\"room_type\":\"Studio Apartment\",\"room_capacity_adults\":2,\"requested_adults\":2,\"requested_rooms\":1,\"check_in_date\":\"2026-12-19\",\"check_out_date\":\"2026-12-20\",\"check_in_from\":\"15:00\",\"check_out_until\":\"11:00\",\"availability_status\":\"unknown\",\"breakfast_included\":false,\"luggage_storage_available\":null,\"location_id\":\"hel_stay_loc_001\",\"accommodation_type\":\"apartment\",\"amenities\":\"wifi; kitchenette; private bathroom; parking\",\"free_cancellation\":false,\"evidence_seq\":42},{\"name\":\"Cozy Room Near Itäkeskus Metro\",\"price\":{\"amount\":\"48.00 EUR/offer\",\"kind\":\"listed\",\"mandatory_fees_included\":null},\"offer_id\":\"hel_stay_002\",\"room_type\":\"Budget Double Room\",\"room_capacity_adults\":2,\"requested_adults\":2,\"requested_rooms\":1,\"check_in_date\":\"2026-12-19\",\"check_out_date\":\"2026-12-20\",\"check_in_from\":\"17:00\",\"check_out_until\":\"12:00\",\"availability_status\":\"unknown\",\"breakfast_included\":true,\"luggage_storage_available\":null,\"location_id\":\"hel_stay_loc_002\",\"accommodation_type\":\"guesthouse\",\"amenities\":\"wifi; shared kitchen; shared bathroom; refrigerator; microwave\",\"free_cancellation\":true,\"evidence_seq\":42},{\"name\":\"Hotel F6\",\"price\":{\"amount\":\"224.00 EUR/offer\",\"kind\":\"listed\",\"mandatory_fees_included\":null},\"offer_id\":\"hel_stay_003\",\"room_type\":\"Standard Double Room\",\"room_capacity_adults\":2,\"requested_adults\":2,\"requested_rooms\":1,\"check_in_date\":\"2026-12-19\",\"check_out_date\":\"2026-12-20\",\"check_in_from\":\"14:00\",\"check_out_until\":\"12:00\",\"availability_status\":\"unknown\",\"breakfast_included\":true,\"luggage_storage_available\":null,\"location_id\":\"hel_stay_loc_003\",\"accommodation_type\":\"hotel\",\"amenities\":\"wifi; luggage storage; 24h reception; air conditioning; private bathroom\",\"free_cancellation\":false,\"evidence_seq\":42}],\"searches\":[{\"tool\":\"search_stays\",\"seq\":42,\"filters\":{\"check_in_date\":\"2026-12-19\",\"check_out_date\":\"2026-12-20\",\"city\":\"Helsinki\",\"room_capacity_adults\":2},\"total\":134,\"offset\":0,\"next_offset\":3}],\"estimates\":[{\"status\":\"ok\",\"preselection_only\":true,\"mode\":\"walk\",\"origin_ids\":[\"station_helsinki_central\"],\"destination_ids\":[\"hel_stay_loc_001\",\"hel_stay_loc_002\",\"hel_stay_loc_003\"],\"cells\":[[{\"distance_m\":9518,\"duration_seconds\":6747.0},{\"distance_m\":11023,\"duration_seconds\":7237.0},{\"distance_m\":898,\"duration_seconds\":655.0}]],\"evidence_seq\":52}]}"
      }
    ],
    "max_tokens": 3000,
    "stream": false,
    "temperature": 0.0,
    "response_format": {
      "type": "json_schema",
      "json_schema": {
        "name": "result",
        "strict": true,
        "schema": {
          "type": "object",
          "properties": {
            "status": {
              "type": "string",
              "enum": [
                "completed",
                "insufficient_data"
              ]
            },
            "decision": {
              "anyOf": [
                {
                  "type": "object",
                  "properties": {
                    "offer_id": {
                      "type": "string",
                      "minLength": 1,
                      "maxLength": 128
                    },
                    "rooms": {
                      "type": "integer",
                      "minimum": 1
                    }
                  },
                  "required": [
                    "offer_id",
                    "rooms"
                  ],
                  "additionalProperties": false
                },
                {
                  "type": "null"
                }
              ]
            },
            "unresolved": {
              "type": "array",
              "items": {
                "type": "string",
                "minLength": 1
              },
              "maxItems": 5
            }
          },
          "required": [
            "status",
            "decision",
            "unresolved"
          ],
          "additionalProperties": false
        }
      }
    },
    "provider": {
      "order": [
        "openai"
      ],
      "only": [
        "openai"
      ],
      "require_parameters": true,
      "allow_fallbacks": false
    }
  },
  "output": [
    {
      "role": "assistant",
      "content": "{\"status\":\"completed\",\"decision\":{\"offer_id\":\"hel_stay_003\",\"rooms\":1},\"unresolved\":[\"availability_status for all offers is unknown\"]}"
    }
  ]
}
```

</details>

<details><summary>Вызов 7 | activities_search | seq 63/64</summary>

```json
{
  "payload": {
    "model": "openai/gpt-4.1",
    "messages": [
      {
        "role": "system",
        "content": "Search this stage only. Use total and next_offset or change optional filters for diverse results. For places prefer tag to exact category. Matrices use physical IDs and are estimates. Two turns, up to six calls total. Skip repeated searches. Finish without a recap."
      },
      {
        "role": "user",
        "content": "{\"request_version\": 1, \"request\": {\"schema_version\": \"0.2.0\", \"snapshot_id\": \"helsinki_2026_12_19\", \"is_template\": false, \"timezone\": \"Europe/Helsinki\", \"id\": \"helsinki_smoke_01\", \"origin_city\": \"Tampere\", \"destination_city\": \"Helsinki\", \"start_date\": \"2026-12-19\", \"end_date\": \"2026-12-20\", \"adults\": 2, \"nights\": 1, \"currency\": \"EUR\", \"preferences\": {\"pace\": \"normal\", \"interests\": [\"museums\", \"architecture\", \"city center\", \"affordable cafes\", \"walking\"]}, \"constraints\": {\"required_place_ids\": [], \"max_walking_minutes_per_day\": null, \"min_departure_buffer_minutes\": 20, \"min_rest_minutes_per_night\": 360, \"min_visit_minutes_per_day\": 0, \"required_meals\": [], \"luggage_required\": false, \"activities_on_both_dates\": true, \"meals_on_both_dates\": true, \"rest_required\": false}, \"notes\": \"Development only. Build one complete Tampere–Helsinki–Tampere plan for two adults, one room for one night, with a meal or café visit and cultural activity on both dates. Prefer central museums, architecture, affordable cafés and walking. No islands or luggage services are mandatory. There are no hidden preferences.\", \"budget_minor\": 60000}, \"snapshot_policy\": \"helsinki_snapshot_v1\", \"revealed_preferences\": {}, \"answers\": {}, \"decisions\": {}, \"policy\": \"Frozen lodging quotes including Genius. Cafes walk-in, estimated prices. Unknown hours remain unknown.\", \"state\": {\"version\": 2, \"arrival\": \"2026-12-19T08:59:00+02:00\", \"departure\": \"2026-12-20T15:00:00+02:00\", \"terminal_in\": \"station_helsinki_central\", \"terminal_out\": \"station_helsinki_central\", \"cutoff\": \"2026-12-20T14:40:00+02:00\", \"buffer_minutes\": 20, \"stay_location\": \"hel_stay_loc_003\", \"check_in_from\": \"2026-12-19T14:00:00+02:00\", \"check_out_until\": \"2026-12-20T12:00:00+02:00\", \"rest_minutes_per_night\": 360, \"remaining_minor\": 29240, \"currency\": \"EUR\", \"walking_minutes\": {}, \"transport\": {\"outbound_id\": \"hel_transport_009\", \"return_id\": \"hel_transport_069\"}, \"stay\": {\"offer_id\": \"hel_stay_003\", \"rooms\": 1}, \"return_mode\": null, \"obligations\": [[\"missing_check_in\", \"check_in\", []], [\"missing_check_out\", \"check_out\", []], [\"insufficient_rest\", \"360\", [\"2026-12-19\"]], [\"daily_visit_missing\", \"Include a visit on 2026-12-19\", [\"activities\"]], [\"daily_meal_missing\", \"Include a meal on 2026-12-19\", [\"activities\"]], [\"daily_visit_missing\", \"Include a visit on 2026-12-20\", [\"activities\"]], [\"daily_meal_missing\", \"Include a meal on 2026-12-20\", [\"activities\"]]], \"potential_gaps\": [[\"station_helsinki_central\", \"2026-12-19T08:59:00+02:00\", \"2026-12-20T14:40:00+02:00\"]], \"ordered_stops\": []}, \"optimistic_meal_reserves_excluding_travel\": {\"2026-12-19/any\": {\"minutes\": 30, \"group_minor\": 1330}, \"2026-12-20/any\": {\"minutes\": 30, \"group_minor\": 1330}}, \"stage\": \"activities\", \"goal\": \"Order visits, check_in, overnight rest, check_out and required baggage operations. Use each hotel anchor once. Rest in the occupied room must reach midnight. Cover required dates and places. Leave time and money for meals on required dates. Choose distinct meaningful keys other than 'return'. Use at least catalog minutes. mode is incoming, return_mode is the last leg to the departure terminal. Do not include meals yet.\", \"revision\": null}"
      }
    ],
    "max_tokens": 3000,
    "stream": false,
    "temperature": 0.0,
    "tools": [
      {
        "type": "function",
        "function": {
          "name": "search_places",
          "description": "Search saved facts; ordinary filters match exact values. Supported filters: city, category, booking_required, ticket_required, id, tag. Use category for the exact full saved value, for example \"museum; art; painting\". Use tag for one component, for example \"museum\". Model page size is capped at 3. Use next_offset to continue. Start with {} or one documented filter when unsure; never invent fields or translate saved values.",
          "parameters": {
            "type": "object",
            "properties": {
              "filters_json": {
                "type": "string",
                "description": "JSON object of optional exact filters. Use {} to browse."
              },
              "offset": {
                "type": "integer",
                "minimum": 0
              },
              "limit": {
                "type": "integer",
                "minimum": 1,
                "maximum": 20
              }
            },
            "required": [
              "filters_json",
              "offset",
              "limit"
            ],
            "additionalProperties": false
          },
          "strict": true
        }
      },
      {
        "type": "function",
        "function": {
          "name": "get_item",
          "description": "Get one uniquely identified catalog object. For lodging pass the offer_id from search_stays as id. The location_id identifies a physical point for route tools.",
          "parameters": {
            "type": "object",
            "properties": {
              "id": {
                "type": "string"
              }
            },
            "required": [
              "id"
            ],
            "additionalProperties": false
          },
          "strict": true
        }
      },
      {
        "type": "function",
        "function": {
          "name": "get_route_matrix",
          "description": "Undated shortlist only. At most 64 pairs. No saved routes.",
          "parameters": {
            "type": "object",
            "properties": {
              "origin_ids": {
                "type": "array",
                "items": {
                  "type": "string",
                  "minLength": 1,
                  "maxLength": 128
                },
                "minItems": 1,
                "maxItems": 8
              },
              "destination_ids": {
                "type": "array",
                "items": {
                  "type": "string",
                  "minLength": 1,
                  "maxLength": 128
                },
                "minItems": 1,
                "maxItems": 8
              },
              "mode": {
                "type": "string",
                "enum": [
                  "walk",
                  "car"
                ]
              }
            },
            "required": [
              "origin_ids",
              "destination_ids",
              "mode"
            ],
            "additionalProperties": false
          },
          "strict": true
        }
      }
    ],
    "provider": {
      "order": [
        "openai"
      ],
      "only": [
        "openai"
      ],
      "require_parameters": true,
      "allow_fallbacks": false
    }
  },
  "output": [
    {
      "type": "function_call",
      "name": "search_places",
      "arguments": "{\"filters_json\":\"{\\\"city\\\":\\\"Helsinki\\\",\\\"tag\\\":\\\"museum\\\"}\",\"offset\":0,\"limit\":3}",
      "call_id": "call_3V1ktlH8pW73M6f87J3n7H0K"
    },
    {
      "type": "function_call",
      "name": "search_places",
      "arguments": "{\"filters_json\":\"{\\\"city\\\":\\\"Helsinki\\\",\\\"tag\\\":\\\"architecture\\\"}\",\"offset\":0,\"limit\":3}",
      "call_id": "call_UDeYMnQsGjtgcgmW4X1UYSsy"
    }
  ]
}
```

</details>

<details><summary>Вызов 8 | activities_search | seq 74/75</summary>

```json
{
  "payload": {
    "model": "openai/gpt-4.1",
    "messages": [
      {
        "role": "system",
        "content": "Search this stage only. Use total and next_offset or change optional filters for diverse results. For places prefer tag to exact category. Matrices use physical IDs and are estimates. Two turns, up to six calls total. Skip repeated searches. Finish without a recap."
      },
      {
        "role": "user",
        "content": "{\"request_version\": 1, \"request\": {\"schema_version\": \"0.2.0\", \"snapshot_id\": \"helsinki_2026_12_19\", \"is_template\": false, \"timezone\": \"Europe/Helsinki\", \"id\": \"helsinki_smoke_01\", \"origin_city\": \"Tampere\", \"destination_city\": \"Helsinki\", \"start_date\": \"2026-12-19\", \"end_date\": \"2026-12-20\", \"adults\": 2, \"nights\": 1, \"currency\": \"EUR\", \"preferences\": {\"pace\": \"normal\", \"interests\": [\"museums\", \"architecture\", \"city center\", \"affordable cafes\", \"walking\"]}, \"constraints\": {\"required_place_ids\": [], \"max_walking_minutes_per_day\": null, \"min_departure_buffer_minutes\": 20, \"min_rest_minutes_per_night\": 360, \"min_visit_minutes_per_day\": 0, \"required_meals\": [], \"luggage_required\": false, \"activities_on_both_dates\": true, \"meals_on_both_dates\": true, \"rest_required\": false}, \"notes\": \"Development only. Build one complete Tampere–Helsinki–Tampere plan for two adults, one room for one night, with a meal or café visit and cultural activity on both dates. Prefer central museums, architecture, affordable cafés and walking. No islands or luggage services are mandatory. There are no hidden preferences.\", \"budget_minor\": 60000}, \"snapshot_policy\": \"helsinki_snapshot_v1\", \"revealed_preferences\": {}, \"answers\": {}, \"decisions\": {}, \"policy\": \"Frozen lodging quotes including Genius. Cafes walk-in, estimated prices. Unknown hours remain unknown.\", \"state\": {\"version\": 2, \"arrival\": \"2026-12-19T08:59:00+02:00\", \"departure\": \"2026-12-20T15:00:00+02:00\", \"terminal_in\": \"station_helsinki_central\", \"terminal_out\": \"station_helsinki_central\", \"cutoff\": \"2026-12-20T14:40:00+02:00\", \"buffer_minutes\": 20, \"stay_location\": \"hel_stay_loc_003\", \"check_in_from\": \"2026-12-19T14:00:00+02:00\", \"check_out_until\": \"2026-12-20T12:00:00+02:00\", \"rest_minutes_per_night\": 360, \"remaining_minor\": 29240, \"currency\": \"EUR\", \"walking_minutes\": {}, \"transport\": {\"outbound_id\": \"hel_transport_009\", \"return_id\": \"hel_transport_069\"}, \"stay\": {\"offer_id\": \"hel_stay_003\", \"rooms\": 1}, \"return_mode\": null, \"obligations\": [[\"missing_check_in\", \"check_in\", []], [\"missing_check_out\", \"check_out\", []], [\"insufficient_rest\", \"360\", [\"2026-12-19\"]], [\"daily_visit_missing\", \"Include a visit on 2026-12-19\", [\"activities\"]], [\"daily_meal_missing\", \"Include a meal on 2026-12-19\", [\"activities\"]], [\"daily_visit_missing\", \"Include a visit on 2026-12-20\", [\"activities\"]], [\"daily_meal_missing\", \"Include a meal on 2026-12-20\", [\"activities\"]]], \"potential_gaps\": [[\"station_helsinki_central\", \"2026-12-19T08:59:00+02:00\", \"2026-12-20T14:40:00+02:00\"]], \"ordered_stops\": []}, \"optimistic_meal_reserves_excluding_travel\": {\"2026-12-19/any\": {\"minutes\": 30, \"group_minor\": 1330}, \"2026-12-20/any\": {\"minutes\": 30, \"group_minor\": 1330}}, \"stage\": \"activities\", \"goal\": \"Order visits, check_in, overnight rest, check_out and required baggage operations. Use each hotel anchor once. Rest in the occupied room must reach midnight. Cover required dates and places. Leave time and money for meals on required dates. Choose distinct meaningful keys other than 'return'. Use at least catalog minutes. mode is incoming, return_mode is the last leg to the departure terminal. Do not include meals yet.\", \"revision\": null}"
      },
      {
        "role": "assistant",
        "content": null,
        "tool_calls": [
          {
            "id": "call_3V1ktlH8pW73M6f87J3n7H0K",
            "type": "function",
            "function": {
              "name": "search_places",
              "arguments": "{\"filters_json\":\"{\\\"city\\\":\\\"Helsinki\\\",\\\"tag\\\":\\\"museum\\\"}\",\"offset\":0,\"limit\":3}"
            }
          },
          {
            "id": "call_UDeYMnQsGjtgcgmW4X1UYSsy",
            "type": "function",
            "function": {
              "name": "search_places",
              "arguments": "{\"filters_json\":\"{\\\"city\\\":\\\"Helsinki\\\",\\\"tag\\\":\\\"architecture\\\"}\",\"offset\":0,\"limit\":3}"
            }
          }
        ]
      },
      {
        "role": "tool",
        "tool_call_id": "call_3V1ktlH8pW73M6f87J3n7H0K",
        "content": "{\"total\":22,\"offset\":0,\"next_offset\":3,\"filters\":{\"city\":\"Helsinki\",\"tag\":\"museum\"},\"query_id\":\"be3954420f239d2e0b1af105ec8443b15bbba2789b3ceaebec5a9c60ab0128b8\",\"items\":[{\"id\":\"hel_place_001\",\"name\":\"Ateneum Art Museum\",\"price\":{\"amount\":\"23.00 EUR/adult\",\"kind\":\"listed\",\"mandatory_fees_included\":null,\"group\":\"46.00 EUR/group (2 adults)\"},\"location_id\":\"hel_place_001\",\"opening_hours\":{\"2026-12-19\":[[\"2026-12-19T10:00:00+02:00\",\"2026-12-19T17:00:00+02:00\"]],\"2026-12-20\":[[\"2026-12-20T10:00:00+02:00\",\"2026-12-20T17:00:00+02:00\"]]},\"duration_minutes\":90,\"category\":\"museum; art; painting\",\"ticket_required\":true,\"booking_required\":false,\"availability_status\":\"unknown\",\"tags\":[\"museum\",\"art\",\"painting\"],\"description\":\"One of Finland's major collections of classical art, featuring works by Akseli Gallen-Kallela, Helene Schjerfbeck and other prominent artists. Explores Finnish cultural identity, national romanticism and the development of visual arts.\"},{\"id\":\"hel_place_002\",\"name\":\"Kiasma Museum of Contemporary Art\",\"price\":{\"amount\":\"23.00 EUR/adult\",\"kind\":\"listed\",\"mandatory_fees_included\":null,\"group\":\"46.00 EUR/group (2 adults)\"},\"location_id\":\"hel_place_002\",\"opening_hours\":{\"2026-12-19\":[[\"2026-12-19T10:00:00+02:00\",\"2026-12-19T17:00:00+02:00\"]],\"2026-12-20\":[[\"2026-12-20T10:00:00+02:00\",\"2026-12-20T17:00:00+02:00\"]]},\"duration_minutes\":90,\"category\":\"museum; art; contemporary_art\",\"ticket_required\":true,\"booking_required\":false,\"availability_status\":\"unknown\",\"tags\":[\"museum\",\"art\",\"contemporary_art\"],\"description\":\"Finnish and international contemporary art, multimedia installations, video art and experimental exhibitions. The building, designed by Steven Holl, features unconventional geometry, curved interiors and distinctive natural lighting.\"},{\"id\":\"hel_place_003\",\"name\":\"Amos Rex\",\"price\":{\"amount\":\"22.00 EUR/adult\",\"kind\":\"listed\",\"mandatory_fees_included\":null,\"group\":\"44.00 EUR/group (2 adults)\"},\"location_id\":\"hel_place_003\",\"opening_hours\":{\"2026-12-19\":[[\"2026-12-19T11:00:00+02:00\",\"2026-12-19T17:00:00+02:00\"]],\"2026-12-20\":[[\"2026-12-20T11:00:00+02:00\",\"2026-12-20T17:00:00+02:00\"]]},\"duration_minutes\":90,\"category\":\"museum; art; contemporary_art\",\"ticket_required\":true,\"booking_required\":false,\"availability_status\":\"unknown\",\"tags\":[\"museum\",\"art\",\"contemporary_art\"],\"description\":\"Experimental contemporary art, immersive installations and digital exhibitions. Underground exhibition halls and sculptural domes in Lasipalatsi Square combine art with innovative urban architecture.\"}]}"
      },
      {
        "role": "tool",
        "tool_call_id": "call_UDeYMnQsGjtgcgmW4X1UYSsy",
        "content": "{\"total\":10,\"offset\":0,\"next_offset\":3,\"filters\":{\"city\":\"Helsinki\",\"tag\":\"architecture\"},\"query_id\":\"d4f11c699502675a9232035622d81e158d5c24b4275ec815212a4f2d506af704\",\"items\":[{\"id\":\"hel_place_007\",\"name\":\"Villa Hakasalmi\",\"price\":{\"amount\":\"17.00 EUR/adult\",\"kind\":\"listed\",\"mandatory_fees_included\":null,\"group\":\"34.00 EUR/group (2 adults)\"},\"location_id\":\"hel_place_007\",\"opening_hours\":{\"2026-12-19\":[[\"2026-12-19T11:00:00+02:00\",\"2026-12-19T17:00:00+02:00\"]],\"2026-12-20\":[[\"2026-12-20T11:00:00+02:00\",\"2026-12-20T17:00:00+02:00\"]]},\"duration_minutes\":60,\"category\":\"museum; history; architecture; temporary_exhibition\",\"ticket_required\":true,\"booking_required\":false,\"availability_status\":\"unknown\",\"tags\":[\"museum\",\"history\",\"architecture\",\"temporary_exhibition\"],\"description\":\"A nineteenth-century villa associated with Aurora Karamzin. Temporary exhibitions explore Helsinki's urban culture, photography, social history and everyday life across generations.\"},{\"id\":\"hel_place_013\",\"name\":\"Helsinki Winter Garden\",\"price\":{\"amount\":\"0.00 EUR/adult\",\"kind\":\"free\",\"mandatory_fees_included\":true,\"group\":\"0.00 EUR/group (2 adults)\"},\"location_id\":\"hel_place_013\",\"opening_hours\":{\"2026-12-19\":[[\"2026-12-19T10:00:00+02:00\",\"2026-12-19T16:00:00+02:00\"]],\"2026-12-20\":[[\"2026-12-20T10:00:00+02:00\",\"2026-12-20T16:00:00+02:00\"]]},\"duration_minutes\":45,\"category\":\"garden; plants; architecture\",\"ticket_required\":false,\"booking_required\":false,\"availability_status\":\"unknown\",\"tags\":[\"garden\",\"plants\",\"architecture\"],\"description\":\"Historical greenhouses containing tropical plants, palms, cacti and other botanical collections. Offers a peaceful indoor environment for botanical exploration, relaxation and photography.\"},{\"id\":\"hel_place_014\",\"name\":\"Oodi Central Library\",\"price\":{\"amount\":\"0.00 EUR/adult\",\"kind\":\"free\",\"mandatory_fees_included\":true,\"group\":\"0.00 EUR/group (2 adults)\"},\"location_id\":\"hel_place_014\",\"opening_hours\":{\"2026-12-19\":[[\"2026-12-19T10:00:00+02:00\",\"2026-12-19T20:00:00+02:00\"]],\"2026-12-20\":[[\"2026-12-20T10:00:00+02:00\",\"2026-12-20T20:00:00+02:00\"]]},\"duration_minutes\":45,\"category\":\"library; architecture; culture\",\"ticket_required\":false,\"booking_required\":false,\"availability_status\":\"unknown\",\"tags\":[\"library\",\"architecture\",\"culture\"],\"description\":\"A contemporary public library with a distinctive curved wooden facade. Combines reading areas, creative workshops, recording studios and collaborative public spaces, reflecting modern Nordic architecture and social design.\"}]}"
      }
    ],
    "max_tokens": 3000,
    "stream": false,
    "temperature": 0.0,
    "tools": [
      {
        "type": "function",
        "function": {
          "name": "search_places",
          "description": "Search saved facts; ordinary filters match exact values. Supported filters: city, category, booking_required, ticket_required, id, tag. Use category for the exact full saved value, for example \"museum; art; painting\". Use tag for one component, for example \"museum\". Model page size is capped at 3. Use next_offset to continue. Start with {} or one documented filter when unsure; never invent fields or translate saved values.",
          "parameters": {
            "type": "object",
            "properties": {
              "filters_json": {
                "type": "string",
                "description": "JSON object of optional exact filters. Use {} to browse."
              },
              "offset": {
                "type": "integer",
                "minimum": 0
              },
              "limit": {
                "type": "integer",
                "minimum": 1,
                "maximum": 20
              }
            },
            "required": [
              "filters_json",
              "offset",
              "limit"
            ],
            "additionalProperties": false
          },
          "strict": true
        }
      },
      {
        "type": "function",
        "function": {
          "name": "get_item",
          "description": "Get one uniquely identified catalog object. For lodging pass the offer_id from search_stays as id. The location_id identifies a physical point for route tools.",
          "parameters": {
            "type": "object",
            "properties": {
              "id": {
                "type": "string"
              }
            },
            "required": [
              "id"
            ],
            "additionalProperties": false
          },
          "strict": true
        }
      },
      {
        "type": "function",
        "function": {
          "name": "get_route_matrix",
          "description": "Undated shortlist only. At most 64 pairs. No saved routes.",
          "parameters": {
            "type": "object",
            "properties": {
              "origin_ids": {
                "type": "array",
                "items": {
                  "type": "string",
                  "minLength": 1,
                  "maxLength": 128
                },
                "minItems": 1,
                "maxItems": 8
              },
              "destination_ids": {
                "type": "array",
                "items": {
                  "type": "string",
                  "minLength": 1,
                  "maxLength": 128
                },
                "minItems": 1,
                "maxItems": 8
              },
              "mode": {
                "type": "string",
                "enum": [
                  "walk",
                  "car"
                ]
              }
            },
            "required": [
              "origin_ids",
              "destination_ids",
              "mode"
            ],
            "additionalProperties": false
          },
          "strict": true
        }
      }
    ],
    "provider": {
      "order": [
        "openai"
      ],
      "only": [
        "openai"
      ],
      "require_parameters": true,
      "allow_fallbacks": false
    }
  },
  "output": [
    {
      "role": "assistant",
      "content": "Here are central Helsinki options for museums and architecture, all walkable and open on both 19 and 20 December 2026:\n\n**Museums:**\n1. **Ateneum Art Museum** – Finnish classical art, 10:00–17:00, €46/2 adults, 90 min.\n2. **Kiasma Museum of Contemporary Art** – Contemporary art, striking architecture, 10:00–17:00, €46/2 adults, 90 min.\n3. **Amos Rex** – Experimental art, underground halls, 11:00–17:00, €44/2 adults, 90 min.\n\n**Architecture & Culture:**\n1. **Villa Hakasalmi** – 19th-century villa, Helsinki history, 11:00–17:00, €34/2 adults, 60 min.\n2. **Helsinki Winter Garden** – Historic greenhouses, free, 10:00–16:00, 45 min.\n3. **Oodi Central Library** – Modern Nordic architecture, free, 10:00–20:00, 45 min.\n\nAll are centrally located and suitable for walking. Let me know if you want to prioritize any for your itinerary or need more options."
    }
  ]
}
```

</details>

<details><summary>Вызов 9 | activities | seq 78/79</summary>

```json
{
  "payload": {
    "model": "openai/gpt-4.1",
    "messages": [
      {
        "role": "system",
        "content": "Choose only the current stage from shown offers. Never generate transfers, exact times or route IDs. Respect previous choices and pending obligations. Use confirmed hours and quoted group costs. Unknowns remain uncertain. If impossible, return insufficient_data with null decision and a reason."
      },
      {
        "role": "user",
        "content": "{\"request_version\":1,\"request\":{\"schema_version\":\"0.2.0\",\"snapshot_id\":\"helsinki_2026_12_19\",\"is_template\":false,\"timezone\":\"Europe/Helsinki\",\"id\":\"helsinki_smoke_01\",\"origin_city\":\"Tampere\",\"destination_city\":\"Helsinki\",\"start_date\":\"2026-12-19\",\"end_date\":\"2026-12-20\",\"adults\":2,\"nights\":1,\"currency\":\"EUR\",\"preferences\":{\"pace\":\"normal\",\"interests\":[\"museums\",\"architecture\",\"city center\",\"affordable cafes\",\"walking\"]},\"constraints\":{\"required_place_ids\":[],\"max_walking_minutes_per_day\":null,\"min_departure_buffer_minutes\":20,\"min_rest_minutes_per_night\":360,\"min_visit_minutes_per_day\":0,\"required_meals\":[],\"luggage_required\":false,\"activities_on_both_dates\":true,\"meals_on_both_dates\":true,\"rest_required\":false},\"notes\":\"Development only. Build one complete Tampere–Helsinki–Tampere plan for two adults, one room for one night, with a meal or café visit and cultural activity on both dates. Prefer central museums, architecture, affordable cafés and walking. No islands or luggage services are mandatory. There are no hidden preferences.\",\"budget_minor\":60000},\"snapshot_policy\":\"helsinki_snapshot_v1\",\"revealed_preferences\":{},\"answers\":{},\"decisions\":{},\"policy\":\"Frozen lodging quotes including Genius. Cafes walk-in, estimated prices. Unknown hours remain unknown.\",\"state\":{\"version\":2,\"arrival\":\"2026-12-19T08:59:00+02:00\",\"departure\":\"2026-12-20T15:00:00+02:00\",\"terminal_in\":\"station_helsinki_central\",\"terminal_out\":\"station_helsinki_central\",\"cutoff\":\"2026-12-20T14:40:00+02:00\",\"buffer_minutes\":20,\"stay_location\":\"hel_stay_loc_003\",\"check_in_from\":\"2026-12-19T14:00:00+02:00\",\"check_out_until\":\"2026-12-20T12:00:00+02:00\",\"rest_minutes_per_night\":360,\"remaining_minor\":29240,\"currency\":\"EUR\",\"walking_minutes\":{},\"transport\":{\"outbound_id\":\"hel_transport_009\",\"return_id\":\"hel_transport_069\"},\"stay\":{\"offer_id\":\"hel_stay_003\",\"rooms\":1},\"return_mode\":null,\"obligations\":[[\"missing_check_in\",\"check_in\",[]],[\"missing_check_out\",\"check_out\",[]],[\"insufficient_rest\",\"360\",[\"2026-12-19\"]],[\"daily_visit_missing\",\"Include a visit on 2026-12-19\",[\"activities\"]],[\"daily_meal_missing\",\"Include a meal on 2026-12-19\",[\"activities\"]],[\"daily_visit_missing\",\"Include a visit on 2026-12-20\",[\"activities\"]],[\"daily_meal_missing\",\"Include a meal on 2026-12-20\",[\"activities\"]]],\"potential_gaps\":[[\"station_helsinki_central\",\"2026-12-19T08:59:00+02:00\",\"2026-12-20T14:40:00+02:00\"]],\"ordered_stops\":[]},\"optimistic_meal_reserves_excluding_travel\":{\"2026-12-19/any\":{\"minutes\":30,\"group_minor\":1330},\"2026-12-20/any\":{\"minutes\":30,\"group_minor\":1330}},\"stage\":\"activities\",\"goal\":\"Order visits, check_in, overnight rest, check_out and required baggage operations. Use each hotel anchor once. Rest in the occupied room must reach midnight. Cover required dates and places. Leave time and money for meals on required dates. Choose distinct meaningful keys other than 'return'. Use at least catalog minutes. mode is incoming, return_mode is the last leg to the departure terminal. Do not include meals yet.\",\"revision\":null,\"offers\":[{\"id\":\"hel_place_001\",\"name\":\"Ateneum Art Museum\",\"price\":{\"amount\":\"23.00 EUR/adult\",\"kind\":\"listed\",\"mandatory_fees_included\":null,\"group\":\"46.00 EUR/group (2 adults)\"},\"location_id\":\"hel_place_001\",\"opening_hours\":{\"2026-12-19\":[[\"2026-12-19T10:00:00+02:00\",\"2026-12-19T17:00:00+02:00\"]],\"2026-12-20\":[[\"2026-12-20T10:00:00+02:00\",\"2026-12-20T17:00:00+02:00\"]]},\"duration_minutes\":90,\"category\":\"museum; art; painting\",\"ticket_required\":true,\"booking_required\":false,\"availability_status\":\"unknown\",\"tags\":[\"museum\",\"art\",\"painting\"],\"description\":\"One of Finland's major collections of classical art, featuring works by Akseli Gallen-Kallela, Helene Schjerfbeck and other prominent artists. Explores Finnish cultural identity, national romanticism and the development of visual arts.\",\"evidence_seq\":69},{\"id\":\"hel_place_002\",\"name\":\"Kiasma Museum of Contemporary Art\",\"price\":{\"amount\":\"23.00 EUR/adult\",\"kind\":\"listed\",\"mandatory_fees_included\":null,\"group\":\"46.00 EUR/group (2 adults)\"},\"location_id\":\"hel_place_002\",\"opening_hours\":{\"2026-12-19\":[[\"2026-12-19T10:00:00+02:00\",\"2026-12-19T17:00:00+02:00\"]],\"2026-12-20\":[[\"2026-12-20T10:00:00+02:00\",\"2026-12-20T17:00:00+02:00\"]]},\"duration_minutes\":90,\"category\":\"museum; art; contemporary_art\",\"ticket_required\":true,\"booking_required\":false,\"availability_status\":\"unknown\",\"tags\":[\"museum\",\"art\",\"contemporary_art\"],\"description\":\"Finnish and international contemporary art, multimedia installations, video art and experimental exhibitions. The building, designed by Steven Holl, features unconventional geometry, curved interiors and distinctive natural lighting.\",\"evidence_seq\":69},{\"id\":\"hel_place_003\",\"name\":\"Amos Rex\",\"price\":{\"amount\":\"22.00 EUR/adult\",\"kind\":\"listed\",\"mandatory_fees_included\":null,\"group\":\"44.00 EUR/group (2 adults)\"},\"location_id\":\"hel_place_003\",\"opening_hours\":{\"2026-12-19\":[[\"2026-12-19T11:00:00+02:00\",\"2026-12-19T17:00:00+02:00\"]],\"2026-12-20\":[[\"2026-12-20T11:00:00+02:00\",\"2026-12-20T17:00:00+02:00\"]]},\"duration_minutes\":90,\"category\":\"museum; art; contemporary_art\",\"ticket_required\":true,\"booking_required\":false,\"availability_status\":\"unknown\",\"tags\":[\"museum\",\"art\",\"contemporary_art\"],\"description\":\"Experimental contemporary art, immersive installations and digital exhibitions. Underground exhibition halls and sculptural domes in Lasipalatsi Square combine art with innovative urban architecture.\",\"evidence_seq\":69},{\"id\":\"hel_place_007\",\"name\":\"Villa Hakasalmi\",\"price\":{\"amount\":\"17.00 EUR/adult\",\"kind\":\"listed\",\"mandatory_fees_included\":null,\"group\":\"34.00 EUR/group (2 adults)\"},\"location_id\":\"hel_place_007\",\"opening_hours\":{\"2026-12-19\":[[\"2026-12-19T11:00:00+02:00\",\"2026-12-19T17:00:00+02:00\"]],\"2026-12-20\":[[\"2026-12-20T11:00:00+02:00\",\"2026-12-20T17:00:00+02:00\"]]},\"duration_minutes\":60,\"category\":\"museum; history; architecture; temporary_exhibition\",\"ticket_required\":true,\"booking_required\":false,\"availability_status\":\"unknown\",\"tags\":[\"museum\",\"history\",\"architecture\",\"temporary_exhibition\"],\"description\":\"A nineteenth-century villa associated with Aurora Karamzin. Temporary exhibitions explore Helsinki's urban culture, photography, social history and everyday life across generations.\",\"evidence_seq\":73},{\"id\":\"hel_place_013\",\"name\":\"Helsinki Winter Garden\",\"price\":{\"amount\":\"0.00 EUR/adult\",\"kind\":\"free\",\"mandatory_fees_included\":true,\"group\":\"0.00 EUR/group (2 adults)\"},\"location_id\":\"hel_place_013\",\"opening_hours\":{\"2026-12-19\":[[\"2026-12-19T10:00:00+02:00\",\"2026-12-19T16:00:00+02:00\"]],\"2026-12-20\":[[\"2026-12-20T10:00:00+02:00\",\"2026-12-20T16:00:00+02:00\"]]},\"duration_minutes\":45,\"category\":\"garden; plants; architecture\",\"ticket_required\":false,\"booking_required\":false,\"availability_status\":\"unknown\",\"tags\":[\"garden\",\"plants\",\"architecture\"],\"description\":\"Historical greenhouses containing tropical plants, palms, cacti and other botanical collections. Offers a peaceful indoor environment for botanical exploration, relaxation and photography.\",\"evidence_seq\":73},{\"id\":\"hel_place_014\",\"name\":\"Oodi Central Library\",\"price\":{\"amount\":\"0.00 EUR/adult\",\"kind\":\"free\",\"mandatory_fees_included\":true,\"group\":\"0.00 EUR/group (2 adults)\"},\"location_id\":\"hel_place_014\",\"opening_hours\":{\"2026-12-19\":[[\"2026-12-19T10:00:00+02:00\",\"2026-12-19T20:00:00+02:00\"]],\"2026-12-20\":[[\"2026-12-20T10:00:00+02:00\",\"2026-12-20T20:00:00+02:00\"]]},\"duration_minutes\":45,\"category\":\"library; architecture; culture\",\"ticket_required\":false,\"booking_required\":false,\"availability_status\":\"unknown\",\"tags\":[\"library\",\"architecture\",\"culture\"],\"description\":\"A contemporary public library with a distinctive curved wooden facade. Combines reading areas, creative workshops, recording studios and collaborative public spaces, reflecting modern Nordic architecture and social design.\",\"evidence_seq\":73}],\"searches\":[{\"tool\":\"search_places\",\"seq\":69,\"filters\":{\"city\":\"Helsinki\",\"tag\":\"museum\"},\"total\":22,\"offset\":0,\"next_offset\":3},{\"tool\":\"search_places\",\"seq\":73,\"filters\":{\"city\":\"Helsinki\",\"tag\":\"architecture\"},\"total\":10,\"offset\":0,\"next_offset\":3}],\"estimates\":[]}"
      }
    ],
    "max_tokens": 3000,
    "stream": false,
    "temperature": 0.0,
    "response_format": {
      "type": "json_schema",
      "json_schema": {
        "name": "result",
        "strict": true,
        "schema": {
          "type": "object",
          "properties": {
            "status": {
              "type": "string",
              "enum": [
                "completed",
                "insufficient_data"
              ]
            },
            "decision": {
              "anyOf": [
                {
                  "type": "object",
                  "properties": {
                    "stops": {
                      "type": "array",
                      "items": {
                        "anyOf": [
                          {
                            "type": "object",
                            "properties": {
                              "kind": {
                                "type": "string",
                                "enum": [
                                  "visit"
                                ]
                              },
                              "key": {
                                "type": "string",
                                "minLength": 1,
                                "maxLength": 128
                              },
                              "day": {
                                "type": "string",
                                "minLength": 1,
                                "description": "Local YYYY-MM-DD"
                              },
                              "minutes": {
                                "type": "integer",
                                "minimum": 1
                              },
                              "mode": {
                                "type": "string",
                                "enum": [
                                  "walk",
                                  "public_transport",
                                  "car"
                                ]
                              },
                              "offer_id": {
                                "type": "string",
                                "minLength": 1,
                                "maxLength": 128
                              },
                              "booking_id": {
                                "anyOf": [
                                  {
                                    "type": "string",
                                    "minLength": 1,
                                    "maxLength": 128
                                  },
                                  {
                                    "type": "null"
                                  }
                                ]
                              }
                            },
                            "required": [
                              "kind",
                              "key",
                              "day",
                              "minutes",
                              "mode",
                              "offer_id",
                              "booking_id"
                            ],
                            "additionalProperties": false
                          },
                          {
                            "type": "object",
                            "properties": {
                              "kind": {
                                "type": "string",
                                "enum": [
                                  "check_in",
                                  "check_out",
                                  "rest",
                                  "luggage_drop",
                                  "luggage_pickup"
                                ]
                              },
                              "key": {
                                "type": "string",
                                "minLength": 1,
                                "maxLength": 128
                              },
                              "day": {
                                "type": "string",
                                "minLength": 1,
                                "description": "Local YYYY-MM-DD"
                              },
                              "minutes": {
                                "type": "integer",
                                "minimum": 1
                              },
                              "mode": {
                                "type": "string",
                                "enum": [
                                  "walk",
                                  "public_transport",
                                  "car"
                                ]
                              }
                            },
                            "required": [
                              "kind",
                              "key",
                              "day",
                              "minutes",
                              "mode"
                            ],
                            "additionalProperties": false
                          }
                        ]
                      },
                      "maxItems": 20
                    },
                    "return_mode": {
                      "type": "string",
                      "enum": [
                        "walk",
                        "public_transport",
                        "car"
                      ]
                    }
                  },
                  "required": [
                    "stops",
                    "return_mode"
                  ],
                  "additionalProperties": false
                },
                {
                  "type": "null"
                }
              ]
            },
            "unresolved": {
              "type": "array",
              "items": {
                "type": "string",
                "minLength": 1
              },
              "maxItems": 5
            }
          },
          "required": [
            "status",
            "decision",
            "unresolved"
          ],
          "additionalProperties": false
        }
      }
    },
    "provider": {
      "order": [
        "openai"
      ],
      "only": [
        "openai"
      ],
      "require_parameters": true,
      "allow_fallbacks": false
    }
  },
  "output": [
    {
      "role": "assistant",
      "content": "{\"status\":\"completed\",\"decision\":{\"stops\":[{\"kind\":\"visit\",\"key\":\"visit_oodi_2026_12_19\",\"day\":\"2026-12-19\",\"minutes\":45,\"mode\":\"walk\",\"offer_id\":\"hel_place_014\",\"booking_id\":null},{\"kind\":\"visit\",\"key\":\"visit_ateneum_2026_12_19\",\"day\":\"2026-12-19\",\"minutes\":90,\"mode\":\"walk\",\"offer_id\":\"hel_place_001\",\"booking_id\":null},{\"kind\":\"check_in\",\"key\":\"check_in_stay_003\",\"day\":\"2026-12-19\",\"minutes\":10,\"mode\":\"walk\"},{\"kind\":\"rest\",\"key\":\"rest_stay_003_2026_12_19\",\"day\":\"2026-12-19\",\"minutes\":360,\"mode\":\"walk\"},{\"kind\":\"check_out\",\"key\":\"check_out_stay_003\",\"day\":\"2026-12-20\",\"minutes\":10,\"mode\":\"walk\"},{\"kind\":\"visit\",\"key\":\"visit_kiasma_2026_12_20\",\"day\":\"2026-12-20\",\"minutes\":90,\"mode\":\"walk\",\"offer_id\":\"hel_place_002\",\"booking_id\":null},{\"kind\":\"visit\",\"key\":\"visit_villahakasalmi_2026_12_20\",\"day\":\"2026-12-20\",\"minutes\":60,\"mode\":\"walk\",\"offer_id\":\"hel_place_007\",\"booking_id\":null}],\"return_mode\":\"walk\"},\"unresolved\":[]}"
    }
  ]
}
```

</details>

<details><summary>Вызов 10 | food_search | seq 118/119</summary>

```json
{
  "payload": {
    "model": "openai/gpt-4.1",
    "messages": [
      {
        "role": "system",
        "content": "Search this stage only. Use total and next_offset or change optional filters for diverse results. For places prefer tag to exact category. Matrices use physical IDs and are estimates. Two turns, up to six calls total. Skip repeated searches. Finish without a recap."
      },
      {
        "role": "user",
        "content": "{\"request_version\": 1, \"request\": {\"schema_version\": \"0.2.0\", \"snapshot_id\": \"helsinki_2026_12_19\", \"is_template\": false, \"timezone\": \"Europe/Helsinki\", \"id\": \"helsinki_smoke_01\", \"origin_city\": \"Tampere\", \"destination_city\": \"Helsinki\", \"start_date\": \"2026-12-19\", \"end_date\": \"2026-12-20\", \"adults\": 2, \"nights\": 1, \"currency\": \"EUR\", \"preferences\": {\"pace\": \"normal\", \"interests\": [\"museums\", \"architecture\", \"city center\", \"affordable cafes\", \"walking\"]}, \"constraints\": {\"required_place_ids\": [], \"max_walking_minutes_per_day\": null, \"min_departure_buffer_minutes\": 20, \"min_rest_minutes_per_night\": 360, \"min_visit_minutes_per_day\": 0, \"required_meals\": [], \"luggage_required\": false, \"activities_on_both_dates\": true, \"meals_on_both_dates\": true, \"rest_required\": false}, \"notes\": \"Development only. Build one complete Tampere–Helsinki–Tampere plan for two adults, one room for one night, with a meal or café visit and cultural activity on both dates. Prefer central museums, architecture, affordable cafés and walking. No islands or luggage services are mandatory. There are no hidden preferences.\", \"budget_minor\": 60000}, \"snapshot_policy\": \"helsinki_snapshot_v1\", \"revealed_preferences\": {}, \"answers\": {}, \"decisions\": {}, \"policy\": \"Frozen lodging quotes including Genius. Cafes walk-in, estimated prices. Unknown hours remain unknown.\", \"state\": {\"version\": 3, \"arrival\": \"2026-12-19T08:59:00+02:00\", \"departure\": \"2026-12-20T15:00:00+02:00\", \"terminal_in\": \"station_helsinki_central\", \"terminal_out\": \"station_helsinki_central\", \"cutoff\": \"2026-12-20T14:40:00+02:00\", \"buffer_minutes\": 20, \"stay_location\": \"hel_stay_loc_003\", \"check_in_from\": \"2026-12-19T14:00:00+02:00\", \"check_out_until\": \"2026-12-20T12:00:00+02:00\", \"rest_minutes_per_night\": 360, \"remaining_minor\": 16640, \"currency\": \"EUR\", \"walking_minutes\": {\"2026-12-19\": 21.213683333333332, \"2026-12-20\": 28.22253333333333}, \"transport\": {\"outbound_id\": \"hel_transport_009\", \"return_id\": \"hel_transport_069\"}, \"stay\": {\"offer_id\": \"hel_stay_003\", \"rooms\": 1}, \"return_mode\": \"walk\", \"obligations\": [[\"daily_meal_missing\", \"Include a meal on 2026-12-19\", [\"activities\"]], [\"daily_meal_missing\", \"Include a meal on 2026-12-20\", [\"activities\"]]], \"potential_gaps\": [[\"hel_place_014\", \"2026-12-19T09:03:57.058000+02:00\", \"2026-12-19T10:00:00+02:00\"], [\"hel_place_001\", \"2026-12-19T10:52:23.117000+02:00\", \"2026-12-19T10:53:00+02:00\"], [\"hel_stay_loc_003\", \"2026-12-19T12:31:52.646000+02:00\", \"2026-12-19T14:00:00+02:00\"], [\"hel_stay_loc_003\", \"2026-12-19T14:10:00+02:00\", \"2026-12-19T18:00:00+02:00\"], [\"hel_stay_loc_003\", \"2026-12-20T00:00:00+02:00\", \"2026-12-20T09:36:00+02:00\"], [\"hel_place_002\", \"2026-12-20T09:59:15.294000+02:00\", \"2026-12-20T10:00:00+02:00\"], [\"hel_place_007\", \"2026-12-20T11:35:37.705000+02:00\", \"2026-12-20T11:36:00+02:00\"], [\"station_helsinki_central\", \"2026-12-20T12:45:20.353000+02:00\", \"2026-12-20T14:40:00+02:00\"]], \"ordered_stops\": [{\"key\": \"visit_oodi_2026_12_19\", \"kind\": \"visit\", \"location_id\": \"hel_place_014\", \"day\": \"2026-12-19\", \"minutes\": 45, \"provisional_start\": \"2026-12-19T10:00:00+02:00\", \"incoming\": \"walk\"}, {\"key\": \"visit_ateneum_2026_12_19\", \"kind\": \"visit\", \"location_id\": \"hel_place_001\", \"day\": \"2026-12-19\", \"minutes\": 90, \"provisional_start\": \"2026-12-19T10:53:00+02:00\", \"incoming\": \"walk\"}, {\"key\": \"check_in_stay_003\", \"kind\": \"check_in\", \"location_id\": \"hel_stay_loc_003\", \"day\": \"2026-12-19\", \"minutes\": 10, \"provisional_start\": \"2026-12-19T14:00:00+02:00\", \"incoming\": \"walk\"}, {\"key\": \"rest_stay_003_2026_12_19\", \"kind\": \"rest\", \"location_id\": \"hel_stay_loc_003\", \"day\": \"2026-12-19\", \"minutes\": 360, \"provisional_start\": \"2026-12-19T18:00:00+02:00\", \"incoming\": \"walk\"}, {\"key\": \"check_out_stay_003\", \"kind\": \"check_out\", \"location_id\": \"hel_stay_loc_003\", \"day\": \"2026-12-20\", \"minutes\": 10, \"provisional_start\": \"2026-12-20T09:36:00+02:00\", \"incoming\": \"walk\"}, {\"key\": \"visit_kiasma_2026_12_20\", \"kind\": \"visit\", \"location_id\": \"hel_place_002\", \"day\": \"2026-12-20\", \"minutes\": 90, \"provisional_start\": \"2026-12-20T10:00:00+02:00\", \"incoming\": \"walk\"}, {\"key\": \"visit_villahakasalmi_2026_12_20\", \"kind\": \"visit\", \"location_id\": \"hel_place_007\", \"day\": \"2026-12-20\", \"minutes\": 60, \"provisional_start\": \"2026-12-20T11:36:00+02:00\", \"incoming\": \"walk\"}]}, \"stage\": \"food\", \"goal\": \"Insert meals by naming the existing stop immediately AFTER each meal in before_key or 'return' for the trip home. Use distinct new keys. For each insertion specify incoming mode and onward_mode to the anchor. For multiple meals at one anchor list in order and match the connecting modes. Respect confirmed hours, meal_types, duration minima, dates, potential gaps and budget. Gaps do not include new travel. Use key names different from existing keys and 'return'. Times will be recomputed.\", \"revision\": null}"
      }
    ],
    "max_tokens": 3000,
    "stream": false,
    "temperature": 0.0,
    "tools": [
      {
        "type": "function",
        "function": {
          "name": "search_food",
          "description": "Search saved facts; ordinary filters match exact values. Supported filters: city, id. Price basis is a free-text quote note and can be missing. Reservation requirements are unknown in the source. Model page size is capped at 3. Use next_offset to continue. Start with {} or one documented filter when unsure; never invent fields or translate saved values.",
          "parameters": {
            "type": "object",
            "properties": {
              "filters_json": {
                "type": "string",
                "description": "JSON object of optional exact filters. Use {} to browse."
              },
              "offset": {
                "type": "integer",
                "minimum": 0
              },
              "limit": {
                "type": "integer",
                "minimum": 1,
                "maximum": 20
              }
            },
            "required": [
              "filters_json",
              "offset",
              "limit"
            ],
            "additionalProperties": false
          },
          "strict": true
        }
      },
      {
        "type": "function",
        "function": {
          "name": "get_item",
          "description": "Get one uniquely identified catalog object. For lodging pass the offer_id from search_stays as id. The location_id identifies a physical point for route tools.",
          "parameters": {
            "type": "object",
            "properties": {
              "id": {
                "type": "string"
              }
            },
            "required": [
              "id"
            ],
            "additionalProperties": false
          },
          "strict": true
        }
      },
      {
        "type": "function",
        "function": {
          "name": "get_route_matrix",
          "description": "Undated shortlist only. At most 64 pairs. No saved routes.",
          "parameters": {
            "type": "object",
            "properties": {
              "origin_ids": {
                "type": "array",
                "items": {
                  "type": "string",
                  "minLength": 1,
                  "maxLength": 128
                },
                "minItems": 1,
                "maxItems": 8
              },
              "destination_ids": {
                "type": "array",
                "items": {
                  "type": "string",
                  "minLength": 1,
                  "maxLength": 128
                },
                "minItems": 1,
                "maxItems": 8
              },
              "mode": {
                "type": "string",
                "enum": [
                  "walk",
                  "car"
                ]
              }
            },
            "required": [
              "origin_ids",
              "destination_ids",
              "mode"
            ],
            "additionalProperties": false
          },
          "strict": true
        }
      }
    ],
    "provider": {
      "order": [
        "openai"
      ],
      "only": [
        "openai"
      ],
      "require_parameters": true,
      "allow_fallbacks": false
    }
  },
  "output": [
    {
      "type": "function_call",
      "name": "search_food",
      "arguments": "{\"filters_json\":\"{\\\"city\\\":\\\"Helsinki\\\"}\",\"offset\":0,\"limit\":3}",
      "call_id": "call_5jg2yZFxcPnpd8oE6bTiHaPu"
    },
    {
      "type": "function_call",
      "name": "search_food",
      "arguments": "{\"filters_json\":\"{\\\"city\\\":\\\"Helsinki\\\"}\",\"offset\":3,\"limit\":3}",
      "call_id": "call_H5pKJTssGxSSF7ccWL4czb0P"
    }
  ]
}
```

</details>

<details><summary>Вызов 11 | food_search | seq 129/130</summary>

```json
{
  "payload": {
    "model": "openai/gpt-4.1",
    "messages": [
      {
        "role": "system",
        "content": "Search this stage only. Use total and next_offset or change optional filters for diverse results. For places prefer tag to exact category. Matrices use physical IDs and are estimates. Two turns, up to six calls total. Skip repeated searches. Finish without a recap."
      },
      {
        "role": "user",
        "content": "{\"request_version\": 1, \"request\": {\"schema_version\": \"0.2.0\", \"snapshot_id\": \"helsinki_2026_12_19\", \"is_template\": false, \"timezone\": \"Europe/Helsinki\", \"id\": \"helsinki_smoke_01\", \"origin_city\": \"Tampere\", \"destination_city\": \"Helsinki\", \"start_date\": \"2026-12-19\", \"end_date\": \"2026-12-20\", \"adults\": 2, \"nights\": 1, \"currency\": \"EUR\", \"preferences\": {\"pace\": \"normal\", \"interests\": [\"museums\", \"architecture\", \"city center\", \"affordable cafes\", \"walking\"]}, \"constraints\": {\"required_place_ids\": [], \"max_walking_minutes_per_day\": null, \"min_departure_buffer_minutes\": 20, \"min_rest_minutes_per_night\": 360, \"min_visit_minutes_per_day\": 0, \"required_meals\": [], \"luggage_required\": false, \"activities_on_both_dates\": true, \"meals_on_both_dates\": true, \"rest_required\": false}, \"notes\": \"Development only. Build one complete Tampere–Helsinki–Tampere plan for two adults, one room for one night, with a meal or café visit and cultural activity on both dates. Prefer central museums, architecture, affordable cafés and walking. No islands or luggage services are mandatory. There are no hidden preferences.\", \"budget_minor\": 60000}, \"snapshot_policy\": \"helsinki_snapshot_v1\", \"revealed_preferences\": {}, \"answers\": {}, \"decisions\": {}, \"policy\": \"Frozen lodging quotes including Genius. Cafes walk-in, estimated prices. Unknown hours remain unknown.\", \"state\": {\"version\": 3, \"arrival\": \"2026-12-19T08:59:00+02:00\", \"departure\": \"2026-12-20T15:00:00+02:00\", \"terminal_in\": \"station_helsinki_central\", \"terminal_out\": \"station_helsinki_central\", \"cutoff\": \"2026-12-20T14:40:00+02:00\", \"buffer_minutes\": 20, \"stay_location\": \"hel_stay_loc_003\", \"check_in_from\": \"2026-12-19T14:00:00+02:00\", \"check_out_until\": \"2026-12-20T12:00:00+02:00\", \"rest_minutes_per_night\": 360, \"remaining_minor\": 16640, \"currency\": \"EUR\", \"walking_minutes\": {\"2026-12-19\": 21.213683333333332, \"2026-12-20\": 28.22253333333333}, \"transport\": {\"outbound_id\": \"hel_transport_009\", \"return_id\": \"hel_transport_069\"}, \"stay\": {\"offer_id\": \"hel_stay_003\", \"rooms\": 1}, \"return_mode\": \"walk\", \"obligations\": [[\"daily_meal_missing\", \"Include a meal on 2026-12-19\", [\"activities\"]], [\"daily_meal_missing\", \"Include a meal on 2026-12-20\", [\"activities\"]]], \"potential_gaps\": [[\"hel_place_014\", \"2026-12-19T09:03:57.058000+02:00\", \"2026-12-19T10:00:00+02:00\"], [\"hel_place_001\", \"2026-12-19T10:52:23.117000+02:00\", \"2026-12-19T10:53:00+02:00\"], [\"hel_stay_loc_003\", \"2026-12-19T12:31:52.646000+02:00\", \"2026-12-19T14:00:00+02:00\"], [\"hel_stay_loc_003\", \"2026-12-19T14:10:00+02:00\", \"2026-12-19T18:00:00+02:00\"], [\"hel_stay_loc_003\", \"2026-12-20T00:00:00+02:00\", \"2026-12-20T09:36:00+02:00\"], [\"hel_place_002\", \"2026-12-20T09:59:15.294000+02:00\", \"2026-12-20T10:00:00+02:00\"], [\"hel_place_007\", \"2026-12-20T11:35:37.705000+02:00\", \"2026-12-20T11:36:00+02:00\"], [\"station_helsinki_central\", \"2026-12-20T12:45:20.353000+02:00\", \"2026-12-20T14:40:00+02:00\"]], \"ordered_stops\": [{\"key\": \"visit_oodi_2026_12_19\", \"kind\": \"visit\", \"location_id\": \"hel_place_014\", \"day\": \"2026-12-19\", \"minutes\": 45, \"provisional_start\": \"2026-12-19T10:00:00+02:00\", \"incoming\": \"walk\"}, {\"key\": \"visit_ateneum_2026_12_19\", \"kind\": \"visit\", \"location_id\": \"hel_place_001\", \"day\": \"2026-12-19\", \"minutes\": 90, \"provisional_start\": \"2026-12-19T10:53:00+02:00\", \"incoming\": \"walk\"}, {\"key\": \"check_in_stay_003\", \"kind\": \"check_in\", \"location_id\": \"hel_stay_loc_003\", \"day\": \"2026-12-19\", \"minutes\": 10, \"provisional_start\": \"2026-12-19T14:00:00+02:00\", \"incoming\": \"walk\"}, {\"key\": \"rest_stay_003_2026_12_19\", \"kind\": \"rest\", \"location_id\": \"hel_stay_loc_003\", \"day\": \"2026-12-19\", \"minutes\": 360, \"provisional_start\": \"2026-12-19T18:00:00+02:00\", \"incoming\": \"walk\"}, {\"key\": \"check_out_stay_003\", \"kind\": \"check_out\", \"location_id\": \"hel_stay_loc_003\", \"day\": \"2026-12-20\", \"minutes\": 10, \"provisional_start\": \"2026-12-20T09:36:00+02:00\", \"incoming\": \"walk\"}, {\"key\": \"visit_kiasma_2026_12_20\", \"kind\": \"visit\", \"location_id\": \"hel_place_002\", \"day\": \"2026-12-20\", \"minutes\": 90, \"provisional_start\": \"2026-12-20T10:00:00+02:00\", \"incoming\": \"walk\"}, {\"key\": \"visit_villahakasalmi_2026_12_20\", \"kind\": \"visit\", \"location_id\": \"hel_place_007\", \"day\": \"2026-12-20\", \"minutes\": 60, \"provisional_start\": \"2026-12-20T11:36:00+02:00\", \"incoming\": \"walk\"}]}, \"stage\": \"food\", \"goal\": \"Insert meals by naming the existing stop immediately AFTER each meal in before_key or 'return' for the trip home. Use distinct new keys. For each insertion specify incoming mode and onward_mode to the anchor. For multiple meals at one anchor list in order and match the connecting modes. Respect confirmed hours, meal_types, duration minima, dates, potential gaps and budget. Gaps do not include new travel. Use key names different from existing keys and 'return'. Times will be recomputed.\", \"revision\": null}"
      },
      {
        "role": "assistant",
        "content": null,
        "tool_calls": [
          {
            "id": "call_5jg2yZFxcPnpd8oE6bTiHaPu",
            "type": "function",
            "function": {
              "name": "search_food",
              "arguments": "{\"filters_json\":\"{\\\"city\\\":\\\"Helsinki\\\"}\",\"offset\":0,\"limit\":3}"
            }
          },
          {
            "id": "call_H5pKJTssGxSSF7ccWL4czb0P",
            "type": "function",
            "function": {
              "name": "search_food",
              "arguments": "{\"filters_json\":\"{\\\"city\\\":\\\"Helsinki\\\"}\",\"offset\":3,\"limit\":3}"
            }
          }
        ]
      },
      {
        "role": "tool",
        "tool_call_id": "call_5jg2yZFxcPnpd8oE6bTiHaPu",
        "content": "{\"total\":40,\"offset\":0,\"next_offset\":3,\"filters\":{\"city\":\"Helsinki\"},\"query_id\":\"cfcd78b98c05adf0c3e92aa47beb7d33149b44f04cd1efb605bacadb41d9d9f1\",\"items\":[{\"id\":\"hel_food_001\",\"name\":\"Cafe Regatta\",\"price\":{\"amount\":\"6.65 EUR/person\",\"kind\":\"estimated\",\"mandatory_fees_included\":null,\"group\":\"13.30 EUR/group (2 adults)\"},\"location_id\":\"hel_food_001\",\"opening_hours\":{\"2026-12-19\":[[\"2026-12-19T09:00:00+02:00\",\"2026-12-19T21:00:00+02:00\"]],\"2026-12-20\":[[\"2026-12-20T09:00:00+02:00\",\"2026-12-20T21:00:00+02:00\"]]},\"duration_minutes\":30,\"meal_types\":[\"snack\"],\"price_basis\":\"Coffee 2.95 + cinnamon bun 3.70; secondary source\",\"reservation_required\":null,\"cuisine\":\"Finnish\",\"food_type\":\"cafe\",\"service_notes\":\"Fire is weather dependent. Rating/count: business listing snapshot, 2026-12-11.\",\"snapshot_policy\":\"walk-in\"},{\"id\":\"hel_food_002\",\"name\":\"Ekberg Café\",\"price\":{\"amount\":\"18.90 EUR/person\",\"kind\":\"estimated\",\"mandatory_fees_included\":null,\"group\":\"37.80 EUR/group (2 adults)\"},\"location_id\":\"hel_food_002\",\"opening_hours\":{\"2026-12-19\":[[\"2026-12-19T09:00:00+02:00\",\"2026-12-19T18:00:00+02:00\"]],\"2026-12-20\":[[\"2026-12-20T09:00:00+02:00\",\"2026-12-20T18:00:00+02:00\"]]},\"duration_minutes\":45,\"meal_types\":[\"breakfast\",\"lunch\",\"snack\"],\"price_basis\":\"Salmon soup; October 2025 menu, reconfirm price\",\"reservation_required\":null,\"cuisine\":\"Finnish; European\",\"food_type\":\"cafe\",\"service_notes\":\"Weekend brunch 09:00–14:30; weekday lunch 11:00–14:00.\",\"snapshot_policy\":\"walk-in\"},{\"id\":\"hel_food_003\",\"name\":\"Fazer Café Kluuvikatu\",\"price\":{\"amount\":\"8.80 EUR/person\",\"kind\":\"estimated\",\"mandatory_fees_included\":null,\"group\":\"17.60 EUR/group (2 adults)\"},\"location_id\":\"hel_food_003\",\"opening_hours\":{\"2026-12-19\":[[\"2026-12-19T09:00:00+02:00\",\"2026-12-19T22:00:00+02:00\"]],\"2026-12-20\":[[\"2026-12-20T10:00:00+02:00\",\"2026-12-20T20:00:00+02:00\"]]},\"duration_minutes\":45,\"meal_types\":[\"breakfast\",\"lunch\",\"snack\"],\"price_basis\":\"Filter coffee 3.90 + pastry 4.90; secondary menu, snack only\",\"reservation_required\":null,\"cuisine\":\"Finnish; European\",\"food_type\":\"cafe\",\"service_notes\":\"Published soup buffet price EUR 15.90 applies to weekday lunch; weekend meal price not verified. Cashless. Rating/count: business listing snapshot, 2026-12-11.\",\"snapshot_policy\":\"walk-in\"}]}"
      },
      {
        "role": "tool",
        "tool_call_id": "call_H5pKJTssGxSSF7ccWL4czb0P",
        "content": "{\"total\":40,\"offset\":3,\"next_offset\":6,\"filters\":{\"city\":\"Helsinki\"},\"query_id\":\"a571cc93dec8388d331dace333e08f0997d6510662cc17c2438537146f762d26\",\"items\":[{\"id\":\"hel_food_004\",\"name\":\"Cafe Engel\",\"price\":{\"amount\":\"17.80 EUR/person\",\"kind\":\"estimated\",\"mandatory_fees_included\":null,\"group\":\"35.60 EUR/group (2 adults)\"},\"location_id\":\"hel_food_004\",\"opening_hours\":{\"2026-12-19\":[[\"2026-12-19T09:00:00+02:00\",\"2026-12-19T21:00:00+02:00\"]],\"2026-12-20\":[[\"2026-12-20T10:00:00+02:00\",\"2026-12-20T19:00:00+02:00\"]]},\"duration_minutes\":45,\"meal_types\":[\"breakfast\",\"lunch\",\"dinner\",\"snack\"],\"price_basis\":\"Finnish breakfast; secondary menu\",\"reservation_required\":null,\"cuisine\":\"European; Finnish\",\"food_type\":\"cafe\",\"service_notes\":\"Weekend breakfast until 17:00; warm meals Sat 11:00–20:30, Sun 12:00–18:30. Rating/count: business listing snapshot, 2026-12-11.\",\"snapshot_policy\":\"walk-in\"},{\"id\":\"hel_food_005\",\"name\":\"Oodi Food & Co — first floor\",\"price\":{\"amount\":\"13.00 EUR/person\",\"kind\":\"estimated\",\"mandatory_fees_included\":null,\"group\":\"26.00 EUR/group (2 adults)\"},\"location_id\":\"hel_food_005\",\"opening_hours\":{\"2026-12-19\":[[\"2026-12-19T10:00:00+02:00\",\"2026-12-19T20:00:00+02:00\"]],\"2026-12-20\":[[\"2026-12-20T12:00:00+02:00\",\"2026-12-20T17:00:00+02:00\"]]},\"duration_minutes\":30,\"meal_types\":[\"lunch\",\"snack\"],\"price_basis\":\"Published weekend salmon soup\",\"reservation_required\":null,\"cuisine\":\"Finnish\",\"food_type\":\"cafeteria\",\"service_notes\":\"Weekend soup Sat 11:00–15:00, Sun 12:00–15:00; floor-specific serving location should be confirmed.\",\"snapshot_policy\":\"walk-in\"},{\"id\":\"hel_food_006\",\"name\":\"Savotta\",\"price\":{\"amount\":\"29.90 EUR/person\",\"kind\":\"estimated\",\"mandatory_fees_included\":null,\"group\":\"59.80 EUR/group (2 adults)\"},\"location_id\":\"hel_food_006\",\"opening_hours\":{\"2026-12-19\":[[\"2026-12-19T12:00:00+02:00\",\"2026-12-19T23:00:00+02:00\"]],\"2026-12-20\":[[\"2026-12-20T16:00:00+02:00\",\"2026-12-20T23:00:00+02:00\"]]},\"duration_minutes\":75,\"meal_types\":[\"lunch\",\"dinner\"],\"price_basis\":\"Karelian stew, one main; festive menu may differ\",\"reservation_required\":null,\"cuisine\":\"Finnish\",\"food_type\":\"restaurant\",\"service_notes\":\"Last reservations 21:00; Sunday dinner only. Rating/count: business listing snapshot, 2026-12-11.\",\"snapshot_policy\":\"walk-in\"}]}"
      }
    ],
    "max_tokens": 3000,
    "stream": false,
    "temperature": 0.0,
    "tools": [
      {
        "type": "function",
        "function": {
          "name": "search_food",
          "description": "Search saved facts; ordinary filters match exact values. Supported filters: city, id. Price basis is a free-text quote note and can be missing. Reservation requirements are unknown in the source. Model page size is capped at 3. Use next_offset to continue. Start with {} or one documented filter when unsure; never invent fields or translate saved values.",
          "parameters": {
            "type": "object",
            "properties": {
              "filters_json": {
                "type": "string",
                "description": "JSON object of optional exact filters. Use {} to browse."
              },
              "offset": {
                "type": "integer",
                "minimum": 0
              },
              "limit": {
                "type": "integer",
                "minimum": 1,
                "maximum": 20
              }
            },
            "required": [
              "filters_json",
              "offset",
              "limit"
            ],
            "additionalProperties": false
          },
          "strict": true
        }
      },
      {
        "type": "function",
        "function": {
          "name": "get_item",
          "description": "Get one uniquely identified catalog object. For lodging pass the offer_id from search_stays as id. The location_id identifies a physical point for route tools.",
          "parameters": {
            "type": "object",
            "properties": {
              "id": {
                "type": "string"
              }
            },
            "required": [
              "id"
            ],
            "additionalProperties": false
          },
          "strict": true
        }
      },
      {
        "type": "function",
        "function": {
          "name": "get_route_matrix",
          "description": "Undated shortlist only. At most 64 pairs. No saved routes.",
          "parameters": {
            "type": "object",
            "properties": {
              "origin_ids": {
                "type": "array",
                "items": {
                  "type": "string",
                  "minLength": 1,
                  "maxLength": 128
                },
                "minItems": 1,
                "maxItems": 8
              },
              "destination_ids": {
                "type": "array",
                "items": {
                  "type": "string",
                  "minLength": 1,
                  "maxLength": 128
                },
                "minItems": 1,
                "maxItems": 8
              },
              "mode": {
                "type": "string",
                "enum": [
                  "walk",
                  "car"
                ]
              }
            },
            "required": [
              "origin_ids",
              "destination_ids",
              "mode"
            ],
            "additionalProperties": false
          },
          "strict": true
        }
      }
    ],
    "provider": {
      "order": [
        "openai"
      ],
      "only": [
        "openai"
      ],
      "require_parameters": true,
      "allow_fallbacks": false
    }
  },
  "output": [
    {
      "role": "assistant",
      "content": "Here are two affordable, central café meal options for your Helsinki trip, each fitting the schedule and walking preferences:\n\n**For 2026-12-19 (after Ateneum, before hotel check-in):**\n- **Fazer Café Kluuvikatu** (hel_food_003)\n  - Price: 8.80 EUR/person (17.60 EUR/2 adults)\n  - Open: 09:00–22:00\n  - Duration: 45 min\n  - Meal types: breakfast, lunch, snack\n  - Incoming mode: walk\n  - Onward mode: walk (to hotel check-in)\n  - before_key: check_in_stay_003\n  - new key: meal_fazer_2026_12_19\n\n**For 2026-12-20 (after Kiasma, before Villa Hakasalmi):**\n- **Cafe Engel** (hel_food_004)\n  - Price: 17.80 EUR/person (35.60 EUR/2 adults)\n  - Open: 10:00–19:00\n  - Duration: 45 min\n  - Meal types: breakfast, lunch, dinner, snack\n  - Incoming mode: walk\n  - Onward mode: walk (to Villa Hakasalmi)\n  - before_key: visit_villahakasalmi_2026_12_20\n  - new key: meal_engel_2026_12_20\n\n**Summary of insertions:**\n1. Insert meal_fazer_2026_12_19 before check_in_stay_003 (walk → walk).\n2. Insert meal_engel_2026_12_20 before visit_villahakasalmi_2026_12_20 (walk → walk).\n\nThese choices are central, affordable, and fit your schedule and interests."
    }
  ]
}
```

</details>

<details><summary>Вызов 12 | food | seq 133/134</summary>

```json
{
  "payload": {
    "model": "openai/gpt-4.1",
    "messages": [
      {
        "role": "system",
        "content": "Choose only the current stage from shown offers. Never generate transfers, exact times or route IDs. Respect previous choices and pending obligations. Use confirmed hours and quoted group costs. Unknowns remain uncertain. If impossible, return insufficient_data with null decision and a reason."
      },
      {
        "role": "user",
        "content": "{\"request_version\":1,\"request\":{\"schema_version\":\"0.2.0\",\"snapshot_id\":\"helsinki_2026_12_19\",\"is_template\":false,\"timezone\":\"Europe/Helsinki\",\"id\":\"helsinki_smoke_01\",\"origin_city\":\"Tampere\",\"destination_city\":\"Helsinki\",\"start_date\":\"2026-12-19\",\"end_date\":\"2026-12-20\",\"adults\":2,\"nights\":1,\"currency\":\"EUR\",\"preferences\":{\"pace\":\"normal\",\"interests\":[\"museums\",\"architecture\",\"city center\",\"affordable cafes\",\"walking\"]},\"constraints\":{\"required_place_ids\":[],\"max_walking_minutes_per_day\":null,\"min_departure_buffer_minutes\":20,\"min_rest_minutes_per_night\":360,\"min_visit_minutes_per_day\":0,\"required_meals\":[],\"luggage_required\":false,\"activities_on_both_dates\":true,\"meals_on_both_dates\":true,\"rest_required\":false},\"notes\":\"Development only. Build one complete Tampere–Helsinki–Tampere plan for two adults, one room for one night, with a meal or café visit and cultural activity on both dates. Prefer central museums, architecture, affordable cafés and walking. No islands or luggage services are mandatory. There are no hidden preferences.\",\"budget_minor\":60000},\"snapshot_policy\":\"helsinki_snapshot_v1\",\"revealed_preferences\":{},\"answers\":{},\"decisions\":{},\"policy\":\"Frozen lodging quotes including Genius. Cafes walk-in, estimated prices. Unknown hours remain unknown.\",\"state\":{\"version\":3,\"arrival\":\"2026-12-19T08:59:00+02:00\",\"departure\":\"2026-12-20T15:00:00+02:00\",\"terminal_in\":\"station_helsinki_central\",\"terminal_out\":\"station_helsinki_central\",\"cutoff\":\"2026-12-20T14:40:00+02:00\",\"buffer_minutes\":20,\"stay_location\":\"hel_stay_loc_003\",\"check_in_from\":\"2026-12-19T14:00:00+02:00\",\"check_out_until\":\"2026-12-20T12:00:00+02:00\",\"rest_minutes_per_night\":360,\"remaining_minor\":16640,\"currency\":\"EUR\",\"walking_minutes\":{\"2026-12-19\":21.213683333333332,\"2026-12-20\":28.22253333333333},\"transport\":{\"outbound_id\":\"hel_transport_009\",\"return_id\":\"hel_transport_069\"},\"stay\":{\"offer_id\":\"hel_stay_003\",\"rooms\":1},\"return_mode\":\"walk\",\"obligations\":[[\"daily_meal_missing\",\"Include a meal on 2026-12-19\",[\"activities\"]],[\"daily_meal_missing\",\"Include a meal on 2026-12-20\",[\"activities\"]]],\"potential_gaps\":[[\"hel_place_014\",\"2026-12-19T09:03:57.058000+02:00\",\"2026-12-19T10:00:00+02:00\"],[\"hel_place_001\",\"2026-12-19T10:52:23.117000+02:00\",\"2026-12-19T10:53:00+02:00\"],[\"hel_stay_loc_003\",\"2026-12-19T12:31:52.646000+02:00\",\"2026-12-19T14:00:00+02:00\"],[\"hel_stay_loc_003\",\"2026-12-19T14:10:00+02:00\",\"2026-12-19T18:00:00+02:00\"],[\"hel_stay_loc_003\",\"2026-12-20T00:00:00+02:00\",\"2026-12-20T09:36:00+02:00\"],[\"hel_place_002\",\"2026-12-20T09:59:15.294000+02:00\",\"2026-12-20T10:00:00+02:00\"],[\"hel_place_007\",\"2026-12-20T11:35:37.705000+02:00\",\"2026-12-20T11:36:00+02:00\"],[\"station_helsinki_central\",\"2026-12-20T12:45:20.353000+02:00\",\"2026-12-20T14:40:00+02:00\"]],\"ordered_stops\":[{\"key\":\"visit_oodi_2026_12_19\",\"kind\":\"visit\",\"location_id\":\"hel_place_014\",\"day\":\"2026-12-19\",\"minutes\":45,\"provisional_start\":\"2026-12-19T10:00:00+02:00\",\"incoming\":\"walk\"},{\"key\":\"visit_ateneum_2026_12_19\",\"kind\":\"visit\",\"location_id\":\"hel_place_001\",\"day\":\"2026-12-19\",\"minutes\":90,\"provisional_start\":\"2026-12-19T10:53:00+02:00\",\"incoming\":\"walk\"},{\"key\":\"check_in_stay_003\",\"kind\":\"check_in\",\"location_id\":\"hel_stay_loc_003\",\"day\":\"2026-12-19\",\"minutes\":10,\"provisional_start\":\"2026-12-19T14:00:00+02:00\",\"incoming\":\"walk\"},{\"key\":\"rest_stay_003_2026_12_19\",\"kind\":\"rest\",\"location_id\":\"hel_stay_loc_003\",\"day\":\"2026-12-19\",\"minutes\":360,\"provisional_start\":\"2026-12-19T18:00:00+02:00\",\"incoming\":\"walk\"},{\"key\":\"check_out_stay_003\",\"kind\":\"check_out\",\"location_id\":\"hel_stay_loc_003\",\"day\":\"2026-12-20\",\"minutes\":10,\"provisional_start\":\"2026-12-20T09:36:00+02:00\",\"incoming\":\"walk\"},{\"key\":\"visit_kiasma_2026_12_20\",\"kind\":\"visit\",\"location_id\":\"hel_place_002\",\"day\":\"2026-12-20\",\"minutes\":90,\"provisional_start\":\"2026-12-20T10:00:00+02:00\",\"incoming\":\"walk\"},{\"key\":\"visit_villahakasalmi_2026_12_20\",\"kind\":\"visit\",\"location_id\":\"hel_place_007\",\"day\":\"2026-12-20\",\"minutes\":60,\"provisional_start\":\"2026-12-20T11:36:00+02:00\",\"incoming\":\"walk\"}]},\"stage\":\"food\",\"goal\":\"Insert meals by naming the existing stop immediately AFTER each meal in before_key or 'return' for the trip home. Use distinct new keys. For each insertion specify incoming mode and onward_mode to the anchor. For multiple meals at one anchor list in order and match the connecting modes. Respect confirmed hours, meal_types, duration minima, dates, potential gaps and budget. Gaps do not include new travel. Use key names different from existing keys and 'return'. Times will be recomputed.\",\"revision\":null,\"offers\":[{\"id\":\"hel_food_001\",\"name\":\"Cafe Regatta\",\"price\":{\"amount\":\"6.65 EUR/person\",\"kind\":\"estimated\",\"mandatory_fees_included\":null,\"group\":\"13.30 EUR/group (2 adults)\"},\"location_id\":\"hel_food_001\",\"opening_hours\":{\"2026-12-19\":[[\"2026-12-19T09:00:00+02:00\",\"2026-12-19T21:00:00+02:00\"]],\"2026-12-20\":[[\"2026-12-20T09:00:00+02:00\",\"2026-12-20T21:00:00+02:00\"]]},\"duration_minutes\":30,\"meal_types\":[\"snack\"],\"price_basis\":\"Coffee 2.95 + cinnamon bun 3.70; secondary source\",\"reservation_required\":null,\"cuisine\":\"Finnish\",\"food_type\":\"cafe\",\"service_notes\":\"Fire is weather dependent. Rating/count: business listing snapshot, 2026-12-11.\",\"snapshot_policy\":\"walk-in\",\"evidence_seq\":124},{\"id\":\"hel_food_002\",\"name\":\"Ekberg Café\",\"price\":{\"amount\":\"18.90 EUR/person\",\"kind\":\"estimated\",\"mandatory_fees_included\":null,\"group\":\"37.80 EUR/group (2 adults)\"},\"location_id\":\"hel_food_002\",\"opening_hours\":{\"2026-12-19\":[[\"2026-12-19T09:00:00+02:00\",\"2026-12-19T18:00:00+02:00\"]],\"2026-12-20\":[[\"2026-12-20T09:00:00+02:00\",\"2026-12-20T18:00:00+02:00\"]]},\"duration_minutes\":45,\"meal_types\":[\"breakfast\",\"lunch\",\"snack\"],\"price_basis\":\"Salmon soup; October 2025 menu, reconfirm price\",\"reservation_required\":null,\"cuisine\":\"Finnish; European\",\"food_type\":\"cafe\",\"service_notes\":\"Weekend brunch 09:00–14:30; weekday lunch 11:00–14:00.\",\"snapshot_policy\":\"walk-in\",\"evidence_seq\":124},{\"id\":\"hel_food_003\",\"name\":\"Fazer Café Kluuvikatu\",\"price\":{\"amount\":\"8.80 EUR/person\",\"kind\":\"estimated\",\"mandatory_fees_included\":null,\"group\":\"17.60 EUR/group (2 adults)\"},\"location_id\":\"hel_food_003\",\"opening_hours\":{\"2026-12-19\":[[\"2026-12-19T09:00:00+02:00\",\"2026-12-19T22:00:00+02:00\"]],\"2026-12-20\":[[\"2026-12-20T10:00:00+02:00\",\"2026-12-20T20:00:00+02:00\"]]},\"duration_minutes\":45,\"meal_types\":[\"breakfast\",\"lunch\",\"snack\"],\"price_basis\":\"Filter coffee 3.90 + pastry 4.90; secondary menu, snack only\",\"reservation_required\":null,\"cuisine\":\"Finnish; European\",\"food_type\":\"cafe\",\"service_notes\":\"Published soup buffet price EUR 15.90 applies to weekday lunch; weekend meal price not verified. Cashless. Rating/count: business listing snapshot, 2026-12-11.\",\"snapshot_policy\":\"walk-in\",\"evidence_seq\":124},{\"id\":\"hel_food_004\",\"name\":\"Cafe Engel\",\"price\":{\"amount\":\"17.80 EUR/person\",\"kind\":\"estimated\",\"mandatory_fees_included\":null,\"group\":\"35.60 EUR/group (2 adults)\"},\"location_id\":\"hel_food_004\",\"opening_hours\":{\"2026-12-19\":[[\"2026-12-19T09:00:00+02:00\",\"2026-12-19T21:00:00+02:00\"]],\"2026-12-20\":[[\"2026-12-20T10:00:00+02:00\",\"2026-12-20T19:00:00+02:00\"]]},\"duration_minutes\":45,\"meal_types\":[\"breakfast\",\"lunch\",\"dinner\",\"snack\"],\"price_basis\":\"Finnish breakfast; secondary menu\",\"reservation_required\":null,\"cuisine\":\"European; Finnish\",\"food_type\":\"cafe\",\"service_notes\":\"Weekend breakfast until 17:00; warm meals Sat 11:00–20:30, Sun 12:00–18:30. Rating/count: business listing snapshot, 2026-12-11.\",\"snapshot_policy\":\"walk-in\",\"evidence_seq\":128},{\"id\":\"hel_food_005\",\"name\":\"Oodi Food & Co — first floor\",\"price\":{\"amount\":\"13.00 EUR/person\",\"kind\":\"estimated\",\"mandatory_fees_included\":null,\"group\":\"26.00 EUR/group (2 adults)\"},\"location_id\":\"hel_food_005\",\"opening_hours\":{\"2026-12-19\":[[\"2026-12-19T10:00:00+02:00\",\"2026-12-19T20:00:00+02:00\"]],\"2026-12-20\":[[\"2026-12-20T12:00:00+02:00\",\"2026-12-20T17:00:00+02:00\"]]},\"duration_minutes\":30,\"meal_types\":[\"lunch\",\"snack\"],\"price_basis\":\"Published weekend salmon soup\",\"reservation_required\":null,\"cuisine\":\"Finnish\",\"food_type\":\"cafeteria\",\"service_notes\":\"Weekend soup Sat 11:00–15:00, Sun 12:00–15:00; floor-specific serving location should be confirmed.\",\"snapshot_policy\":\"walk-in\",\"evidence_seq\":128},{\"id\":\"hel_food_006\",\"name\":\"Savotta\",\"price\":{\"amount\":\"29.90 EUR/person\",\"kind\":\"estimated\",\"mandatory_fees_included\":null,\"group\":\"59.80 EUR/group (2 adults)\"},\"location_id\":\"hel_food_006\",\"opening_hours\":{\"2026-12-19\":[[\"2026-12-19T12:00:00+02:00\",\"2026-12-19T23:00:00+02:00\"]],\"2026-12-20\":[[\"2026-12-20T16:00:00+02:00\",\"2026-12-20T23:00:00+02:00\"]]},\"duration_minutes\":75,\"meal_types\":[\"lunch\",\"dinner\"],\"price_basis\":\"Karelian stew, one main; festive menu may differ\",\"reservation_required\":null,\"cuisine\":\"Finnish\",\"food_type\":\"restaurant\",\"service_notes\":\"Last reservations 21:00; Sunday dinner only. Rating/count: business listing snapshot, 2026-12-11.\",\"snapshot_policy\":\"walk-in\",\"evidence_seq\":128}],\"searches\":[{\"tool\":\"search_food\",\"seq\":124,\"filters\":{\"city\":\"Helsinki\"},\"total\":40,\"offset\":0,\"next_offset\":3},{\"tool\":\"search_food\",\"seq\":128,\"filters\":{\"city\":\"Helsinki\"},\"total\":40,\"offset\":3,\"next_offset\":6}],\"estimates\":[]}"
      }
    ],
    "max_tokens": 3000,
    "stream": false,
    "temperature": 0.0,
    "response_format": {
      "type": "json_schema",
      "json_schema": {
        "name": "result",
        "strict": true,
        "schema": {
          "type": "object",
          "properties": {
            "status": {
              "type": "string",
              "enum": [
                "completed",
                "insufficient_data"
              ]
            },
            "decision": {
              "anyOf": [
                {
                  "type": "object",
                  "properties": {
                    "meals": {
                      "type": "array",
                      "items": {
                        "type": "object",
                        "properties": {
                          "key": {
                            "type": "string",
                            "minLength": 1,
                            "maxLength": 128
                          },
                          "day": {
                            "type": "string",
                            "minLength": 1,
                            "description": "Local YYYY-MM-DD"
                          },
                          "minutes": {
                            "type": "integer",
                            "minimum": 1
                          },
                          "mode": {
                            "type": "string",
                            "enum": [
                              "walk",
                              "public_transport",
                              "car"
                            ]
                          },
                          "offer_id": {
                            "type": "string",
                            "minLength": 1,
                            "maxLength": 128
                          },
                          "meal_type": {
                            "type": "string",
                            "enum": [
                              "breakfast",
                              "lunch",
                              "dinner",
                              "snack"
                            ]
                          },
                          "booking_id": {
                            "anyOf": [
                              {
                                "type": "string",
                                "minLength": 1,
                                "maxLength": 128
                              },
                              {
                                "type": "null"
                              }
                            ]
                          },
                          "before_key": {
                            "type": "string",
                            "minLength": 1,
                            "maxLength": 128
                          },
                          "onward_mode": {
                            "type": "string",
                            "enum": [
                              "walk",
                              "public_transport",
                              "car"
                            ]
                          }
                        },
                        "required": [
                          "key",
                          "day",
                          "minutes",
                          "mode",
                          "offer_id",
                          "meal_type",
                          "booking_id",
                          "before_key",
                          "onward_mode"
                        ],
                        "additionalProperties": false
                      },
                      "maxItems": 20
                    }
                  },
                  "required": [
                    "meals"
                  ],
                  "additionalProperties": false
                },
                {
                  "type": "null"
                }
              ]
            },
            "unresolved": {
              "type": "array",
              "items": {
                "type": "string",
                "minLength": 1
              },
              "maxItems": 5
            }
          },
          "required": [
            "status",
            "decision",
            "unresolved"
          ],
          "additionalProperties": false
        }
      }
    },
    "provider": {
      "order": [
        "openai"
      ],
      "only": [
        "openai"
      ],
      "require_parameters": true,
      "allow_fallbacks": false
    }
  },
  "output": [
    {
      "role": "assistant",
      "content": "{\"status\":\"completed\",\"decision\":{\"meals\":[{\"key\":\"meal_ekberg_2026_12_19\",\"day\":\"2026-12-19\",\"minutes\":45,\"mode\":\"walk\",\"offer_id\":\"hel_food_002\",\"meal_type\":\"lunch\",\"booking_id\":null,\"before_key\":\"check_in_stay_003\",\"onward_mode\":\"walk\"},{\"key\":\"meal_fazer_2026_12_20\",\"day\":\"2026-12-20\",\"minutes\":45,\"mode\":\"walk\",\"offer_id\":\"hel_food_003\",\"meal_type\":\"breakfast\",\"booking_id\":null,\"before_key\":\"visit_kiasma_2026_12_20\",\"onward_mode\":\"walk\"}]},\"unresolved\":[]}"
    }
  ]
}
```

</details>

## Приложение B. Входы и полные заключения

<details><summary>Манифест и сценарий</summary>

```json
{
  "manifest": {
    "run_kind": "helsinki_pilot",
    "run_id": "helsinki_smoke_01-task17-sequential-06",
    "scenario_id": "helsinki_smoke_01",
    "architecture": "workflow",
    "mode": "real",
    "mock_client": false,
    "client_type": "OpenAIClient",
    "evaluation_mode": "strict",
    "assumptions_hash": null,
    "snapshot_id": "helsinki_2026_12_19",
    "snapshot_hash": "3e258f7ecb064987bb7f20c7ad21b14f2367a41126999517fb5d94b8124bf5f3",
    "snapshot_manifest_hash": "dd50a4c4e9483ac5a006b64148ce094eb0f3330c87c574110bca67b5b72ecacf",
    "request_hash": "979fcb3dd69c357d3b1c64c7c4149e46e96d46a4535f66438dd29ed674ecb303",
    "profile_hash": "ccc2a7adfcac484842a88999037760d8b56c0a9a6be5eca6d2d0cc7820da70eb",
    "code_hash": "102c64fbd984358c53a7451890a420bfedf3eb6811ad664ce72e34ef83b6edbd",
    "model": {
      "model": "openai/gpt-4.1",
      "provider": "openrouter",
      "transport": "chat_completions",
      "generation": {
        "temperature": 0.0
      },
      "provider_routing": {
        "order": [
          "openai"
        ],
        "only": [
          "openai"
        ],
        "require_parameters": true,
        "allow_fallbacks": false
      },
      "timeout_seconds": 75,
      "upstream_model": "openai/gpt-4.1-2025-04-14",
      "tokenizer": "o200k_base",
      "context_window": 1047576,
      "max_completion_tokens": 32768,
      "max_attempts": 1
    },
    "model_digest": null,
    "snapshot_feasibility_policy": "helsinki_snapshot_v1",
    "pricing": {
      "provider": "openrouter",
      "model": "openai/gpt-4.1",
      "upstream": "openai",
      "currency": "USD",
      "unit": "tokens_per_million",
      "verified_at": "2026-12-12",
      "source_url": "https://openrouter.ai/api/v1/models/openai/gpt-4.1/endpoints",
      "input_per_million": 2.0,
      "cached_input_per_million": 0.5,
      "output_per_million": 8.0
    },
    "graph": {
      "valhalla_version": "3.9.3",
      "tileset_last_modified": 1796991847,
      "osm_sha256": "0005ff57c1b99545f6044f74f9a7d41e0772d5aa9a29ee81bfbac420dbd0da69",
      "gtfs_sha256": "57b24f5ec5b6b3e9fb836274ed84aba7647ed3b76accec0f5f56c5e16d9c9e8c",
      "gtfs_url": "https://infopalvelut.storage.hsldev.com/gtfs/hsl.zip",
      "gtfs_imported_from": "2026-12-10",
      "gtfs_imported_until": "2026-12-23"
    },
    "routing_access_hash": "8909faa08e5098af2484c56323b92258ae4c060623a4b34e44bfdb93d321af0c",
    "cache_policy": "cold_per_run",
    "alternative_limit": 1,
    "limits": {
      "llm_attempts": 30,
      "input_tokens": 100000,
      "output_tokens": 12000,
      "tools": 45,
      "questions": 3,
      "seconds": 600,
      "max_output_tokens": 3000,
      "cost_usd": 0.3,
      "valhalla_http_attempts": 60,
      "search_page_size": 3
    },
    "workflow_contract": "sequential_temporal",
    "diagnostic_profile": "public_preferences"
  },
  "request": {
    "schema_version": "0.2.0",
    "snapshot_id": "helsinki_2026_12_19",
    "is_template": false,
    "timezone": "Europe/Helsinki",
    "id": "helsinki_smoke_01",
    "origin_city": "Tampere",
    "destination_city": "Helsinki",
    "start_date": "2026-12-19",
    "end_date": "2026-12-20",
    "adults": 2,
    "nights": 1,
    "budget_kopecks": 60000,
    "currency": "EUR",
    "preferences": {
      "pace": "normal",
      "interests": [
        "museums",
        "architecture",
        "city center",
        "affordable cafes",
        "walking"
      ]
    },
    "constraints": {
      "required_place_ids": [],
      "max_walking_minutes_per_day": null,
      "min_departure_buffer_minutes": 20,
      "min_rest_minutes_per_night": 360,
      "min_visit_minutes_per_day": 0,
      "required_meals": [],
      "luggage_required": false,
      "activities_on_both_dates": true,
      "meals_on_both_dates": true,
      "rest_required": false
    },
    "notes": "Development only. Build one complete Tampere–Helsinki–Tampere plan for two adults, one room for one night, with a meal or café visit and cultural activity on both dates. Prefer central museums, architecture, affordable cafés and walking. No islands or luggage services are mandatory. There are no hidden preferences."
  }
}
```

</details>

<details><summary>Строгий отчёт и экспериментальная проверка, seq 172</summary>

```json
{
  "run_id": "helsinki_smoke_01-task17-sequential-06",
  "seq": 172,
  "at": "2026-12-12T00:10:23.424608+00:00",
  "actor": "workflow",
  "kind": "candidate_validation",
  "parent_id": null,
  "candidate_id": "plan-v1-4-a59b5e6e26d6dcdf",
  "strict": {
    "scope": "full",
    "evaluation_mode": "strict",
    "assumptions_hash": null,
    "overall_status": "incomplete",
    "exit_code": 3,
    "scenario_id": "helsinki_smoke_01",
    "snapshot_id": "helsinki_2026_12_19",
    "is_template": {
      "transport": false,
      "stays": false,
      "places": false,
      "food": false,
      "transfers": false,
      "scenario": false,
      "plan": false
    },
    "loaded_counts": {
      "transport": 122,
      "stays": 146,
      "places": 40,
      "food": 40,
      "transfers": 0
    },
    "event_count": 20,
    "valid_complete_interval_count": 20,
    "checks": [
      {
        "name": "snapshot_consistency",
        "status": "passed",
        "message": "Все семь файлов относятся к одному snapshot_id.",
        "violations": [],
        "incomplete_data": []
      },
      {
        "name": "identifier_uniqueness",
        "status": "passed",
        "message": "ID записей каталогов и событий уникальны.",
        "violations": [],
        "incomplete_data": []
      },
      {
        "name": "station_consistency",
        "status": "passed",
        "message": "Повторы станций согласованы; пересечений ID станций и объектов нет.",
        "violations": [],
        "incomplete_data": []
      },
      {
        "name": "scenario_link",
        "status": "passed",
        "message": "План ссылается на загруженный сценарий.",
        "violations": [],
        "incomplete_data": []
      },
      {
        "name": "selected_stay_reference",
        "status": "passed",
        "message": "Выбранное проживание существует в stays.",
        "violations": [],
        "incomplete_data": []
      },
      {
        "name": "required_place_references",
        "status": "passed",
        "message": "Все обязательные места существуют в places.",
        "violations": [],
        "incomplete_data": []
      },
      {
        "name": "transfer_endpoint_references",
        "status": "passed",
        "message": "Все from_id/to_id перемещений ссылаются на известные точки.",
        "violations": [],
        "incomplete_data": []
      },
      {
        "name": "event_references",
        "status": "passed",
        "message": "Все события ссылаются на объекты допустимого типа.",
        "violations": [],
        "incomplete_data": []
      },
      {
        "name": "event_intervals",
        "status": "passed",
        "message": "Все события имеют корректные полные интервалы.",
        "violations": [],
        "incomplete_data": []
      },
      {
        "name": "event_overlaps",
        "status": "passed",
        "message": "Пересечений между всеми событиями нет.",
        "violations": [],
        "incomplete_data": []
      },
      {
        "name": "trip_feasibility",
        "status": "incomplete",
        "message": "Full trip constraints",
        "violations": [],
        "incomplete_data": [
          {
            "code": "UNKNOWN_AVAILABILITY",
            "message": "Offer availability unknown",
            "file": null,
            "path": null,
            "object_id": "e01",
            "related_ids": []
          },
          {
            "code": "UNKNOWN_AVAILABILITY",
            "message": "Offer availability unknown",
            "file": null,
            "path": null,
            "object_id": "e03",
            "related_ids": []
          },
          {
            "code": "UNKNOWN_AVAILABILITY",
            "message": "Offer availability unknown",
            "file": null,
            "path": null,
            "object_id": "e05",
            "related_ids": []
          },
          {
            "code": "BOOKING_UNCONFIRMED",
            "message": "Reservation requirement unknown",
            "file": null,
            "path": null,
            "object_id": "e07",
            "related_ids": []
          },
          {
            "code": "UNKNOWN_AVAILABILITY",
            "message": "Offer availability unknown",
            "file": null,
            "path": null,
            "object_id": "e09",
            "related_ids": []
          },
          {
            "code": "UNKNOWN_AVAILABILITY",
            "message": "Offer availability unknown",
            "file": null,
            "path": null,
            "object_id": "e11",
            "related_ids": []
          },
          {
            "code": "BOOKING_UNCONFIRMED",
            "message": "Reservation requirement unknown",
            "file": null,
            "path": null,
            "object_id": "e13",
            "related_ids": []
          },
          {
            "code": "UNKNOWN_AVAILABILITY",
            "message": "Offer availability unknown",
            "file": null,
            "path": null,
            "object_id": "e15",
            "related_ids": []
          },
          {
            "code": "UNKNOWN_AVAILABILITY",
            "message": "Offer availability unknown",
            "file": null,
            "path": null,
            "object_id": "e17",
            "related_ids": []
          },
          {
            "code": "UNKNOWN_AVAILABILITY",
            "message": "Offer availability unknown",
            "file": null,
            "path": null,
            "object_id": "e20",
            "related_ids": []
          },
          {
            "code": "MISSING_SOURCE",
            "message": "Missing source URL/check timestamp: hel_transport_009",
            "file": null,
            "path": null,
            "object_id": null,
            "related_ids": []
          },
          {
            "code": "UNSUPPORTED_FACTS",
            "message": "Unconfirmed fields for hel_transport_009: ['availability', 'price', 'timetable']",
            "file": null,
            "path": null,
            "object_id": null,
            "related_ids": []
          },
          {
            "code": "UNSUPPORTED_FACTS",
            "message": "Unconfirmed fields for hel_place_014: ['booking', 'duration', 'opening_hours', 'price']",
            "file": null,
            "path": null,
            "object_id": null,
            "related_ids": []
          },
          {
            "code": "UNSUPPORTED_FACTS",
            "message": "Unconfirmed fields for hel_place_001: ['booking', 'duration', 'opening_hours', 'price']",
            "file": null,
            "path": null,
            "object_id": null,
            "related_ids": []
          },
          {
            "code": "MISSING_SOURCE",
            "message": "Missing source URL/check timestamp: hel_food_002",
            "file": null,
            "path": null,
            "object_id": null,
            "related_ids": []
          },
          {
            "code": "UNSUPPORTED_FACTS",
            "message": "Unconfirmed fields for hel_food_002: ['booking', 'duration', 'opening_hours', 'price']",
            "file": null,
            "path": null,
            "object_id": null,
            "related_ids": []
          },
          {
            "code": "MISSING_SOURCE",
            "message": "Missing source URL/check timestamp: hel_food_003",
            "file": null,
            "path": null,
            "object_id": null,
            "related_ids": []
          },
          {
            "code": "UNSUPPORTED_FACTS",
            "message": "Unconfirmed fields for hel_food_003: ['booking', 'duration', 'opening_hours', 'price']",
            "file": null,
            "path": null,
            "object_id": null,
            "related_ids": []
          },
          {
            "code": "UNSUPPORTED_FACTS",
            "message": "Unconfirmed fields for hel_place_002: ['booking', 'duration', 'opening_hours', 'price']",
            "file": null,
            "path": null,
            "object_id": null,
            "related_ids": []
          },
          {
            "code": "UNSUPPORTED_FACTS",
            "message": "Unconfirmed fields for hel_place_007: ['booking', 'duration', 'opening_hours', 'price']",
            "file": null,
            "path": null,
            "object_id": null,
            "related_ids": []
          },
          {
            "code": "MISSING_SOURCE",
            "message": "Missing source URL/check timestamp: hel_transport_069",
            "file": null,
            "path": null,
            "object_id": null,
            "related_ids": []
          },
          {
            "code": "UNSUPPORTED_FACTS",
            "message": "Unconfirmed fields for hel_transport_069: ['availability', 'price', 'timetable']",
            "file": null,
            "path": null,
            "object_id": null,
            "related_ids": []
          },
          {
            "code": "MISSING_SOURCE",
            "message": "Missing source URL/check timestamp: hel_stay_003",
            "file": null,
            "path": null,
            "object_id": null,
            "related_ids": []
          },
          {
            "code": "UNSUPPORTED_FACTS",
            "message": "Unconfirmed fields for hel_stay_003: ['availability', 'capacity', 'policies', 'price']",
            "file": null,
            "path": null,
            "object_id": null,
            "related_ids": []
          }
        ]
      },
      {
        "name": "budget",
        "status": "incomplete",
        "message": "Full cost accounting",
        "violations": [],
        "incomplete_data": [
          {
            "code": "UNKNOWN_FULL_PRICE",
            "message": "Full price not confirmed: stay",
            "file": null,
            "path": null,
            "object_id": "hel_stay_003",
            "related_ids": []
          },
          {
            "code": "UNKNOWN_FULL_PRICE",
            "message": "Full price not confirmed: e01",
            "file": null,
            "path": null,
            "object_id": "hel_transport_009",
            "related_ids": []
          },
          {
            "code": "UNKNOWN_FULL_PRICE",
            "message": "Full price not confirmed: e05",
            "file": null,
            "path": null,
            "object_id": "hel_place_001",
            "related_ids": []
          },
          {
            "code": "UNKNOWN_FULL_PRICE",
            "message": "Full price not confirmed: e07",
            "file": null,
            "path": null,
            "object_id": "hel_food_002",
            "related_ids": []
          },
          {
            "code": "UNKNOWN_FULL_PRICE",
            "message": "Full price not confirmed: e13",
            "file": null,
            "path": null,
            "object_id": "hel_food_003",
            "related_ids": []
          },
          {
            "code": "UNKNOWN_FULL_PRICE",
            "message": "Full price not confirmed: e15",
            "file": null,
            "path": null,
            "object_id": "hel_place_002",
            "related_ids": []
          },
          {
            "code": "UNKNOWN_FULL_PRICE",
            "message": "Full price not confirmed: e17",
            "file": null,
            "path": null,
            "object_id": "hel_place_007",
            "related_ids": []
          },
          {
            "code": "UNKNOWN_FULL_PRICE",
            "message": "Full price not confirmed: e20",
            "file": null,
            "path": null,
            "object_id": "hel_transport_069",
            "related_ids": []
          }
        ]
      }
    ],
    "violations": [],
    "incomplete_data": [
      {
        "code": "UNKNOWN_AVAILABILITY",
        "message": "Offer availability unknown",
        "file": null,
        "path": null,
        "object_id": "e01",
        "related_ids": []
      },
      {
        "code": "UNKNOWN_AVAILABILITY",
        "message": "Offer availability unknown",
        "file": null,
        "path": null,
        "object_id": "e03",
        "related_ids": []
      },
      {
        "code": "UNKNOWN_AVAILABILITY",
        "message": "Offer availability unknown",
        "file": null,
        "path": null,
        "object_id": "e05",
        "related_ids": []
      },
      {
        "code": "BOOKING_UNCONFIRMED",
        "message": "Reservation requirement unknown",
        "file": null,
        "path": null,
        "object_id": "e07",
        "related_ids": []
      },
      {
        "code": "UNKNOWN_AVAILABILITY",
        "message": "Offer availability unknown",
        "file": null,
        "path": null,
        "object_id": "e09",
        "related_ids": []
      },
      {
        "code": "UNKNOWN_AVAILABILITY",
        "message": "Offer availability unknown",
        "file": null,
        "path": null,
        "object_id": "e11",
        "related_ids": []
      },
      {
        "code": "BOOKING_UNCONFIRMED",
        "message": "Reservation requirement unknown",
        "file": null,
        "path": null,
        "object_id": "e13",
        "related_ids": []
      },
      {
        "code": "UNKNOWN_AVAILABILITY",
        "message": "Offer availability unknown",
        "file": null,
        "path": null,
        "object_id": "e15",
        "related_ids": []
      },
      {
        "code": "UNKNOWN_AVAILABILITY",
        "message": "Offer availability unknown",
        "file": null,
        "path": null,
        "object_id": "e17",
        "related_ids": []
      },
      {
        "code": "UNKNOWN_AVAILABILITY",
        "message": "Offer availability unknown",
        "file": null,
        "path": null,
        "object_id": "e20",
        "related_ids": []
      },
      {
        "code": "MISSING_SOURCE",
        "message": "Missing source URL/check timestamp: hel_transport_009",
        "file": null,
        "path": null,
        "object_id": null,
        "related_ids": []
      },
      {
        "code": "UNSUPPORTED_FACTS",
        "message": "Unconfirmed fields for hel_transport_009: ['availability', 'price', 'timetable']",
        "file": null,
        "path": null,
        "object_id": null,
        "related_ids": []
      },
      {
        "code": "UNSUPPORTED_FACTS",
        "message": "Unconfirmed fields for hel_place_014: ['booking', 'duration', 'opening_hours', 'price']",
        "file": null,
        "path": null,
        "object_id": null,
        "related_ids": []
      },
      {
        "code": "UNSUPPORTED_FACTS",
        "message": "Unconfirmed fields for hel_place_001: ['booking', 'duration', 'opening_hours', 'price']",
        "file": null,
        "path": null,
        "object_id": null,
        "related_ids": []
      },
      {
        "code": "MISSING_SOURCE",
        "message": "Missing source URL/check timestamp: hel_food_002",
        "file": null,
        "path": null,
        "object_id": null,
        "related_ids": []
      },
      {
        "code": "UNSUPPORTED_FACTS",
        "message": "Unconfirmed fields for hel_food_002: ['booking', 'duration', 'opening_hours', 'price']",
        "file": null,
        "path": null,
        "object_id": null,
        "related_ids": []
      },
      {
        "code": "MISSING_SOURCE",
        "message": "Missing source URL/check timestamp: hel_food_003",
        "file": null,
        "path": null,
        "object_id": null,
        "related_ids": []
      },
      {
        "code": "UNSUPPORTED_FACTS",
        "message": "Unconfirmed fields for hel_food_003: ['booking', 'duration', 'opening_hours', 'price']",
        "file": null,
        "path": null,
        "object_id": null,
        "related_ids": []
      },
      {
        "code": "UNSUPPORTED_FACTS",
        "message": "Unconfirmed fields for hel_place_002: ['booking', 'duration', 'opening_hours', 'price']",
        "file": null,
        "path": null,
        "object_id": null,
        "related_ids": []
      },
      {
        "code": "UNSUPPORTED_FACTS",
        "message": "Unconfirmed fields for hel_place_007: ['booking', 'duration', 'opening_hours', 'price']",
        "file": null,
        "path": null,
        "object_id": null,
        "related_ids": []
      },
      {
        "code": "MISSING_SOURCE",
        "message": "Missing source URL/check timestamp: hel_transport_069",
        "file": null,
        "path": null,
        "object_id": null,
        "related_ids": []
      },
      {
        "code": "UNSUPPORTED_FACTS",
        "message": "Unconfirmed fields for hel_transport_069: ['availability', 'price', 'timetable']",
        "file": null,
        "path": null,
        "object_id": null,
        "related_ids": []
      },
      {
        "code": "MISSING_SOURCE",
        "message": "Missing source URL/check timestamp: hel_stay_003",
        "file": null,
        "path": null,
        "object_id": null,
        "related_ids": []
      },
      {
        "code": "UNSUPPORTED_FACTS",
        "message": "Unconfirmed fields for hel_stay_003: ['availability', 'capacity', 'policies', 'price']",
        "file": null,
        "path": null,
        "object_id": null,
        "related_ids": []
      },
      {
        "code": "UNKNOWN_FULL_PRICE",
        "message": "Full price not confirmed: stay",
        "file": null,
        "path": null,
        "object_id": "hel_stay_003",
        "related_ids": []
      },
      {
        "code": "UNKNOWN_FULL_PRICE",
        "message": "Full price not confirmed: e01",
        "file": null,
        "path": null,
        "object_id": "hel_transport_009",
        "related_ids": []
      },
      {
        "code": "UNKNOWN_FULL_PRICE",
        "message": "Full price not confirmed: e05",
        "file": null,
        "path": null,
        "object_id": "hel_place_001",
        "related_ids": []
      },
      {
        "code": "UNKNOWN_FULL_PRICE",
        "message": "Full price not confirmed: e07",
        "file": null,
        "path": null,
        "object_id": "hel_food_002",
        "related_ids": []
      },
      {
        "code": "UNKNOWN_FULL_PRICE",
        "message": "Full price not confirmed: e13",
        "file": null,
        "path": null,
        "object_id": "hel_food_003",
        "related_ids": []
      },
      {
        "code": "UNKNOWN_FULL_PRICE",
        "message": "Full price not confirmed: e15",
        "file": null,
        "path": null,
        "object_id": "hel_place_002",
        "related_ids": []
      },
      {
        "code": "UNKNOWN_FULL_PRICE",
        "message": "Full price not confirmed: e17",
        "file": null,
        "path": null,
        "object_id": "hel_place_007",
        "related_ids": []
      },
      {
        "code": "UNKNOWN_FULL_PRICE",
        "message": "Full price not confirmed: e20",
        "file": null,
        "path": null,
        "object_id": "hel_transport_069",
        "related_ids": []
      }
    ],
    "input_errors": [],
    "not_implemented": [],
    "full_trip_feasibility_evaluated": true,
    "cost": {
      "lines": [
        {
          "label": "stay",
          "reference_id": "hel_stay_003",
          "quantity": 1,
          "unit_minor": 22400,
          "cost_minor": 22400,
          "full_price_confirmed": false,
          "synthetic_assumption": false,
          "condition_price_defined": false
        },
        {
          "label": "e01",
          "reference_id": "hel_transport_009",
          "quantity": 2,
          "unit_minor": 2190,
          "cost_minor": 4380,
          "full_price_confirmed": false,
          "synthetic_assumption": false,
          "condition_price_defined": false
        },
        {
          "label": "e03",
          "reference_id": "hel_place_014",
          "quantity": 2,
          "unit_minor": 0,
          "cost_minor": 0,
          "full_price_confirmed": true,
          "synthetic_assumption": false,
          "condition_price_defined": true
        },
        {
          "label": "e05",
          "reference_id": "hel_place_001",
          "quantity": 2,
          "unit_minor": 2300,
          "cost_minor": 4600,
          "full_price_confirmed": false,
          "synthetic_assumption": false,
          "condition_price_defined": false
        },
        {
          "label": "e07",
          "reference_id": "hel_food_002",
          "quantity": 2,
          "unit_minor": 1890,
          "cost_minor": 3780,
          "full_price_confirmed": false,
          "synthetic_assumption": false,
          "condition_price_defined": false
        },
        {
          "label": "e13",
          "reference_id": "hel_food_003",
          "quantity": 2,
          "unit_minor": 880,
          "cost_minor": 1760,
          "full_price_confirmed": false,
          "synthetic_assumption": false,
          "condition_price_defined": false
        },
        {
          "label": "e15",
          "reference_id": "hel_place_002",
          "quantity": 2,
          "unit_minor": 2300,
          "cost_minor": 4600,
          "full_price_confirmed": false,
          "synthetic_assumption": false,
          "condition_price_defined": false
        },
        {
          "label": "e17",
          "reference_id": "hel_place_007",
          "quantity": 2,
          "unit_minor": 1700,
          "cost_minor": 3400,
          "full_price_confirmed": false,
          "synthetic_assumption": false,
          "condition_price_defined": false
        },
        {
          "label": "e20",
          "reference_id": "hel_transport_069",
          "quantity": 2,
          "unit_minor": 1990,
          "cost_minor": 3980,
          "full_price_confirmed": false,
          "synthetic_assumption": false,
          "condition_price_defined": false
        }
      ],
      "total_minor": null,
      "estimate_minor": 48900,
      "currency": "EUR",
      "city_fares": {
        "status": "ok",
        "currency": "EUR",
        "total_minor": 0,
        "tickets": []
      },
      "violations": [],
      "incomplete_data": [
        {
          "code": "UNKNOWN_FULL_PRICE",
          "message": "Full price not confirmed: stay",
          "file": null,
          "path": null,
          "object_id": "hel_stay_003",
          "related_ids": []
        },
        {
          "code": "UNKNOWN_FULL_PRICE",
          "message": "Full price not confirmed: e01",
          "file": null,
          "path": null,
          "object_id": "hel_transport_009",
          "related_ids": []
        },
        {
          "code": "UNKNOWN_FULL_PRICE",
          "message": "Full price not confirmed: e05",
          "file": null,
          "path": null,
          "object_id": "hel_place_001",
          "related_ids": []
        },
        {
          "code": "UNKNOWN_FULL_PRICE",
          "message": "Full price not confirmed: e07",
          "file": null,
          "path": null,
          "object_id": "hel_food_002",
          "related_ids": []
        },
        {
          "code": "UNKNOWN_FULL_PRICE",
          "message": "Full price not confirmed: e13",
          "file": null,
          "path": null,
          "object_id": "hel_food_003",
          "related_ids": []
        },
        {
          "code": "UNKNOWN_FULL_PRICE",
          "message": "Full price not confirmed: e15",
          "file": null,
          "path": null,
          "object_id": "hel_place_002",
          "related_ids": []
        },
        {
          "code": "UNKNOWN_FULL_PRICE",
          "message": "Full price not confirmed: e17",
          "file": null,
          "path": null,
          "object_id": "hel_place_007",
          "related_ids": []
        },
        {
          "code": "UNKNOWN_FULL_PRICE",
          "message": "Full price not confirmed: e20",
          "file": null,
          "path": null,
          "object_id": "hel_transport_069",
          "related_ids": []
        }
      ]
    }
  },
  "snapshot_feasibility": {
    "policy": "helsinki_snapshot_v1",
    "status": "passed",
    "strict_exit_code": 3,
    "experimental_total_minor": 48900,
    "currency": "EUR",
    "violations": [],
    "blockers": [],
    "assumptions": [
      {
        "rule": "listed_offer_available_in_snapshot",
        "reference_id": "hel_transport_009",
        "strict_issue": {
          "code": "UNKNOWN_AVAILABILITY",
          "message": "Offer availability unknown",
          "file": null,
          "path": null,
          "object_id": "e01",
          "related_ids": []
        }
      },
      {
        "rule": "catalogued_visit_open_during_saved_hours",
        "reference_id": "hel_place_014",
        "strict_issue": {
          "code": "UNKNOWN_AVAILABILITY",
          "message": "Offer availability unknown",
          "file": null,
          "path": null,
          "object_id": "e03",
          "related_ids": []
        }
      },
      {
        "rule": "catalogued_visit_open_during_saved_hours",
        "reference_id": "hel_place_001",
        "strict_issue": {
          "code": "UNKNOWN_AVAILABILITY",
          "message": "Offer availability unknown",
          "file": null,
          "path": null,
          "object_id": "e05",
          "related_ids": []
        }
      },
      {
        "rule": "cafes_modelled_as_walk_in",
        "reference_id": "hel_food_002",
        "strict_issue": {
          "code": "BOOKING_UNCONFIRMED",
          "message": "Reservation requirement unknown",
          "file": null,
          "path": null,
          "object_id": "e07",
          "related_ids": []
        }
      },
      {
        "rule": "listed_offer_available_in_snapshot",
        "reference_id": "hel_stay_003",
        "strict_issue": {
          "code": "UNKNOWN_AVAILABILITY",
          "message": "Offer availability unknown",
          "file": null,
          "path": null,
          "object_id": "e09",
          "related_ids": []
        }
      },
      {
        "rule": "listed_offer_available_in_snapshot",
        "reference_id": "hel_stay_003",
        "strict_issue": {
          "code": "UNKNOWN_AVAILABILITY",
          "message": "Offer availability unknown",
          "file": null,
          "path": null,
          "object_id": "e11",
          "related_ids": []
        }
      },
      {
        "rule": "cafes_modelled_as_walk_in",
        "reference_id": "hel_food_003",
        "strict_issue": {
          "code": "BOOKING_UNCONFIRMED",
          "message": "Reservation requirement unknown",
          "file": null,
          "path": null,
          "object_id": "e13",
          "related_ids": []
        }
      },
      {
        "rule": "catalogued_visit_open_during_saved_hours",
        "reference_id": "hel_place_002",
        "strict_issue": {
          "code": "UNKNOWN_AVAILABILITY",
          "message": "Offer availability unknown",
          "file": null,
          "path": null,
          "object_id": "e15",
          "related_ids": []
        }
      },
      {
        "rule": "catalogued_visit_open_during_saved_hours",
        "reference_id": "hel_place_007",
        "strict_issue": {
          "code": "UNKNOWN_AVAILABILITY",
          "message": "Offer availability unknown",
          "file": null,
          "path": null,
          "object_id": "e17",
          "related_ids": []
        }
      },
      {
        "rule": "listed_offer_available_in_snapshot",
        "reference_id": "hel_transport_069",
        "strict_issue": {
          "code": "UNKNOWN_AVAILABILITY",
          "message": "Offer availability unknown",
          "file": null,
          "path": null,
          "object_id": "e20",
          "related_ids": []
        }
      },
      {
        "rule": "catalog_fields_with_source_url_used_as_frozen_inputs",
        "reference_id": "hel_transport_009",
        "strict_issue": {
          "code": "MISSING_SOURCE",
          "message": "Missing source URL/check timestamp: hel_transport_009",
          "file": null,
          "path": null,
          "object_id": null,
          "related_ids": []
        }
      },
      {
        "rule": "catalog_fields_with_source_url_used_as_frozen_inputs",
        "reference_id": "hel_transport_009",
        "strict_issue": {
          "code": "UNSUPPORTED_FACTS",
          "message": "Unconfirmed fields for hel_transport_009: ['availability', 'price', 'timetable']",
          "file": null,
          "path": null,
          "object_id": null,
          "related_ids": []
        }
      },
      {
        "rule": "catalog_fields_with_source_url_used_as_frozen_inputs",
        "reference_id": "hel_place_014",
        "strict_issue": {
          "code": "UNSUPPORTED_FACTS",
          "message": "Unconfirmed fields for hel_place_014: ['booking', 'duration', 'opening_hours', 'price']",
          "file": null,
          "path": null,
          "object_id": null,
          "related_ids": []
        }
      },
      {
        "rule": "catalog_fields_with_source_url_used_as_frozen_inputs",
        "reference_id": "hel_place_001",
        "strict_issue": {
          "code": "UNSUPPORTED_FACTS",
          "message": "Unconfirmed fields for hel_place_001: ['booking', 'duration', 'opening_hours', 'price']",
          "file": null,
          "path": null,
          "object_id": null,
          "related_ids": []
        }
      },
      {
        "rule": "catalog_fields_with_source_url_used_as_frozen_inputs",
        "reference_id": "hel_food_002",
        "strict_issue": {
          "code": "MISSING_SOURCE",
          "message": "Missing source URL/check timestamp: hel_food_002",
          "file": null,
          "path": null,
          "object_id": null,
          "related_ids": []
        }
      },
      {
        "rule": "catalog_fields_with_source_url_used_as_frozen_inputs",
        "reference_id": "hel_food_002",
        "strict_issue": {
          "code": "UNSUPPORTED_FACTS",
          "message": "Unconfirmed fields for hel_food_002: ['booking', 'duration', 'opening_hours', 'price']",
          "file": null,
          "path": null,
          "object_id": null,
          "related_ids": []
        }
      },
      {
        "rule": "catalog_fields_with_source_url_used_as_frozen_inputs",
        "reference_id": "hel_food_003",
        "strict_issue": {
          "code": "MISSING_SOURCE",
          "message": "Missing source URL/check timestamp: hel_food_003",
          "file": null,
          "path": null,
          "object_id": null,
          "related_ids": []
        }
      },
      {
        "rule": "catalog_fields_with_source_url_used_as_frozen_inputs",
        "reference_id": "hel_food_003",
        "strict_issue": {
          "code": "UNSUPPORTED_FACTS",
          "message": "Unconfirmed fields for hel_food_003: ['booking', 'duration', 'opening_hours', 'price']",
          "file": null,
          "path": null,
          "object_id": null,
          "related_ids": []
        }
      },
      {
        "rule": "catalog_fields_with_source_url_used_as_frozen_inputs",
        "reference_id": "hel_place_002",
        "strict_issue": {
          "code": "UNSUPPORTED_FACTS",
          "message": "Unconfirmed fields for hel_place_002: ['booking', 'duration', 'opening_hours', 'price']",
          "file": null,
          "path": null,
          "object_id": null,
          "related_ids": []
        }
      },
      {
        "rule": "catalog_fields_with_source_url_used_as_frozen_inputs",
        "reference_id": "hel_place_007",
        "strict_issue": {
          "code": "UNSUPPORTED_FACTS",
          "message": "Unconfirmed fields for hel_place_007: ['booking', 'duration', 'opening_hours', 'price']",
          "file": null,
          "path": null,
          "object_id": null,
          "related_ids": []
        }
      },
      {
        "rule": "catalog_fields_with_source_url_used_as_frozen_inputs",
        "reference_id": "hel_transport_069",
        "strict_issue": {
          "code": "MISSING_SOURCE",
          "message": "Missing source URL/check timestamp: hel_transport_069",
          "file": null,
          "path": null,
          "object_id": null,
          "related_ids": []
        }
      },
      {
        "rule": "catalog_fields_with_source_url_used_as_frozen_inputs",
        "reference_id": "hel_transport_069",
        "strict_issue": {
          "code": "UNSUPPORTED_FACTS",
          "message": "Unconfirmed fields for hel_transport_069: ['availability', 'price', 'timetable']",
          "file": null,
          "path": null,
          "object_id": null,
          "related_ids": []
        }
      },
      {
        "rule": "catalog_fields_with_source_url_used_as_frozen_inputs",
        "reference_id": "hel_stay_003",
        "strict_issue": {
          "code": "MISSING_SOURCE",
          "message": "Missing source URL/check timestamp: hel_stay_003",
          "file": null,
          "path": null,
          "object_id": null,
          "related_ids": []
        }
      },
      {
        "rule": "catalog_fields_with_source_url_used_as_frozen_inputs",
        "reference_id": "hel_stay_003",
        "strict_issue": {
          "code": "UNSUPPORTED_FACTS",
          "message": "Unconfirmed fields for hel_stay_003: ['availability', 'capacity', 'policies', 'price']",
          "file": null,
          "path": null,
          "object_id": null,
          "related_ids": []
        }
      },
      {
        "rule": "fixed_snapshot_quote",
        "reference_id": "hel_stay_003",
        "strict_issue": {
          "code": "UNKNOWN_FULL_PRICE",
          "message": "Full price not confirmed: stay",
          "file": null,
          "path": null,
          "object_id": "hel_stay_003",
          "related_ids": []
        }
      },
      {
        "rule": "fixed_snapshot_quote",
        "reference_id": "hel_transport_009",
        "strict_issue": {
          "code": "UNKNOWN_FULL_PRICE",
          "message": "Full price not confirmed: e01",
          "file": null,
          "path": null,
          "object_id": "hel_transport_009",
          "related_ids": []
        }
      },
      {
        "rule": "fixed_snapshot_quote",
        "reference_id": "hel_place_001",
        "strict_issue": {
          "code": "UNKNOWN_FULL_PRICE",
          "message": "Full price not confirmed: e05",
          "file": null,
          "path": null,
          "object_id": "hel_place_001",
          "related_ids": []
        }
      },
      {
        "rule": "food_catalog_estimate",
        "reference_id": "hel_food_002",
        "strict_issue": {
          "code": "UNKNOWN_FULL_PRICE",
          "message": "Full price not confirmed: e07",
          "file": null,
          "path": null,
          "object_id": "hel_food_002",
          "related_ids": []
        }
      },
      {
        "rule": "food_catalog_estimate",
        "reference_id": "hel_food_003",
        "strict_issue": {
          "code": "UNKNOWN_FULL_PRICE",
          "message": "Full price not confirmed: e13",
          "file": null,
          "path": null,
          "object_id": "hel_food_003",
          "related_ids": []
        }
      },
      {
        "rule": "fixed_snapshot_quote",
        "reference_id": "hel_place_002",
        "strict_issue": {
          "code": "UNKNOWN_FULL_PRICE",
          "message": "Full price not confirmed: e15",
          "file": null,
          "path": null,
          "object_id": "hel_place_002",
          "related_ids": []
        }
      },
      {
        "rule": "fixed_snapshot_quote",
        "reference_id": "hel_place_007",
        "strict_issue": {
          "code": "UNKNOWN_FULL_PRICE",
          "message": "Full price not confirmed: e17",
          "file": null,
          "path": null,
          "object_id": "hel_place_007",
          "related_ids": []
        }
      },
      {
        "rule": "fixed_snapshot_quote",
        "reference_id": "hel_transport_069",
        "strict_issue": {
          "code": "UNKNOWN_FULL_PRICE",
          "message": "Full price not confirmed: e20",
          "file": null,
          "path": null,
          "object_id": "hel_transport_069",
          "related_ids": []
        }
      }
    ],
    "input_errors": [],
    "lines": [
      {
        "label": "stay",
        "reference_id": "hel_stay_003",
        "quantity": 1,
        "unit_minor": 22400,
        "cost_minor": 22400,
        "full_price_confirmed": false,
        "synthetic_assumption": false,
        "condition_price_defined": false,
        "snapshot_price_basis": "fixed_snapshot_quote"
      },
      {
        "label": "e01",
        "reference_id": "hel_transport_009",
        "quantity": 2,
        "unit_minor": 2190,
        "cost_minor": 4380,
        "full_price_confirmed": false,
        "synthetic_assumption": false,
        "condition_price_defined": false,
        "snapshot_price_basis": "fixed_snapshot_quote"
      },
      {
        "label": "e03",
        "reference_id": "hel_place_014",
        "quantity": 2,
        "unit_minor": 0,
        "cost_minor": 0,
        "full_price_confirmed": true,
        "synthetic_assumption": false,
        "condition_price_defined": true,
        "snapshot_price_basis": "fixed_snapshot_quote"
      },
      {
        "label": "e05",
        "reference_id": "hel_place_001",
        "quantity": 2,
        "unit_minor": 2300,
        "cost_minor": 4600,
        "full_price_confirmed": false,
        "synthetic_assumption": false,
        "condition_price_defined": false,
        "snapshot_price_basis": "fixed_snapshot_quote"
      },
      {
        "label": "e07",
        "reference_id": "hel_food_002",
        "quantity": 2,
        "unit_minor": 1890,
        "cost_minor": 3780,
        "full_price_confirmed": false,
        "synthetic_assumption": false,
        "condition_price_defined": false,
        "snapshot_price_basis": "estimated_food"
      },
      {
        "label": "e13",
        "reference_id": "hel_food_003",
        "quantity": 2,
        "unit_minor": 880,
        "cost_minor": 1760,
        "full_price_confirmed": false,
        "synthetic_assumption": false,
        "condition_price_defined": false,
        "snapshot_price_basis": "estimated_food"
      },
      {
        "label": "e15",
        "reference_id": "hel_place_002",
        "quantity": 2,
        "unit_minor": 2300,
        "cost_minor": 4600,
        "full_price_confirmed": false,
        "synthetic_assumption": false,
        "condition_price_defined": false,
        "snapshot_price_basis": "fixed_snapshot_quote"
      },
      {
        "label": "e17",
        "reference_id": "hel_place_007",
        "quantity": 2,
        "unit_minor": 1700,
        "cost_minor": 3400,
        "full_price_confirmed": false,
        "synthetic_assumption": false,
        "condition_price_defined": false,
        "snapshot_price_basis": "fixed_snapshot_quote"
      },
      {
        "label": "e20",
        "reference_id": "hel_transport_069",
        "quantity": 2,
        "unit_minor": 1990,
        "cost_minor": 3980,
        "full_price_confirmed": false,
        "synthetic_assumption": false,
        "condition_price_defined": false,
        "snapshot_price_basis": "fixed_snapshot_quote"
      }
    ]
  }
}
```

</details>

<details><summary>Evaluator, совпавший с независимым replay</summary>

```json
{
  "scenario_id": "helsinki_smoke_01",
  "run_id": "helsinki_smoke_01-task17-sequential-06",
  "architecture": "workflow",
  "evaluation_mode": "strict",
  "assumptions_hash": null,
  "mode": "real",
  "metrics": {
    "expected": "feasible",
    "success_at_1": false,
    "success_at_5": false,
    "feasible_at_1": false,
    "feasible_at_5": false,
    "valid_fraction": 0,
    "utility_at_1": 0,
    "best_utility": 0,
    "conflict_correct": null,
    "llm_calls": 12,
    "llm_attempts": 12,
    "input_tokens": 26676,
    "cached_input_tokens": 4480,
    "output_tokens": 1656,
    "tools": 10,
    "questions": 0,
    "errors": 0,
    "cost_usd": 0.05988,
    "usage_complete": true,
    "token_usage_complete": true,
    "tool_attempts": 10,
    "invalid_tool_attempts": 0,
    "reported_provider_cost_usd": 0.05988,
    "provider_cost_reports": 12,
    "schedule_attempts": 6,
    "schedule_seconds": 1.3583477999927709,
    "schedule_route_seconds": 1.0792741000113892,
    "routing_tools": 1,
    "routing_get_route_matrix_calls": 1,
    "valhalla_http_attempts": 45,
    "compiler_route_requests": 14,
    "compiler_route_reuses": 14,
    "compiler_attempts": 2,
    "compiler_saved_route_reads": 16,
    "seconds": 25.24303830000281,
    "limits": {
      "llm_attempts": 30,
      "input_tokens": 100000,
      "output_tokens": 12000,
      "tools": 45,
      "questions": 3,
      "seconds": 600,
      "max_output_tokens": 3000,
      "cost_usd": 0.3,
      "valhalla_http_attempts": 60,
      "search_page_size": 3
    },
    "submitted_count": 1,
    "submitted_valid_fraction": 0.0,
    "candidate_valid_fraction": null,
    "conditional_plan_count": 1,
    "route_cache_hits": 0
  },
  "plans": [],
  "conditional_plans": [
    {
      "conditional": true,
      "conditions": [
        {
          "code": "UNKNOWN_AVAILABILITY",
          "message": "Offer availability unknown",
          "file": null,
          "path": null,
          "object_id": "e01",
          "related_ids": []
        },
        {
          "code": "UNKNOWN_AVAILABILITY",
          "message": "Offer availability unknown",
          "file": null,
          "path": null,
          "object_id": "e03",
          "related_ids": []
        },
        {
          "code": "UNKNOWN_AVAILABILITY",
          "message": "Offer availability unknown",
          "file": null,
          "path": null,
          "object_id": "e05",
          "related_ids": []
        },
        {
          "code": "BOOKING_UNCONFIRMED",
          "message": "Reservation requirement unknown",
          "file": null,
          "path": null,
          "object_id": "e07",
          "related_ids": []
        },
        {
          "code": "UNKNOWN_AVAILABILITY",
          "message": "Offer availability unknown",
          "file": null,
          "path": null,
          "object_id": "e09",
          "related_ids": []
        },
        {
          "code": "UNKNOWN_AVAILABILITY",
          "message": "Offer availability unknown",
          "file": null,
          "path": null,
          "object_id": "e11",
          "related_ids": []
        },
        {
          "code": "BOOKING_UNCONFIRMED",
          "message": "Reservation requirement unknown",
          "file": null,
          "path": null,
          "object_id": "e13",
          "related_ids": []
        },
        {
          "code": "UNKNOWN_AVAILABILITY",
          "message": "Offer availability unknown",
          "file": null,
          "path": null,
          "object_id": "e15",
          "related_ids": []
        },
        {
          "code": "UNKNOWN_AVAILABILITY",
          "message": "Offer availability unknown",
          "file": null,
          "path": null,
          "object_id": "e17",
          "related_ids": []
        },
        {
          "code": "UNKNOWN_AVAILABILITY",
          "message": "Offer availability unknown",
          "file": null,
          "path": null,
          "object_id": "e20",
          "related_ids": []
        },
        {
          "code": "MISSING_SOURCE",
          "message": "Missing source URL/check timestamp: hel_transport_009",
          "file": null,
          "path": null,
          "object_id": null,
          "related_ids": []
        },
        {
          "code": "UNSUPPORTED_FACTS",
          "message": "Unconfirmed fields for hel_transport_009: ['availability', 'price', 'timetable']",
          "file": null,
          "path": null,
          "object_id": null,
          "related_ids": []
        },
        {
          "code": "UNSUPPORTED_FACTS",
          "message": "Unconfirmed fields for hel_place_014: ['booking', 'duration', 'opening_hours', 'price']",
          "file": null,
          "path": null,
          "object_id": null,
          "related_ids": []
        },
        {
          "code": "UNSUPPORTED_FACTS",
          "message": "Unconfirmed fields for hel_place_001: ['booking', 'duration', 'opening_hours', 'price']",
          "file": null,
          "path": null,
          "object_id": null,
          "related_ids": []
        },
        {
          "code": "MISSING_SOURCE",
          "message": "Missing source URL/check timestamp: hel_food_002",
          "file": null,
          "path": null,
          "object_id": null,
          "related_ids": []
        },
        {
          "code": "UNSUPPORTED_FACTS",
          "message": "Unconfirmed fields for hel_food_002: ['booking', 'duration', 'opening_hours', 'price']",
          "file": null,
          "path": null,
          "object_id": null,
          "related_ids": []
        },
        {
          "code": "MISSING_SOURCE",
          "message": "Missing source URL/check timestamp: hel_food_003",
          "file": null,
          "path": null,
          "object_id": null,
          "related_ids": []
        },
        {
          "code": "UNSUPPORTED_FACTS",
          "message": "Unconfirmed fields for hel_food_003: ['booking', 'duration', 'opening_hours', 'price']",
          "file": null,
          "path": null,
          "object_id": null,
          "related_ids": []
        },
        {
          "code": "UNSUPPORTED_FACTS",
          "message": "Unconfirmed fields for hel_place_002: ['booking', 'duration', 'opening_hours', 'price']",
          "file": null,
          "path": null,
          "object_id": null,
          "related_ids": []
        },
        {
          "code": "UNSUPPORTED_FACTS",
          "message": "Unconfirmed fields for hel_place_007: ['booking', 'duration', 'opening_hours', 'price']",
          "file": null,
          "path": null,
          "object_id": null,
          "related_ids": []
        },
        {
          "code": "MISSING_SOURCE",
          "message": "Missing source URL/check timestamp: hel_transport_069",
          "file": null,
          "path": null,
          "object_id": null,
          "related_ids": []
        },
        {
          "code": "UNSUPPORTED_FACTS",
          "message": "Unconfirmed fields for hel_transport_069: ['availability', 'price', 'timetable']",
          "file": null,
          "path": null,
          "object_id": null,
          "related_ids": []
        },
        {
          "code": "MISSING_SOURCE",
          "message": "Missing source URL/check timestamp: hel_stay_003",
          "file": null,
          "path": null,
          "object_id": null,
          "related_ids": []
        },
        {
          "code": "UNSUPPORTED_FACTS",
          "message": "Unconfirmed fields for hel_stay_003: ['availability', 'capacity', 'policies', 'price']",
          "file": null,
          "path": null,
          "object_id": null,
          "related_ids": []
        },
        {
          "code": "UNKNOWN_FULL_PRICE",
          "message": "Full price not confirmed: stay",
          "file": null,
          "path": null,
          "object_id": "hel_stay_003",
          "related_ids": []
        },
        {
          "code": "UNKNOWN_FULL_PRICE",
          "message": "Full price not confirmed: e01",
          "file": null,
          "path": null,
          "object_id": "hel_transport_009",
          "related_ids": []
        },
        {
          "code": "UNKNOWN_FULL_PRICE",
          "message": "Full price not confirmed: e05",
          "file": null,
          "path": null,
          "object_id": "hel_place_001",
          "related_ids": []
        },
        {
          "code": "UNKNOWN_FULL_PRICE",
          "message": "Full price not confirmed: e07",
          "file": null,
          "path": null,
          "object_id": "hel_food_002",
          "related_ids": []
        },
        {
          "code": "UNKNOWN_FULL_PRICE",
          "message": "Full price not confirmed: e13",
          "file": null,
          "path": null,
          "object_id": "hel_food_003",
          "related_ids": []
        },
        {
          "code": "UNKNOWN_FULL_PRICE",
          "message": "Full price not confirmed: e15",
          "file": null,
          "path": null,
          "object_id": "hel_place_002",
          "related_ids": []
        },
        {
          "code": "UNKNOWN_FULL_PRICE",
          "message": "Full price not confirmed: e17",
          "file": null,
          "path": null,
          "object_id": "hel_place_007",
          "related_ids": []
        },
        {
          "code": "UNKNOWN_FULL_PRICE",
          "message": "Full price not confirmed: e20",
          "file": null,
          "path": null,
          "object_id": "hel_transport_069",
          "related_ids": []
        }
      ],
      "report": {
        "scope": "full",
        "evaluation_mode": "strict",
        "assumptions_hash": null,
        "overall_status": "incomplete",
        "exit_code": 3,
        "scenario_id": "helsinki_smoke_01",
        "snapshot_id": "helsinki_2026_12_19",
        "is_template": {
          "transport": false,
          "stays": false,
          "places": false,
          "food": false,
          "transfers": false,
          "scenario": false,
          "plan": false
        },
        "loaded_counts": {
          "transport": 122,
          "stays": 146,
          "places": 40,
          "food": 40,
          "transfers": 0
        },
        "event_count": 20,
        "valid_complete_interval_count": 20,
        "checks": [
          {
            "name": "snapshot_consistency",
            "status": "passed",
            "message": "Все семь файлов относятся к одному snapshot_id.",
            "violations": [],
            "incomplete_data": []
          },
          {
            "name": "identifier_uniqueness",
            "status": "passed",
            "message": "ID записей каталогов и событий уникальны.",
            "violations": [],
            "incomplete_data": []
          },
          {
            "name": "station_consistency",
            "status": "passed",
            "message": "Повторы станций согласованы; пересечений ID станций и объектов нет.",
            "violations": [],
            "incomplete_data": []
          },
          {
            "name": "scenario_link",
            "status": "passed",
            "message": "План ссылается на загруженный сценарий.",
            "violations": [],
            "incomplete_data": []
          },
          {
            "name": "selected_stay_reference",
            "status": "passed",
            "message": "Выбранное проживание существует в stays.",
            "violations": [],
            "incomplete_data": []
          },
          {
            "name": "required_place_references",
            "status": "passed",
            "message": "Все обязательные места существуют в places.",
            "violations": [],
            "incomplete_data": []
          },
          {
            "name": "transfer_endpoint_references",
            "status": "passed",
            "message": "Все from_id/to_id перемещений ссылаются на известные точки.",
            "violations": [],
            "incomplete_data": []
          },
          {
            "name": "event_references",
            "status": "passed",
            "message": "Все события ссылаются на объекты допустимого типа.",
            "violations": [],
            "incomplete_data": []
          },
          {
            "name": "event_intervals",
            "status": "passed",
            "message": "Все события имеют корректные полные интервалы.",
            "violations": [],
            "incomplete_data": []
          },
          {
            "name": "event_overlaps",
            "status": "passed",
            "message": "Пересечений между всеми событиями нет.",
            "violations": [],
            "incomplete_data": []
          },
          {
            "name": "trip_feasibility",
            "status": "incomplete",
            "message": "Full trip constraints",
            "violations": [],
            "incomplete_data": [
              {
                "code": "UNKNOWN_AVAILABILITY",
                "message": "Offer availability unknown",
                "file": null,
                "path": null,
                "object_id": "e01",
                "related_ids": []
              },
              {
                "code": "UNKNOWN_AVAILABILITY",
                "message": "Offer availability unknown",
                "file": null,
                "path": null,
                "object_id": "e03",
                "related_ids": []
              },
              {
                "code": "UNKNOWN_AVAILABILITY",
                "message": "Offer availability unknown",
                "file": null,
                "path": null,
                "object_id": "e05",
                "related_ids": []
              },
              {
                "code": "BOOKING_UNCONFIRMED",
                "message": "Reservation requirement unknown",
                "file": null,
                "path": null,
                "object_id": "e07",
                "related_ids": []
              },
              {
                "code": "UNKNOWN_AVAILABILITY",
                "message": "Offer availability unknown",
                "file": null,
                "path": null,
                "object_id": "e09",
                "related_ids": []
              },
              {
                "code": "UNKNOWN_AVAILABILITY",
                "message": "Offer availability unknown",
                "file": null,
                "path": null,
                "object_id": "e11",
                "related_ids": []
              },
              {
                "code": "BOOKING_UNCONFIRMED",
                "message": "Reservation requirement unknown",
                "file": null,
                "path": null,
                "object_id": "e13",
                "related_ids": []
              },
              {
                "code": "UNKNOWN_AVAILABILITY",
                "message": "Offer availability unknown",
                "file": null,
                "path": null,
                "object_id": "e15",
                "related_ids": []
              },
              {
                "code": "UNKNOWN_AVAILABILITY",
                "message": "Offer availability unknown",
                "file": null,
                "path": null,
                "object_id": "e17",
                "related_ids": []
              },
              {
                "code": "UNKNOWN_AVAILABILITY",
                "message": "Offer availability unknown",
                "file": null,
                "path": null,
                "object_id": "e20",
                "related_ids": []
              },
              {
                "code": "MISSING_SOURCE",
                "message": "Missing source URL/check timestamp: hel_transport_009",
                "file": null,
                "path": null,
                "object_id": null,
                "related_ids": []
              },
              {
                "code": "UNSUPPORTED_FACTS",
                "message": "Unconfirmed fields for hel_transport_009: ['availability', 'price', 'timetable']",
                "file": null,
                "path": null,
                "object_id": null,
                "related_ids": []
              },
              {
                "code": "UNSUPPORTED_FACTS",
                "message": "Unconfirmed fields for hel_place_014: ['booking', 'duration', 'opening_hours', 'price']",
                "file": null,
                "path": null,
                "object_id": null,
                "related_ids": []
              },
              {
                "code": "UNSUPPORTED_FACTS",
                "message": "Unconfirmed fields for hel_place_001: ['booking', 'duration', 'opening_hours', 'price']",
                "file": null,
                "path": null,
                "object_id": null,
                "related_ids": []
              },
              {
                "code": "MISSING_SOURCE",
                "message": "Missing source URL/check timestamp: hel_food_002",
                "file": null,
                "path": null,
                "object_id": null,
                "related_ids": []
              },
              {
                "code": "UNSUPPORTED_FACTS",
                "message": "Unconfirmed fields for hel_food_002: ['booking', 'duration', 'opening_hours', 'price']",
                "file": null,
                "path": null,
                "object_id": null,
                "related_ids": []
              },
              {
                "code": "MISSING_SOURCE",
                "message": "Missing source URL/check timestamp: hel_food_003",
                "file": null,
                "path": null,
                "object_id": null,
                "related_ids": []
              },
              {
                "code": "UNSUPPORTED_FACTS",
                "message": "Unconfirmed fields for hel_food_003: ['booking', 'duration', 'opening_hours', 'price']",
                "file": null,
                "path": null,
                "object_id": null,
                "related_ids": []
              },
              {
                "code": "UNSUPPORTED_FACTS",
                "message": "Unconfirmed fields for hel_place_002: ['booking', 'duration', 'opening_hours', 'price']",
                "file": null,
                "path": null,
                "object_id": null,
                "related_ids": []
              },
              {
                "code": "UNSUPPORTED_FACTS",
                "message": "Unconfirmed fields for hel_place_007: ['booking', 'duration', 'opening_hours', 'price']",
                "file": null,
                "path": null,
                "object_id": null,
                "related_ids": []
              },
              {
                "code": "MISSING_SOURCE",
                "message": "Missing source URL/check timestamp: hel_transport_069",
                "file": null,
                "path": null,
                "object_id": null,
                "related_ids": []
              },
              {
                "code": "UNSUPPORTED_FACTS",
                "message": "Unconfirmed fields for hel_transport_069: ['availability', 'price', 'timetable']",
                "file": null,
                "path": null,
                "object_id": null,
                "related_ids": []
              },
              {
                "code": "MISSING_SOURCE",
                "message": "Missing source URL/check timestamp: hel_stay_003",
                "file": null,
                "path": null,
                "object_id": null,
                "related_ids": []
              },
              {
                "code": "UNSUPPORTED_FACTS",
                "message": "Unconfirmed fields for hel_stay_003: ['availability', 'capacity', 'policies', 'price']",
                "file": null,
                "path": null,
                "object_id": null,
                "related_ids": []
              }
            ]
          },
          {
            "name": "budget",
            "status": "incomplete",
            "message": "Full cost accounting",
            "violations": [],
            "incomplete_data": [
              {
                "code": "UNKNOWN_FULL_PRICE",
                "message": "Full price not confirmed: stay",
                "file": null,
                "path": null,
                "object_id": "hel_stay_003",
                "related_ids": []
              },
              {
                "code": "UNKNOWN_FULL_PRICE",
                "message": "Full price not confirmed: e01",
                "file": null,
                "path": null,
                "object_id": "hel_transport_009",
                "related_ids": []
              },
              {
                "code": "UNKNOWN_FULL_PRICE",
                "message": "Full price not confirmed: e05",
                "file": null,
                "path": null,
                "object_id": "hel_place_001",
                "related_ids": []
              },
              {
                "code": "UNKNOWN_FULL_PRICE",
                "message": "Full price not confirmed: e07",
                "file": null,
                "path": null,
                "object_id": "hel_food_002",
                "related_ids": []
              },
              {
                "code": "UNKNOWN_FULL_PRICE",
                "message": "Full price not confirmed: e13",
                "file": null,
                "path": null,
                "object_id": "hel_food_003",
                "related_ids": []
              },
              {
                "code": "UNKNOWN_FULL_PRICE",
                "message": "Full price not confirmed: e15",
                "file": null,
                "path": null,
                "object_id": "hel_place_002",
                "related_ids": []
              },
              {
                "code": "UNKNOWN_FULL_PRICE",
                "message": "Full price not confirmed: e17",
                "file": null,
                "path": null,
                "object_id": "hel_place_007",
                "related_ids": []
              },
              {
                "code": "UNKNOWN_FULL_PRICE",
                "message": "Full price not confirmed: e20",
                "file": null,
                "path": null,
                "object_id": "hel_transport_069",
                "related_ids": []
              }
            ]
          }
        ],
        "violations": [],
        "incomplete_data": [
          {
            "code": "UNKNOWN_AVAILABILITY",
            "message": "Offer availability unknown",
            "file": null,
            "path": null,
            "object_id": "e01",
            "related_ids": []
          },
          {
            "code": "UNKNOWN_AVAILABILITY",
            "message": "Offer availability unknown",
            "file": null,
            "path": null,
            "object_id": "e03",
            "related_ids": []
          },
          {
            "code": "UNKNOWN_AVAILABILITY",
            "message": "Offer availability unknown",
            "file": null,
            "path": null,
            "object_id": "e05",
            "related_ids": []
          },
          {
            "code": "BOOKING_UNCONFIRMED",
            "message": "Reservation requirement unknown",
            "file": null,
            "path": null,
            "object_id": "e07",
            "related_ids": []
          },
          {
            "code": "UNKNOWN_AVAILABILITY",
            "message": "Offer availability unknown",
            "file": null,
            "path": null,
            "object_id": "e09",
            "related_ids": []
          },
          {
            "code": "UNKNOWN_AVAILABILITY",
            "message": "Offer availability unknown",
            "file": null,
            "path": null,
            "object_id": "e11",
            "related_ids": []
          },
          {
            "code": "BOOKING_UNCONFIRMED",
            "message": "Reservation requirement unknown",
            "file": null,
            "path": null,
            "object_id": "e13",
            "related_ids": []
          },
          {
            "code": "UNKNOWN_AVAILABILITY",
            "message": "Offer availability unknown",
            "file": null,
            "path": null,
            "object_id": "e15",
            "related_ids": []
          },
          {
            "code": "UNKNOWN_AVAILABILITY",
            "message": "Offer availability unknown",
            "file": null,
            "path": null,
            "object_id": "e17",
            "related_ids": []
          },
          {
            "code": "UNKNOWN_AVAILABILITY",
            "message": "Offer availability unknown",
            "file": null,
            "path": null,
            "object_id": "e20",
            "related_ids": []
          },
          {
            "code": "MISSING_SOURCE",
            "message": "Missing source URL/check timestamp: hel_transport_009",
            "file": null,
            "path": null,
            "object_id": null,
            "related_ids": []
          },
          {
            "code": "UNSUPPORTED_FACTS",
            "message": "Unconfirmed fields for hel_transport_009: ['availability', 'price', 'timetable']",
            "file": null,
            "path": null,
            "object_id": null,
            "related_ids": []
          },
          {
            "code": "UNSUPPORTED_FACTS",
            "message": "Unconfirmed fields for hel_place_014: ['booking', 'duration', 'opening_hours', 'price']",
            "file": null,
            "path": null,
            "object_id": null,
            "related_ids": []
          },
          {
            "code": "UNSUPPORTED_FACTS",
            "message": "Unconfirmed fields for hel_place_001: ['booking', 'duration', 'opening_hours', 'price']",
            "file": null,
            "path": null,
            "object_id": null,
            "related_ids": []
          },
          {
            "code": "MISSING_SOURCE",
            "message": "Missing source URL/check timestamp: hel_food_002",
            "file": null,
            "path": null,
            "object_id": null,
            "related_ids": []
          },
          {
            "code": "UNSUPPORTED_FACTS",
            "message": "Unconfirmed fields for hel_food_002: ['booking', 'duration', 'opening_hours', 'price']",
            "file": null,
            "path": null,
            "object_id": null,
            "related_ids": []
          },
          {
            "code": "MISSING_SOURCE",
            "message": "Missing source URL/check timestamp: hel_food_003",
            "file": null,
            "path": null,
            "object_id": null,
            "related_ids": []
          },
          {
            "code": "UNSUPPORTED_FACTS",
            "message": "Unconfirmed fields for hel_food_003: ['booking', 'duration', 'opening_hours', 'price']",
            "file": null,
            "path": null,
            "object_id": null,
            "related_ids": []
          },
          {
            "code": "UNSUPPORTED_FACTS",
            "message": "Unconfirmed fields for hel_place_002: ['booking', 'duration', 'opening_hours', 'price']",
            "file": null,
            "path": null,
            "object_id": null,
            "related_ids": []
          },
          {
            "code": "UNSUPPORTED_FACTS",
            "message": "Unconfirmed fields for hel_place_007: ['booking', 'duration', 'opening_hours', 'price']",
            "file": null,
            "path": null,
            "object_id": null,
            "related_ids": []
          },
          {
            "code": "MISSING_SOURCE",
            "message": "Missing source URL/check timestamp: hel_transport_069",
            "file": null,
            "path": null,
            "object_id": null,
            "related_ids": []
          },
          {
            "code": "UNSUPPORTED_FACTS",
            "message": "Unconfirmed fields for hel_transport_069: ['availability', 'price', 'timetable']",
            "file": null,
            "path": null,
            "object_id": null,
            "related_ids": []
          },
          {
            "code": "MISSING_SOURCE",
            "message": "Missing source URL/check timestamp: hel_stay_003",
            "file": null,
            "path": null,
            "object_id": null,
            "related_ids": []
          },
          {
            "code": "UNSUPPORTED_FACTS",
            "message": "Unconfirmed fields for hel_stay_003: ['availability', 'capacity', 'policies', 'price']",
            "file": null,
            "path": null,
            "object_id": null,
            "related_ids": []
          },
          {
            "code": "UNKNOWN_FULL_PRICE",
            "message": "Full price not confirmed: stay",
            "file": null,
            "path": null,
            "object_id": "hel_stay_003",
            "related_ids": []
          },
          {
            "code": "UNKNOWN_FULL_PRICE",
            "message": "Full price not confirmed: e01",
            "file": null,
            "path": null,
            "object_id": "hel_transport_009",
            "related_ids": []
          },
          {
            "code": "UNKNOWN_FULL_PRICE",
            "message": "Full price not confirmed: e05",
            "file": null,
            "path": null,
            "object_id": "hel_place_001",
            "related_ids": []
          },
          {
            "code": "UNKNOWN_FULL_PRICE",
            "message": "Full price not confirmed: e07",
            "file": null,
            "path": null,
            "object_id": "hel_food_002",
            "related_ids": []
          },
          {
            "code": "UNKNOWN_FULL_PRICE",
            "message": "Full price not confirmed: e13",
            "file": null,
            "path": null,
            "object_id": "hel_food_003",
            "related_ids": []
          },
          {
            "code": "UNKNOWN_FULL_PRICE",
            "message": "Full price not confirmed: e15",
            "file": null,
            "path": null,
            "object_id": "hel_place_002",
            "related_ids": []
          },
          {
            "code": "UNKNOWN_FULL_PRICE",
            "message": "Full price not confirmed: e17",
            "file": null,
            "path": null,
            "object_id": "hel_place_007",
            "related_ids": []
          },
          {
            "code": "UNKNOWN_FULL_PRICE",
            "message": "Full price not confirmed: e20",
            "file": null,
            "path": null,
            "object_id": "hel_transport_069",
            "related_ids": []
          }
        ],
        "input_errors": [],
        "not_implemented": [],
        "full_trip_feasibility_evaluated": true,
        "cost": {
          "lines": [
            {
              "label": "stay",
              "reference_id": "hel_stay_003",
              "quantity": 1,
              "unit_minor": 22400,
              "cost_minor": 22400,
              "full_price_confirmed": false,
              "synthetic_assumption": false,
              "condition_price_defined": false
            },
            {
              "label": "e01",
              "reference_id": "hel_transport_009",
              "quantity": 2,
              "unit_minor": 2190,
              "cost_minor": 4380,
              "full_price_confirmed": false,
              "synthetic_assumption": false,
              "condition_price_defined": false
            },
            {
              "label": "e03",
              "reference_id": "hel_place_014",
              "quantity": 2,
              "unit_minor": 0,
              "cost_minor": 0,
              "full_price_confirmed": true,
              "synthetic_assumption": false,
              "condition_price_defined": true
            },
            {
              "label": "e05",
              "reference_id": "hel_place_001",
              "quantity": 2,
              "unit_minor": 2300,
              "cost_minor": 4600,
              "full_price_confirmed": false,
              "synthetic_assumption": false,
              "condition_price_defined": false
            },
            {
              "label": "e07",
              "reference_id": "hel_food_002",
              "quantity": 2,
              "unit_minor": 1890,
              "cost_minor": 3780,
              "full_price_confirmed": false,
              "synthetic_assumption": false,
              "condition_price_defined": false
            },
            {
              "label": "e13",
              "reference_id": "hel_food_003",
              "quantity": 2,
              "unit_minor": 880,
              "cost_minor": 1760,
              "full_price_confirmed": false,
              "synthetic_assumption": false,
              "condition_price_defined": false
            },
            {
              "label": "e15",
              "reference_id": "hel_place_002",
              "quantity": 2,
              "unit_minor": 2300,
              "cost_minor": 4600,
              "full_price_confirmed": false,
              "synthetic_assumption": false,
              "condition_price_defined": false
            },
            {
              "label": "e17",
              "reference_id": "hel_place_007",
              "quantity": 2,
              "unit_minor": 1700,
              "cost_minor": 3400,
              "full_price_confirmed": false,
              "synthetic_assumption": false,
              "condition_price_defined": false
            },
            {
              "label": "e20",
              "reference_id": "hel_transport_069",
              "quantity": 2,
              "unit_minor": 1990,
              "cost_minor": 3980,
              "full_price_confirmed": false,
              "synthetic_assumption": false,
              "condition_price_defined": false
            }
          ],
          "total_minor": null,
          "estimate_minor": 48900,
          "currency": "EUR",
          "city_fares": {
            "status": "ok",
            "currency": "EUR",
            "total_minor": 0,
            "tickets": []
          },
          "violations": [],
          "incomplete_data": [
            {
              "code": "UNKNOWN_FULL_PRICE",
              "message": "Full price not confirmed: stay",
              "file": null,
              "path": null,
              "object_id": "hel_stay_003",
              "related_ids": []
            },
            {
              "code": "UNKNOWN_FULL_PRICE",
              "message": "Full price not confirmed: e01",
              "file": null,
              "path": null,
              "object_id": "hel_transport_009",
              "related_ids": []
            },
            {
              "code": "UNKNOWN_FULL_PRICE",
              "message": "Full price not confirmed: e05",
              "file": null,
              "path": null,
              "object_id": "hel_place_001",
              "related_ids": []
            },
            {
              "code": "UNKNOWN_FULL_PRICE",
              "message": "Full price not confirmed: e07",
              "file": null,
              "path": null,
              "object_id": "hel_food_002",
              "related_ids": []
            },
            {
              "code": "UNKNOWN_FULL_PRICE",
              "message": "Full price not confirmed: e13",
              "file": null,
              "path": null,
              "object_id": "hel_food_003",
              "related_ids": []
            },
            {
              "code": "UNKNOWN_FULL_PRICE",
              "message": "Full price not confirmed: e15",
              "file": null,
              "path": null,
              "object_id": "hel_place_002",
              "related_ids": []
            },
            {
              "code": "UNKNOWN_FULL_PRICE",
              "message": "Full price not confirmed: e17",
              "file": null,
              "path": null,
              "object_id": "hel_place_007",
              "related_ids": []
            },
            {
              "code": "UNKNOWN_FULL_PRICE",
              "message": "Full price not confirmed: e20",
              "file": null,
              "path": null,
              "object_id": "hel_transport_069",
              "related_ids": []
            }
          ]
        }
      }
    }
  ],
  "snapshot_feasibility": {
    "policy": "helsinki_snapshot_v1",
    "passed_count": 1,
    "plans": [
      {
        "policy": "helsinki_snapshot_v1",
        "status": "passed",
        "strict_exit_code": 3,
        "experimental_total_minor": 48900,
        "currency": "EUR",
        "violations": [],
        "blockers": [],
        "assumptions": [
          {
            "rule": "listed_offer_available_in_snapshot",
            "reference_id": "hel_transport_009",
            "strict_issue": {
              "code": "UNKNOWN_AVAILABILITY",
              "message": "Offer availability unknown",
              "file": null,
              "path": null,
              "object_id": "e01",
              "related_ids": []
            }
          },
          {
            "rule": "catalogued_visit_open_during_saved_hours",
            "reference_id": "hel_place_014",
            "strict_issue": {
              "code": "UNKNOWN_AVAILABILITY",
              "message": "Offer availability unknown",
              "file": null,
              "path": null,
              "object_id": "e03",
              "related_ids": []
            }
          },
          {
            "rule": "catalogued_visit_open_during_saved_hours",
            "reference_id": "hel_place_001",
            "strict_issue": {
              "code": "UNKNOWN_AVAILABILITY",
              "message": "Offer availability unknown",
              "file": null,
              "path": null,
              "object_id": "e05",
              "related_ids": []
            }
          },
          {
            "rule": "cafes_modelled_as_walk_in",
            "reference_id": "hel_food_002",
            "strict_issue": {
              "code": "BOOKING_UNCONFIRMED",
              "message": "Reservation requirement unknown",
              "file": null,
              "path": null,
              "object_id": "e07",
              "related_ids": []
            }
          },
          {
            "rule": "listed_offer_available_in_snapshot",
            "reference_id": "hel_stay_003",
            "strict_issue": {
              "code": "UNKNOWN_AVAILABILITY",
              "message": "Offer availability unknown",
              "file": null,
              "path": null,
              "object_id": "e09",
              "related_ids": []
            }
          },
          {
            "rule": "listed_offer_available_in_snapshot",
            "reference_id": "hel_stay_003",
            "strict_issue": {
              "code": "UNKNOWN_AVAILABILITY",
              "message": "Offer availability unknown",
              "file": null,
              "path": null,
              "object_id": "e11",
              "related_ids": []
            }
          },
          {
            "rule": "cafes_modelled_as_walk_in",
            "reference_id": "hel_food_003",
            "strict_issue": {
              "code": "BOOKING_UNCONFIRMED",
              "message": "Reservation requirement unknown",
              "file": null,
              "path": null,
              "object_id": "e13",
              "related_ids": []
            }
          },
          {
            "rule": "catalogued_visit_open_during_saved_hours",
            "reference_id": "hel_place_002",
            "strict_issue": {
              "code": "UNKNOWN_AVAILABILITY",
              "message": "Offer availability unknown",
              "file": null,
              "path": null,
              "object_id": "e15",
              "related_ids": []
            }
          },
          {
            "rule": "catalogued_visit_open_during_saved_hours",
            "reference_id": "hel_place_007",
            "strict_issue": {
              "code": "UNKNOWN_AVAILABILITY",
              "message": "Offer availability unknown",
              "file": null,
              "path": null,
              "object_id": "e17",
              "related_ids": []
            }
          },
          {
            "rule": "listed_offer_available_in_snapshot",
            "reference_id": "hel_transport_069",
            "strict_issue": {
              "code": "UNKNOWN_AVAILABILITY",
              "message": "Offer availability unknown",
              "file": null,
              "path": null,
              "object_id": "e20",
              "related_ids": []
            }
          },
          {
            "rule": "catalog_fields_with_source_url_used_as_frozen_inputs",
            "reference_id": "hel_transport_009",
            "strict_issue": {
              "code": "MISSING_SOURCE",
              "message": "Missing source URL/check timestamp: hel_transport_009",
              "file": null,
              "path": null,
              "object_id": null,
              "related_ids": []
            }
          },
          {
            "rule": "catalog_fields_with_source_url_used_as_frozen_inputs",
            "reference_id": "hel_transport_009",
            "strict_issue": {
              "code": "UNSUPPORTED_FACTS",
              "message": "Unconfirmed fields for hel_transport_009: ['availability', 'price', 'timetable']",
              "file": null,
              "path": null,
              "object_id": null,
              "related_ids": []
            }
          },
          {
            "rule": "catalog_fields_with_source_url_used_as_frozen_inputs",
            "reference_id": "hel_place_014",
            "strict_issue": {
              "code": "UNSUPPORTED_FACTS",
              "message": "Unconfirmed fields for hel_place_014: ['booking', 'duration', 'opening_hours', 'price']",
              "file": null,
              "path": null,
              "object_id": null,
              "related_ids": []
            }
          },
          {
            "rule": "catalog_fields_with_source_url_used_as_frozen_inputs",
            "reference_id": "hel_place_001",
            "strict_issue": {
              "code": "UNSUPPORTED_FACTS",
              "message": "Unconfirmed fields for hel_place_001: ['booking', 'duration', 'opening_hours', 'price']",
              "file": null,
              "path": null,
              "object_id": null,
              "related_ids": []
            }
          },
          {
            "rule": "catalog_fields_with_source_url_used_as_frozen_inputs",
            "reference_id": "hel_food_002",
            "strict_issue": {
              "code": "MISSING_SOURCE",
              "message": "Missing source URL/check timestamp: hel_food_002",
              "file": null,
              "path": null,
              "object_id": null,
              "related_ids": []
            }
          },
          {
            "rule": "catalog_fields_with_source_url_used_as_frozen_inputs",
            "reference_id": "hel_food_002",
            "strict_issue": {
              "code": "UNSUPPORTED_FACTS",
              "message": "Unconfirmed fields for hel_food_002: ['booking', 'duration', 'opening_hours', 'price']",
              "file": null,
              "path": null,
              "object_id": null,
              "related_ids": []
            }
          },
          {
            "rule": "catalog_fields_with_source_url_used_as_frozen_inputs",
            "reference_id": "hel_food_003",
            "strict_issue": {
              "code": "MISSING_SOURCE",
              "message": "Missing source URL/check timestamp: hel_food_003",
              "file": null,
              "path": null,
              "object_id": null,
              "related_ids": []
            }
          },
          {
            "rule": "catalog_fields_with_source_url_used_as_frozen_inputs",
            "reference_id": "hel_food_003",
            "strict_issue": {
              "code": "UNSUPPORTED_FACTS",
              "message": "Unconfirmed fields for hel_food_003: ['booking', 'duration', 'opening_hours', 'price']",
              "file": null,
              "path": null,
              "object_id": null,
              "related_ids": []
            }
          },
          {
            "rule": "catalog_fields_with_source_url_used_as_frozen_inputs",
            "reference_id": "hel_place_002",
            "strict_issue": {
              "code": "UNSUPPORTED_FACTS",
              "message": "Unconfirmed fields for hel_place_002: ['booking', 'duration', 'opening_hours', 'price']",
              "file": null,
              "path": null,
              "object_id": null,
              "related_ids": []
            }
          },
          {
            "rule": "catalog_fields_with_source_url_used_as_frozen_inputs",
            "reference_id": "hel_place_007",
            "strict_issue": {
              "code": "UNSUPPORTED_FACTS",
              "message": "Unconfirmed fields for hel_place_007: ['booking', 'duration', 'opening_hours', 'price']",
              "file": null,
              "path": null,
              "object_id": null,
              "related_ids": []
            }
          },
          {
            "rule": "catalog_fields_with_source_url_used_as_frozen_inputs",
            "reference_id": "hel_transport_069",
            "strict_issue": {
              "code": "MISSING_SOURCE",
              "message": "Missing source URL/check timestamp: hel_transport_069",
              "file": null,
              "path": null,
              "object_id": null,
              "related_ids": []
            }
          },
          {
            "rule": "catalog_fields_with_source_url_used_as_frozen_inputs",
            "reference_id": "hel_transport_069",
            "strict_issue": {
              "code": "UNSUPPORTED_FACTS",
              "message": "Unconfirmed fields for hel_transport_069: ['availability', 'price', 'timetable']",
              "file": null,
              "path": null,
              "object_id": null,
              "related_ids": []
            }
          },
          {
            "rule": "catalog_fields_with_source_url_used_as_frozen_inputs",
            "reference_id": "hel_stay_003",
            "strict_issue": {
              "code": "MISSING_SOURCE",
              "message": "Missing source URL/check timestamp: hel_stay_003",
              "file": null,
              "path": null,
              "object_id": null,
              "related_ids": []
            }
          },
          {
            "rule": "catalog_fields_with_source_url_used_as_frozen_inputs",
            "reference_id": "hel_stay_003",
            "strict_issue": {
              "code": "UNSUPPORTED_FACTS",
              "message": "Unconfirmed fields for hel_stay_003: ['availability', 'capacity', 'policies', 'price']",
              "file": null,
              "path": null,
              "object_id": null,
              "related_ids": []
            }
          },
          {
            "rule": "fixed_snapshot_quote",
            "reference_id": "hel_stay_003",
            "strict_issue": {
              "code": "UNKNOWN_FULL_PRICE",
              "message": "Full price not confirmed: stay",
              "file": null,
              "path": null,
              "object_id": "hel_stay_003",
              "related_ids": []
            }
          },
          {
            "rule": "fixed_snapshot_quote",
            "reference_id": "hel_transport_009",
            "strict_issue": {
              "code": "UNKNOWN_FULL_PRICE",
              "message": "Full price not confirmed: e01",
              "file": null,
              "path": null,
              "object_id": "hel_transport_009",
              "related_ids": []
            }
          },
          {
            "rule": "fixed_snapshot_quote",
            "reference_id": "hel_place_001",
            "strict_issue": {
              "code": "UNKNOWN_FULL_PRICE",
              "message": "Full price not confirmed: e05",
              "file": null,
              "path": null,
              "object_id": "hel_place_001",
              "related_ids": []
            }
          },
          {
            "rule": "food_catalog_estimate",
            "reference_id": "hel_food_002",
            "strict_issue": {
              "code": "UNKNOWN_FULL_PRICE",
              "message": "Full price not confirmed: e07",
              "file": null,
              "path": null,
              "object_id": "hel_food_002",
              "related_ids": []
            }
          },
          {
            "rule": "food_catalog_estimate",
            "reference_id": "hel_food_003",
            "strict_issue": {
              "code": "UNKNOWN_FULL_PRICE",
              "message": "Full price not confirmed: e13",
              "file": null,
              "path": null,
              "object_id": "hel_food_003",
              "related_ids": []
            }
          },
          {
            "rule": "fixed_snapshot_quote",
            "reference_id": "hel_place_002",
            "strict_issue": {
              "code": "UNKNOWN_FULL_PRICE",
              "message": "Full price not confirmed: e15",
              "file": null,
              "path": null,
              "object_id": "hel_place_002",
              "related_ids": []
            }
          },
          {
            "rule": "fixed_snapshot_quote",
            "reference_id": "hel_place_007",
            "strict_issue": {
              "code": "UNKNOWN_FULL_PRICE",
              "message": "Full price not confirmed: e17",
              "file": null,
              "path": null,
              "object_id": "hel_place_007",
              "related_ids": []
            }
          },
          {
            "rule": "fixed_snapshot_quote",
            "reference_id": "hel_transport_069",
            "strict_issue": {
              "code": "UNKNOWN_FULL_PRICE",
              "message": "Full price not confirmed: e20",
              "file": null,
              "path": null,
              "object_id": "hel_transport_069",
              "related_ids": []
            }
          }
        ],
        "input_errors": [],
        "lines": [
          {
            "label": "stay",
            "reference_id": "hel_stay_003",
            "quantity": 1,
            "unit_minor": 22400,
            "cost_minor": 22400,
            "full_price_confirmed": false,
            "synthetic_assumption": false,
            "condition_price_defined": false,
            "snapshot_price_basis": "fixed_snapshot_quote"
          },
          {
            "label": "e01",
            "reference_id": "hel_transport_009",
            "quantity": 2,
            "unit_minor": 2190,
            "cost_minor": 4380,
            "full_price_confirmed": false,
            "synthetic_assumption": false,
            "condition_price_defined": false,
            "snapshot_price_basis": "fixed_snapshot_quote"
          },
          {
            "label": "e03",
            "reference_id": "hel_place_014",
            "quantity": 2,
            "unit_minor": 0,
            "cost_minor": 0,
            "full_price_confirmed": true,
            "synthetic_assumption": false,
            "condition_price_defined": true,
            "snapshot_price_basis": "fixed_snapshot_quote"
          },
          {
            "label": "e05",
            "reference_id": "hel_place_001",
            "quantity": 2,
            "unit_minor": 2300,
            "cost_minor": 4600,
            "full_price_confirmed": false,
            "synthetic_assumption": false,
            "condition_price_defined": false,
            "snapshot_price_basis": "fixed_snapshot_quote"
          },
          {
            "label": "e07",
            "reference_id": "hel_food_002",
            "quantity": 2,
            "unit_minor": 1890,
            "cost_minor": 3780,
            "full_price_confirmed": false,
            "synthetic_assumption": false,
            "condition_price_defined": false,
            "snapshot_price_basis": "estimated_food"
          },
          {
            "label": "e13",
            "reference_id": "hel_food_003",
            "quantity": 2,
            "unit_minor": 880,
            "cost_minor": 1760,
            "full_price_confirmed": false,
            "synthetic_assumption": false,
            "condition_price_defined": false,
            "snapshot_price_basis": "estimated_food"
          },
          {
            "label": "e15",
            "reference_id": "hel_place_002",
            "quantity": 2,
            "unit_minor": 2300,
            "cost_minor": 4600,
            "full_price_confirmed": false,
            "synthetic_assumption": false,
            "condition_price_defined": false,
            "snapshot_price_basis": "fixed_snapshot_quote"
          },
          {
            "label": "e17",
            "reference_id": "hel_place_007",
            "quantity": 2,
            "unit_minor": 1700,
            "cost_minor": 3400,
            "full_price_confirmed": false,
            "synthetic_assumption": false,
            "condition_price_defined": false,
            "snapshot_price_basis": "fixed_snapshot_quote"
          },
          {
            "label": "e20",
            "reference_id": "hel_transport_069",
            "quantity": 2,
            "unit_minor": 1990,
            "cost_minor": 3980,
            "full_price_confirmed": false,
            "synthetic_assumption": false,
            "condition_price_defined": false,
            "snapshot_price_basis": "fixed_snapshot_quote"
          }
        ]
      }
    ]
  }
}
```

</details>
