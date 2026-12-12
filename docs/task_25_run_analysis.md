# TASK_25. Аудит реального пакетного Sequential Fixed Workflow

**Решение.** Версию sequential_pool_v2 можно зафиксировать как работающую сравнительную базу для разработки следующей архитектуры. Она самостоятельно получила два полных snapshot-выполнимых кандидата и один вариант на публичном фронте. Доказательств устойчивого получения 5–10 альтернатив пока нет. Строго подтверждённых программ нет. До сравнительных измерений нужно зафиксировать одинаковые интерфейсы и правила учёта. Изменений реализации в этом аудите нет.

## 1. Источники и проверка

[Полный отчёт TASK_24](task_24_report.md) и [контрольные путешествия](task_24_control_plans.md) уже подготовлены. Здесь исследуются только реальные ответы прогона [helsinki_smoke_01-task24-pool-02](../runs/helsinki-openrouter/helsinki_smoke_01-task24-pool-02/full/). Время событий приводится для Europe/Helsinki, деньги за двоих, даты 19–20 декабря 2026 года. Ссылки seq относятся к events.jsonl. Нумерация планов начинается с нуля.

Проверены complete.json через verify_run и текущий version_hash. В режиме deny_network вызван replay_helsinki_run с configs/helsinki.openrouter-pool-v2.toml и development_profile(). Все поля evaluation.json совпали. Отдельно повторён EvaluatorV2.select на обоих submitted_plans с публичным профилем. Совпали весь selection_v2 и итоговый snapshot_plans. Проверены хеши входов, включая сценарий, профиль и routing_access. В режиме read_only через RouteEvidence.resolve проверены все 29/29 записей routes.sqlite, индекс, происхождение, координаты и идентификаторы. Граф Valhalla 3.9.3, политика cold_per_run. Это проверка сохранённых доказательств, без повторного получения маршрутов или генерации текста.

- code_hash — `829f8fec8d519ddff0b41370d733ac108c106cabb44c38037a0a8b53a898dc90`
- snapshot_hash — `3e258f7ecb064987bb7f20c7ad21b14f2367a41126999517fb5d94b8124bf5f3`
- profile_hash — `45d6d32f4ae60fafdfabc2bd05fb8dc3b6456370560166d0e614eb7e635450a1`
- request_hash — `e1bb2700f9534c64d86e4e22d6f1ed134c61cb1af22e258f93e39d69ee322902`

Фактические ответы всех 11 обращений поступили от OpenAI через OpenRouter, openai/gpt-4.1, temperature 0. Применён helsinki_snapshot_v1. Проверка не расходовала средства. В архиве самого эксперимента 48 176 входных, включая 1 024 кешированных, 6 039 выходных. По ценам профиля (47 152 × 2 + 1 024 × 0,5 + 6 039 × 8) / 10⁶ = 0,143128 USD. Совпадает с суммой 11 provider cost и Runtime. Полное время 47,718 с.

## 2. Трасса 11 обращений

Discovery запрашивает данные. Submission предлагает пакет детей, Repair получает отказы и подаёт новый пакет. Столбцы Scheduler и HTTP включают работу после ответа до следующего запроса. Для HTTP указаны route/status. Время LLM взято из duration.


|№|seq запрос/ответ|Стадия|Фаза|Вход/кеш/выход|USD|с|Scheduler|HTTP|Ответ|
|---|---|---|---|---|---|---|---|---|---|
|1|3/4|transport_search|Discovery|1148/0/94|0.003048|2.061|0|0/0|2 × search_transport|
|2|14/15|transport_search|Discovery|2365/1024/110|0.004074|1.474|0|0/0|2 × search_transport|
|3|28/29|transport|Submission|2956/0/625|0.010912|5.35|6|0/0|A, B, C, D, E, F|
|4|44/45|accommodation_search|Discovery|3921/0/135|0.008922|1.902|0|0/0|2 × search_stays|
|5|57/58|accommodation|Submission|5513/0/555|0.015466|4.194|6|0/0|A1, A2, A3, B1, C1, E1|
|6|73/74|activities_search|Discovery|4328/0/125|0.009656|1.858|0|0/0|3 × search_places|
|7|90/91|activities|Submission|4695/0/1360|0.020270|6.005|7|12/14|A1a, A2a, A3a, B1a, C1a, E1a|
|8|146/147|activities|Repair|6096/0/917|0.019528|4.982|4|0/0|A1b, A2b, A3b, B1b|
|9|158/159|food_search|Discovery|3930/0/77|0.008476|1.128|0|0/0|2 × search_food|
|10|171/172|food|Submission|6324/0/1271|0.022816|8.335|7|10/12|b1, b2, b3, b4, b5, b6|
|11|222/223|food|Repair|6900/0/770|0.019960|5.397|3|7/8|v1.0.food.b7, v1.0.food.b8, v1.0.food.b9, v1.0.food.b10|

Все 11 вызовов инструментов совпали с функциями и аргументами в ответах провайдера. Ошибок формата и отклонённых вызовов нет. Подробные ответы и переданная диагностика находятся в приложении в конце отчёта. Полные исходные запросы сохранены в llm_request.payload по указанным seq.

|seq|Инструмент|Фильтры|offset/limit|Всего|Полученные ID, суффиксы|
|---|---|---|---|---|---|
|7|search_transport|direction=outbound, service_date=2026-12-19|0/3|62|001, 002, 003|
|11|search_transport|direction=return, service_date=2026-12-20|0/3|60|049, 050, 051|
|18|search_transport|direction=outbound, service_date=2026-12-19, departure_time_from=06:00|0/3|55|007, 008, 009|
|22|search_transport|direction=return, service_date=2026-12-20, departure_time_from=15:00|0/3|34|069, 070, 071|
|48|search_stays|city=Helsinki, check_in_date=2026-12-19, check_out_date=2026-12-20, room_capacity_adults=2|0/6|134|001, 002, 003, 004, 005, 006|
|52|search_stays|city=Helsinki, check_in_date=2026-12-19, check_out_date=2026-12-20, room_capacity_adults=2|6/6|134|007, 008, 009, 010, 011, 012|
|77|search_places|city=Helsinki, category=museum; art; painting|0/6|3|001, 005, 020|
|81|search_places|city=Helsinki, category=museum; history|0/6|0|∅|
|85|search_places|city=Helsinki, category=architecture|0/6|0|∅|
|162|search_food|city=Helsinki|0/6|40|001, 002, 003, 004, 005, 006|
|166|search_food|city=Helsinki|6/6|40|007, 008, 009, 010, 011, 012|

## 3. Покрытие транспорта

Видны 6/62 предложений туда и 6/60 обратно. Во втором поисковом ходе сама модель указала отправление с 06:00 туда и с 15:00 обратно. Расширилась временная выборка относительно TASK_23 при том же количестве показанных обратных билетов. Событие seq 26 зафиксировало ранние 06:20, 07:00, 07:10 и дневные 15:00, 15:10, 15:20. Минимумы 30 мин посещения, 30 мин еды и 20 мин буфера дали ориентир 11:35 с учётом открытий. Последнее отправление позже ориентира, размах 540 минут превышает четверть суток. Дополнительных автоматических страниц не было. Это важное отличие от тестового контроля TASK_24. В обоих полных планах использованы 008 и 070.


|ID|Направление|Рейс|Время|EUR/взр.|Выбран в|
|---|---|---|---|---|---|
|001|outbound|Commuter train R → Commuter train T|00:25–03:09|18.30|—|
|002|outbound|Night train 266 → Commuter train T|03:45–06:09|15.90|D|
|003|outbound|Night train 266|03:45–06:27|15.90|—|
|049|return|Pendolino 21|06:20–07:58|34.90|D|
|050|return|InterCity 155|07:00–08:53|16.90|—|
|051|return|Commuter train R|07:10–09:25|18.30|C|
|007|outbound|Night train 274|06:08–09:15|19.00|C|
|008|outbound|Commuter train R|06:35–08:49|18.30|A, E|
|009|outbound|InterCity 164|07:04–08:59|21.90|B, F|
|069|return|InterCity 151|15:00–16:53|19.90|A, F|
|070|return|Commuter train R|15:10–17:25|18.30|B, E|
|071|return|InterCity 47|15:20–16:58|34.90|—|

## 4. Все 32 узла

Для Transport указаны суффиксы билетов, далее предложение проживания, два посещения или два приёма пищи в хронологическом порядке с минутами. Все программы посещений имеют последовательность заселение 10 мин → музей → отдых 360 мин → музей → выселение 10 мин. Все вставки питания сделаны перед соответствующими музеями. Городской режим walk. A1/B1 используют Cozy Room Near Itäkeskus Metro, A2/C1 — Cozy Studio Near The City, A3/E1 — Hotel F6. Музеи 001 Ateneum, 005 Sinebrychoff, 020 Didrichsen. Отображается последний сегмент ID, в ответе №11 модель включила префикс v1.0.food в локальные ID. Полные значения сохранены в приложении.


|№|Родитель → ребёнок|Решение|Исход|Диагностика|Дефицит, мин|
|---|---|---|---|---|---|
|1|root → A|008/069|accepted|—|—|
|2|root → B|009/070|accepted|—|—|
|3|root → C|007/051|accepted|—|—|
|4|root → D|002/049|accepted|—|—|
|5|root → E|008/070|accepted|—|—|
|6|root → F|009/069|accepted|—|—|
|7|A → A1|002 × 1|accepted|—|—|
|8|A → A2|001 × 1|accepted|—|—|
|9|A → A3|003 × 1|accepted|—|—|
|10|B → B1|002 × 1|accepted|—|—|
|11|C → C1|001 × 1|accepted|—|—|
|12|E → E1|003 × 1|accepted|—|—|
|13|A1 → A1a|001  90 → 005  75|conflict|time_lower_bound|100.0|
|14|A2 → A2a|005  75 → 001  90|conflict|time_lower_bound|40.0|
|15|A3 → A3a|001  90 → 020  75|unknown|arrival_window|53.54215|
|16|B1 → B1a|020  75 → 001  90|conflict|time_lower_bound|25.0|
|17|C1 → C1a|001  90 → 005  75|conflict|activity_window_too_short|75|
|18|E1 → E1a|005  75 → 001  90|accepted|—|—|
|19|A1 → A1b|005  75 → 001  90|conflict|time_lower_bound|85.0|
|20|A2 → A2b|001  90 → 020  75|conflict|time_lower_bound|25.0|
|21|A3 → A3b|005  75 → 001  90|accepted|—|—|
|22|B1 → B1b|001  90 → 020  75|conflict|time_lower_bound|100.0|
|23|E1a → b1|004 lunch 45 → 001 snack 30|accepted|—|—|
|24|E1a → b2|002 lunch 45 → 003 snack 45|conflict|time_lower_bound|25.0|
|25|E1a → b3|005 lunch 30 → 004 lunch 45|conflict|time_lower_bound|25.0|
|26|E1a → b4|001 snack 30 → 002 lunch 45|unknown|arrival_window|5.06275|
|27|E1a → b5|003 snack 45 → 005 lunch 30|conflict|time_lower_bound|130.0|
|28|E1a → b6|004 lunch 45 → 004 lunch 45|conflict|time_lower_bound|25.0|
|29|E1a → b7|001 snack 30 → 003 snack 45|conflict|time_lower_bound|25.0|
|30|E1a → b8|002 lunch 45 → 005 lunch 30|conflict|time_lower_bound|130.0|
|31|E1a → b9|004 lunch 45 → 001 snack 30|identical_intent|повтор b1|—|
|32|E1a → b10|005 lunch 30 → 002 lunch 45|accepted|—|—|

### Баланс стадий

|Пакет|Предложено|Новых принято|Конфликт|Не подтверждено|Повтор|Принято на стадии накопительно|
|---|---:|---:|---:|---:|---:|---:|
|Transport|6|6|0|0|0|6|
|Accommodation|6|6|0|0|0|6|
|Activities|6|1|4|1|0|1|
|Activities r1|4|1|3|0|0|2|
|Food|6|1|4|1|0|1|
|Food r2|4|1|2|0|1|2|
|Всего|32|16|13|2|1|—|

Принятие промежуточного состояния означает возможность продолжения. D и F не получили жилья по выбору модели. Из 12 предложений жилья использованы только первые три. В Activities из трёх точных категорий сработала одна, поэтому все показанные места — художественные музеи. Выбор центра и разнообразие ограничены ещё до календарного расчёта. Модель не запросила дополнительные результаты через tag. На Food из 12 предложений использованы пять.

### Причины отказов по местному времени

- A1a, B1a, A1b, B1b. В жильё 002 можно заселиться с 17:00. Даже без дороги конец заселения в 17:10 позже пределов 15:30, 16:45, 15:45 и 15:30 соответственно. Алгоритм распространяет окна назад от следующих событий.
- A2a и A2b. Старт второго музея с 10:00, до обязательного выселения надо закончить к 10:50. В 50 минут не помещаются 90 или 75 минут. C1a ограничен поездом 051 в 07:10 и буфером с 06:50, музей открывается в 10:00.
- A3a. После второго посещения прибытие к выселению в 12:43:32,529 при пределе начала 11:50. Оба прохода Scheduler дали одинаковое опоздание. Статус unknown сохраняет ограниченность конкретного способа размещения событий.
- b2, b3, b6, b7. Второе питание с 10:00 на 45 минут должно закончиться к 10:20, чтобы оставить 90 минут для Ateneum и 10 для выселения к 12:00. b5 и b8 предлагают Oodi с 12:00 на 30 минут. Не хватает соответственно 25 и 130 минут ещё до дороги.
- b4. Прибытие к первому музею в 15:55:03,765, затем в 15:50:03,765 после снятия предпочтительного резерва. Начать надо до 15:45. Вторая оценка оставлена как unknown. b9 воспроизводит уже принятое намерение b1.

## 5. Проверка адаптера

Из raw.choices[0].message.content всех шести подач извлечены 32 исходные ветви. Проверены равенство proposal, принадлежность родителя переданному набору, повторный bind с точной областью версии и исходным родителем, равенство converted и обратная проекция. Совпало 32/32. Повторный apply_choice с фактически показанными карточками воспроизвёл все 31 сохранённое намерение. Для b9 материализация пропущена при семантическом совпадении. У 10 программ посещений и 10 предложений питания все ключи внутри намерения уникальны, return не занят. У двух принятых детей Food payload компилятора равен соответствующему submitted_plans. Дефект шести invalid_stop из TASK_23 в этой трассе устранён. Время, буферы и доказательства маршрутов добавлены программно. Модель определила билеты, тариф, последовательность, длительности, режимы и вставки.

## 6. Восстановление

**Раунд 1, seq 144, запрос 146.** После Activities лишь E1a принят при минимуме 2. Сохранён E1a. В запросе №8 были пять проблемных родителей, их прежние решения, окна и дефициты из таблицы, три доступных музея. Для C1a передано ограничение return_id. Модель оставила C1 в unresolved и сохранила билеты и жильё остальных. A1 поменял 001/005 на 005/001, A2 заменил 005/001 на 001/020, A3 заменил 001/020 на 005/001, B1 заменил 020/001 на 001/020. Принят только A3b. Порог достигнут, возврата к Transport нет. У A3b и E1a совпадают жильё и программа, отправление домой различается на десять минут (069 и 070).

**Раунд 2, seq 220, запрос 222.** В №10 доступны E1a и A3b. Все шесть ответов адресованы E1a. Лишь b1 принят. Для №11 код сузил родителей до имеющих отказы, то есть только E1a. Переданы b2–b6 с дефицитами и ссылкой на сохранённый b1. A3b никогда не получал Food и не был признан невыполнимым. В ответе b7 и b8 изменены первые кафе при повторе проблемных вторых слотов, b9 совпал с b1, b10 поставил Oodi в первый день и Ekberg во второй. b10 прошёл. Механизм сохранил соседей, но не гарантировал продолжения каждой ветви. Нельзя приписывать второй успешный план ремонту Activities.

|Дополнительная работа|Вход/выход|USD|LLM, с|Узлы|Scheduler|Compiler|Проверки|HTTP|
|---|---|---:|---:|---:|---:|---:|---:|---:|
|№8|6096/917|0,019528|4,982|4|4|0|0|0|
|№11|6900/770|0,019960|5,397|4|3|1|1|15|
|Сумма|12996/1687|0,039488|10,379|8|7|1|1|15|

Подсчитана непосредственно наблюдаемая работа этих ответов. Она не включает возможное изменение размера последующих контекстов. Оба ремонта прошли без новых поисковых вызовов и пользовательских вопросов.

## 7. Два полных путешествия

19–20 декабря 2026 года, два взрослых, одна ночь в Hotel F6, Standard Double Room, завтрак включён в тариф. В расписании отдельного события завтрака нет. Время прибытия по каждому маршруту приведено с точностью до миллисекунд. В таблице приведены точная продолжительность ходьбы, метры и физические точки. В последней колонке дан промежуток до начала события от фактического прибытия или окончания предыдущего события. Терминальный буфер вынесен отдельно. Прочерк в цене означает отсутствие отдельного начисления. Все городские участки пешие.


### План 0 · b1, выбран


|ID|Дата|План|Событие или путь|Предложение / путь|EUR|До события, мин|
|---|---|---|---|---|---|---|
|e01|19.12|06:35–08:49|Commuter train R · Tampere → Helsinki|hel_transport_008|36.60|—|
|e02|19.12|08:49–08:59:55.882|Вокзал → F6|898 м, 655.882 с|—|0.00|
|e03|19.12|14:00–14:10|Заселение F6|hel_stay_003|224.00|300.07|
|e04|19.12|14:10–14:15:21.529|F6 → Cafe Engel|430 м, 321.529 с|—|0.00|
|e05|19.12|14:21–15:06|Cafe Engel · lunch|hel_food_004|35.60|5.64|
|e06|19.12|15:06–15:23:01.117|Cafe Engel → Sinebrychoff Art Museum — paid exhibitions|1397 м, 1021.117 с|—|0.00|
|e07|19.12|15:29–16:44|Sinebrychoff Art Museum — paid exhibitions|hel_place_005|42.00|5.98|
|e08|19.12|16:44–16:58:25.529|Sinebrychoff Art Museum — paid exhibitions → F6|1177 м, 865.529 с|—|0.00|
|e09|19.12|23:00–05:00 (+1)|Отдых в F6|hel_stay_003|—|361.57|
|e10|20.12|05:00–05:37:16.823|F6 → Cafe Regatta|3098 м, 2236.823 с|—|0.00|
|e11|20.12|09:00–09:30|Cafe Regatta · snack|hel_food_001|13.30|202.72|
|e12|20.12|09:30–10:00:46.706|Cafe Regatta → Ateneum Art Museum|2551 м, 1846.706 с|—|0.00|
|e13|20.12|10:06–11:36|Ateneum Art Museum|hel_place_001|46.00|5.22|
|e14|20.12|11:36–11:44:52.646|Ateneum Art Museum → F6|739 м, 532.646 с|—|0.00|
|e15|20.12|11:45–11:55|Выселение F6|hel_stay_003|—|0.12|
|e16|20.12|11:55–12:05:55.882|F6 → Вокзал|898 м, 655.882 с|—|0.00|
|e17|20.12|14:50–15:10|Буфер на вокзале|station_helsinki_central|—|164.07|
|e18|20.12|15:10–17:25|Commuter train R · Helsinki → Tampere|hel_transport_070|36.60|0.00|

Итого **434.10 EUR**, остаток 165.90 EUR. Ходьба 135.60 мин.
- 19.12 — 3902 м, 47.73 мин. Самый длинный непрерывный участок 1397 м.
- 20.12 — 7286 м, 87.87 мин. Самый длинный непрерывный участок 3098 м.

<details><summary>Доказательства RouteStore для плана 0</summary>

```json
{
  "e02": "route_0c690c8680ef2f2ff2a8adb3a9abf38e1c31a576349c6816cd7cdec7b1d0a5f8",
  "e04": "route_a4054e5a6cbed8046d30e388f16ab83896c0fda144b6b9eeeacb702a35ea98cc",
  "e06": "route_e99e2823c9a609f0a288368deee3bf1f74b23bffe658baddabdfcef5082b59dc",
  "e08": "route_ae707f51df60bea23f0290ae9848efbd3624303b4a0210b2d2e93de4e3f2403c",
  "e10": "route_77a58890ea881de05764d0d1fb13ee1fab26b896905491642e78472439f2fde0",
  "e12": "route_41e028e581357b89dca62a41aef907e666d6eb51f1db66d9325672d9107423cc",
  "e14": "route_14997500598c393b1ab258f1c1d6e10f48ec767c278fffb4533cdf866bf75c98",
  "e16": "route_9bf87a2d96388be4b250d169ae3836ca5f365e5127425f95a6604ddd9fcd3878"
}
```

</details>


### План 1 · b10, доминируемый


|ID|Дата|План|Событие или путь|Предложение / путь|EUR|До события, мин|
|---|---|---|---|---|---|---|
|e01|19.12|06:35–08:49|Commuter train R · Tampere → Helsinki|hel_transport_008|36.60|—|
|e02|19.12|08:49–08:59:55.882|Вокзал → F6|898 м, 655.882 с|—|0.00|
|e03|19.12|14:00–14:10|Заселение F6|hel_stay_003|224.00|300.07|
|e04|19.12|14:10–14:26:56.529|F6 → Oodi Food & Co — first floor|1399 м, 1016.529 с|—|0.00|
|e05|19.12|14:32–15:02|Oodi Food & Co — first floor · lunch|hel_food_005|26.00|5.06|
|e06|19.12|15:02–15:22:29.706|Oodi Food & Co — first floor → Sinebrychoff Art Museum — paid exhibitions|1701 м, 1229.706 с|—|0.00|
|e07|19.12|15:28–16:43|Sinebrychoff Art Museum — paid exhibitions|hel_place_005|42.00|5.50|
|e08|19.12|16:43–16:57:25.529|Sinebrychoff Art Museum — paid exhibitions → F6|1177 м, 865.529 с|—|0.00|
|e09|19.12|23:00–05:00 (+1)|Отдых в F6|hel_stay_003|—|362.57|
|e10|20.12|05:00–05:10:15.117|F6 → Ekberg Café|836 м, 615.117 с|—|0.00|
|e11|20.12|09:00–09:45|Ekberg Café · lunch|hel_food_002|37.80|229.75|
|e12|20.12|09:45–09:55:08.117|Ekberg Café → Ateneum Art Museum|853 м, 608.117 с|—|0.00|
|e13|20.12|10:01–11:31|Ateneum Art Museum|hel_place_001|46.00|5.86|
|e14|20.12|11:31–11:39:52.646|Ateneum Art Museum → F6|739 м, 532.646 с|—|0.00|
|e15|20.12|11:40–11:50|Выселение F6|hel_stay_003|—|0.12|
|e16|20.12|11:50–12:00:55.882|F6 → Вокзал|898 м, 655.882 с|—|0.00|
|e17|20.12|14:50–15:10|Буфер на вокзале|station_helsinki_central|—|169.07|
|e18|20.12|15:10–17:25|Commuter train R · Helsinki → Tampere|hel_transport_070|36.60|0.00|

Итого **449.00 EUR**, остаток 151.00 EUR. Ходьба 102.99 мин.
- 19.12 — 5175 м, 62.79 мин. Самый длинный непрерывный участок 1701 м.
- 20.12 — 3326 м, 40.20 мин. Самый длинный непрерывный участок 898 м.

<details><summary>Доказательства RouteStore для плана 1</summary>

```json
{
  "e02": "route_0c690c8680ef2f2ff2a8adb3a9abf38e1c31a576349c6816cd7cdec7b1d0a5f8",
  "e04": "route_60d8b696a0116f388039c0264c4e4baa7612e3754d2d30af98a86d8a92b7486b",
  "e06": "route_baab01ba4db3fa83a30e799ef3310a3daa1aa5f8a47a6d7b7713826dac194b37",
  "e08": "route_8325f037a4b5f09cebaa5077588558ca3b37601d08f631a5f793e5811ddd29f5",
  "e10": "route_e2b2f955fcf3b25586e7358ae8971f1875f594aa0d0f4f77f15a16371fa9e9ae",
  "e12": "route_da9e21bf9f7dff4a010f9d2210ee0d85a6782a54c1b1eb25d541a687f1d8652d",
  "e14": "route_345c74f93fc098368cc8384b50b5e7f4255dc58bc281c429b1e2a5af998ab884",
  "e16": "route_30d3d453c62922e28389a5b5099585be9066476b4c5f3b859646afa705263fa4"
}
```

</details>


Оба маршрута имеют по восемь участков, общих точных route_id один, всего 15 разных. На первом утреннем прибытии до заселения около пяти часов без подтверждённого доступа к номеру. Багаж не обязателен, отдельное хранение не запланировано. После первого музея есть около шести часов в уже занятом номере. Отдых 23:00–05:00 покрывает ровно 360 минут. В воскресенье до Regatta остаётся около 203 минут после прибытия, до Ekberg во втором варианте около 230 минут. До буфера на вокзале остаётся ещё 164 или 169 минут. Свободное время не подтверждает возможность ожидать внутри объекта.

По одной остановке питания в день удовлетворяет сценарию. Для туриста кофе и булочка во второй день — скромная программа питания. Цена Engel основана на стоимости финского завтрака, хотя выбран lunch. Цена Regatta оценочная, у Ekberg источник по супу требует перепроверки. Экспериментальная стоимость не подтверждает цену конкретного обеда. Альтернатива b10 сокращает ходьбу на 32,61 минуты при доплате 14,90 EUR. У обеих программ совпадают два художественных музея, нет самостоятельного посещения с тегом архитектуры.


## 8. Почему из двух остался один

В [evaluator_v2.py](../src/evaluator_v2.py) после проверки snapshot обе программы допустимы. В публичном профиле указаны museum и architecture, cafe и pedestrian. Не раскрыты предпочтения проживания, темпа, комфортной цены и продолжительности ходьбы. При публичном ранжировании неактивные оси получают постоянное 0,5. Стоимость в цели задаётся со знаком минус в центах. Для content нормируются веса C, F, H, P, M.

|Индекс|C|F|H|P|M|content|cost|Ранг по 7 осям|
|---|---:|---:|---:|---:|---:|---|---|---:|
|0|0,5|1|0,5|0,5|1|[0,7; 0,7]|[−43410; −43410]|0,642857|
|1|0,5|0,5|0,5|0,5|1|[0,6; 0,6]|[−44900; −44900]|0,571429|

Oodi классифицирован как cafeteria, второе заведение Ekberg как cafe. У плана 0 оба заведения cafe. Минимум плана 0 выше максимума плана 1 по обеим целям. Предпочтительный предел ходьбы не задан публично, поэтому отдельной цели walk нет. Фронт и selected равны [0], причина исключения 1 — dominated, dominator=0. Это утверждение только о двух материализованных программах.

Сигнатуры совпадают по билетам, тарифу и посещениям. Различаются оба приёма пищи и географические концы связанных участков. В группах для вычисления расстояния переходы представлены днём, индексом и режимом. Вклад различий питания равен 0,15, остальные группы дают ноль. Расстояние ровно на пороге near=0,15. Отдельная проверка duplicate дала false. Штатное удаление дублей выполняется после доминирования и до второго плана не дошло. Повтор b9 был снят раньше при проверке намерения.


<details><summary>Обе полные сигнатуры в порядке 0, 1</summary>

```json
[
  [
    [
      [
        "outbound",
        "train",
        "vr",
        "commuter train r",
        "2026-12-19T06:35:00+02:00",
        "2026-12-19T08:49:00+02:00",
        "station_tampere_rail",
        "station_helsinki_central",
        null,
        null,
        null
      ],
      [
        "return",
        "train",
        "vr",
        "commuter train r",
        "2026-12-20T15:10:00+02:00",
        "2026-12-20T17:25:00+02:00",
        "station_helsinki_central",
        "station_tampere_rail",
        null,
        null,
        null
      ]
    ],
    [
      "hel_stay_loc_003",
      "2026-12-19",
      "2026-12-20",
      1,
      "standard double room",
      2,
      true,
      false,
      [
        "24h reception",
        "air conditioning",
        "luggage storage",
        "private bathroom",
        "wifi"
      ],
      "14:00",
      "12:00"
    ],
    [
      [
        1,
        "hel_place_005",
        null
      ],
      [
        2,
        "hel_place_001",
        null
      ]
    ],
    [
      [
        1,
        "lunch",
        "hel_food_004"
      ],
      [
        2,
        "snack",
        "hel_food_001"
      ]
    ],
    [
      [
        1,
        1,
        "pedestrian",
        "station_helsinki_central",
        "hel_stay_loc_003",
        []
      ],
      [
        1,
        2,
        "pedestrian",
        "hel_stay_loc_003",
        "hel_food_004",
        []
      ],
      [
        1,
        3,
        "pedestrian",
        "hel_food_004",
        "hel_place_005",
        []
      ],
      [
        1,
        4,
        "pedestrian",
        "hel_place_005",
        "hel_stay_loc_003",
        []
      ],
      [
        2,
        1,
        "pedestrian",
        "hel_stay_loc_003",
        "hel_food_001",
        []
      ],
      [
        2,
        2,
        "pedestrian",
        "hel_food_001",
        "hel_place_001",
        []
      ],
      [
        2,
        3,
        "pedestrian",
        "hel_place_001",
        "hel_stay_loc_003",
        []
      ],
      [
        2,
        4,
        "pedestrian",
        "hel_stay_loc_003",
        "station_helsinki_central",
        []
      ]
    ]
  ],
  [
    [
      [
        "outbound",
        "train",
        "vr",
        "commuter train r",
        "2026-12-19T06:35:00+02:00",
        "2026-12-19T08:49:00+02:00",
        "station_tampere_rail",
        "station_helsinki_central",
        null,
        null,
        null
      ],
      [
        "return",
        "train",
        "vr",
        "commuter train r",
        "2026-12-20T15:10:00+02:00",
        "2026-12-20T17:25:00+02:00",
        "station_helsinki_central",
        "station_tampere_rail",
        null,
        null,
        null
      ]
    ],
    [
      "hel_stay_loc_003",
      "2026-12-19",
      "2026-12-20",
      1,
      "standard double room",
      2,
      true,
      false,
      [
        "24h reception",
        "air conditioning",
        "luggage storage",
        "private bathroom",
        "wifi"
      ],
      "14:00",
      "12:00"
    ],
    [
      [
        1,
        "hel_place_005",
        null
      ],
      [
        2,
        "hel_place_001",
        null
      ]
    ],
    [
      [
        1,
        "lunch",
        "hel_food_005"
      ],
      [
        2,
        "lunch",
        "hel_food_002"
      ]
    ],
    [
      [
        1,
        1,
        "pedestrian",
        "station_helsinki_central",
        "hel_stay_loc_003",
        []
      ],
      [
        1,
        2,
        "pedestrian",
        "hel_stay_loc_003",
        "hel_food_005",
        []
      ],
      [
        1,
        3,
        "pedestrian",
        "hel_food_005",
        "hel_place_005",
        []
      ],
      [
        1,
        4,
        "pedestrian",
        "hel_place_005",
        "hel_stay_loc_003",
        []
      ],
      [
        2,
        1,
        "pedestrian",
        "hel_stay_loc_003",
        "hel_food_002",
        []
      ],
      [
        2,
        2,
        "pedestrian",
        "hel_food_002",
        "hel_place_001",
        []
      ],
      [
        2,
        3,
        "pedestrian",
        "hel_place_001",
        "hel_stay_loc_003",
        []
      ],
      [
        2,
        4,
        "pedestrian",
        "hel_stay_loc_003",
        "station_helsinki_central",
        []
      ]
    ]
  ]
]
```

</details>

## 9. Уточнения

contrast взял все snapshot-пригодные различные сигнатуры до ограничения итоговым фронтом, pool=[0,1]. Для возможных ответов оценивался публичный ранг на неизменном пуле. discrimination измеряет изменение распределения лидерства с разделением веса при ничьей. Для вопроса нужен результат строго больше нуля. В таблице приведён наименьший перевес плана 0 среди ответов по теме.


|Тема|Число ответов|Мин. перевес|discrimination|
|---|---|---|---|
|breakfast|2|0.071429|0.0|
|cancellation|2|0.071429|0.0|
|cuisine|3|0.035714|0.0|
|intercity|2|0.071429|0.0|
|pace|2|0.071429|0.0|
|walking|3|0.030929|0.0|
|comfortable_minor|2|0.071429|0.0|

При любом проверенном ответе выигрывает 0. Поэтому chosen=null, ask_user не вызывался при лимите 3. Сетка включает даже intercity, которого нет среди разрешённых тем development_profile. В этом запуске обращения к симулятору не было. Выбор вопросов оценивает смену лидера по рангу и не моделирует появление новой цели walk на фронте или новые комбинации после ответа. Ноль вопросов не означает полного знания предпочтений.


<details><summary>Фактические гипотетические ответы и оценки</summary>

```json
{
  "breakfast": {
    "answers": [
      false,
      true
    ],
    "scores": [
      [
        0.6428571428571428,
        0.5714285714285714
      ],
      [
        0.7142857142857142,
        0.6428571428571428
      ]
    ],
    "discrimination": 0.0
  },
  "cancellation": {
    "answers": [
      false,
      true
    ],
    "scores": [
      [
        0.6428571428571428,
        0.5714285714285714
      ],
      [
        0.5714285714285714,
        0.5
      ]
    ],
    "discrimination": 0.0
  },
  "cuisine": {
    "answers": [
      "finnish",
      "italian",
      "international"
    ],
    "scores": [
      [
        0.6428571428571428,
        0.6071428571428571
      ],
      [
        0.5714285714285714,
        0.5357142857142857
      ],
      [
        0.5714285714285714,
        0.5357142857142857
      ]
    ],
    "discrimination": 0.0
  },
  "intercity": {
    "answers": [
      "train",
      "bus"
    ],
    "scores": [
      [
        0.6428571428571428,
        0.5714285714285714
      ],
      [
        0.5714285714285714,
        0.5
      ]
    ],
    "discrimination": 0.0
  },
  "pace": {
    "answers": [
      [
        [
          0,
          90
        ],
        [
          0,
          90
        ]
      ],
      [
        [
          120,
          180
        ],
        [
          120,
          180
        ]
      ]
    ],
    "scores": [
      [
        0.7142857142857142,
        0.6428571428571428
      ],
      [
        0.6696428571428571,
        0.5982142857142857
      ]
    ],
    "discrimination": 0.0
  },
  "walking": {
    "answers": [
      [
        30,
        60
      ],
      [
        45,
        90
      ],
      [
        60,
        120
      ]
    ],
    "scores": [
      [
        0.5714285714285714,
        0.5
      ],
      [
        0.5714285714285714,
        0.5
      ],
      [
        0.5714285714285714,
        0.5404996825396825
      ]
    ],
    "discrimination": 0.0
  },
  "comfortable_minor": {
    "answers": [
      30000,
      45000
    ],
    "scores": [
      [
        0.6504285714285714,
        0.5719047619047619
      ],
      [
        0.7142857142857142,
        0.6428571428571428
      ]
    ],
    "discrimination": 0.0
  }
}
```

</details>

## 10. Независимый Evaluator v2

Оценивается один оставшийся план. Значения при k=5 и 10 используют фактическую доступную длину. Success требует нижней оценки не меньше 0,70. Символ ∅ означает JSON null, отсутствие определённой величины.


|Метрика|@1|@5|@10|
|---|---|---|---|
|StrictFeasible|false|false|false|
|StrictSuccess|false|false|false|
|StrictUtility|0.0|0.0|0.0|
|StrictUtilityUpper|0.0|0.0|0.0|
|StrictDistinct|0|0|0|
|StrictUncertain|false|false|false|
|StrictUnknownMass|∅|∅|∅|
|StrictValidFraction|0.0|0.0|0.0|
|StrictDuplicateFraction|∅|∅|∅|
|StrictNearPairFraction|∅|∅|∅|
|StrictQuality|∅|∅|∅|
|StrictDiversity|∅|∅|∅|
|StrictSetDiversity|∅|0.0|0.0|
|SnapshotFeasible|true|true|true|
|SnapshotSuccess|true|true|true|
|SnapshotUtility|0.7857142857142857|0.7857142857142857|0.7857142857142857|
|SnapshotUtilityUpper|0.7857142857142857|0.7857142857142857|0.7857142857142857|
|SnapshotDistinct|1|1|1|
|SnapshotUncertain|false|false|false|
|SnapshotUnknownMass|0.0|0.0|0.0|
|SnapshotValidFraction|1.0|1.0|1.0|
|SnapshotDuplicateFraction|0.0|0.0|0.0|
|SnapshotNearPairFraction|∅|∅|∅|
|SnapshotQuality|0.6666666666666666|0.6666666666666666|0.6666666666666666|
|SnapshotDiversity|∅|∅|∅|
|SnapshotSetDiversity|∅|0.0|0.0|

Snapshot utility [0,7857142857; 0,7857142857], ширина 0, unknown_mass=0. Каждый вес равен 1/7. Скрытый development-профиль применяется в независимой оценке. Его значения не подмешивались в публичное сравнение.

|Ось|Низ и верх|Причина|
|---|---:|---|
|C|0,5|Покрыта museum, отсутствует architecture|
|F|1|Оба первых приёма соответствуют cafe и Finnish|
|H|1|В выбранном тарифе включён завтрак|
|P|1|75 и 90 минут уникальных посещений в интервалах 0–90|
|E|1|434,10 EUR в пределах комфортных 450 EUR при бюджете 600|
|G|0|135,6019 мин суммарно выше верхней точки 90 при интервале 45–90|
|M|1|Все фактические городские режимы pedestrian|

У обоих планов R=1 по пятиминутным запасам перед посещениями и едой, N=1 по размещению отдыха внутри 23:00–07:00. Максимальное ожидание с неподтверждённым доступом L=300,068633 мин до заселения. Вклад ожидания после отсечения при масштабе 60 минут равен нулю. Q=(1+1+0)/3=0,666667. Проверка N допускает выход в 05:00. При одном уникальном результате среднее парное разнообразие не определено. SetDiversity при k>1 равно нулю из-за пустой суммы пар. Отсутствие неизвестной массы в семи компонентах не подтверждает наличие билетов или номера.

## 11. Строгий результат и счётчик conditional

Оба strict_check имеют overall_status=incomplete, без формальных violations. Для каждого сохранено 27 записей условий. Шесть UNKNOWN_AVAILABILITY относятся к транспортным событиям, операциям с номером и музеям. Два BOOKING_UNCONFIRMED относятся к питанию. Пять MISSING_SOURCE означают нехватку URL или отметок проверки, семь UNSUPPORTED_FACTS — неполное подтверждение полей источниками, семь UNKNOWN_FULL_PRICE — неопределённую полную цену. Это повторяющиеся на уровне событий записи, не 27 независимых нарушений. Обе snapshot-проверки проходят с фиксированными предложениями, допущениями доступности и оценками питания.


<details><summary>Условия и допущения обоих кандидатов</summary>

```json
[
  {
    "status": "incomplete",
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
        "code": "BOOKING_UNCONFIRMED",
        "message": "Reservation requirement unknown",
        "file": null,
        "path": null,
        "object_id": "e05",
        "related_ids": []
      },
      {
        "code": "UNKNOWN_AVAILABILITY",
        "message": "Offer availability unknown",
        "file": null,
        "path": null,
        "object_id": "e07",
        "related_ids": []
      },
      {
        "code": "BOOKING_UNCONFIRMED",
        "message": "Reservation requirement unknown",
        "file": null,
        "path": null,
        "object_id": "e11",
        "related_ids": []
      },
      {
        "code": "UNKNOWN_AVAILABILITY",
        "message": "Offer availability unknown",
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
        "object_id": "e18",
        "related_ids": []
      },
      {
        "code": "MISSING_SOURCE",
        "message": "Missing source URL/check timestamp: hel_transport_008",
        "file": null,
        "path": null,
        "object_id": null,
        "related_ids": []
      },
      {
        "code": "UNSUPPORTED_FACTS",
        "message": "Unconfirmed fields for hel_transport_008: ['availability', 'price', 'timetable']",
        "file": null,
        "path": null,
        "object_id": null,
        "related_ids": []
      },
      {
        "code": "MISSING_SOURCE",
        "message": "Missing source URL/check timestamp: hel_food_004",
        "file": null,
        "path": null,
        "object_id": null,
        "related_ids": []
      },
      {
        "code": "UNSUPPORTED_FACTS",
        "message": "Unconfirmed fields for hel_food_004: ['booking', 'duration', 'opening_hours', 'price']",
        "file": null,
        "path": null,
        "object_id": null,
        "related_ids": []
      },
      {
        "code": "UNSUPPORTED_FACTS",
        "message": "Unconfirmed fields for hel_place_005: ['booking', 'duration', 'opening_hours', 'price']",
        "file": null,
        "path": null,
        "object_id": null,
        "related_ids": []
      },
      {
        "code": "MISSING_SOURCE",
        "message": "Missing source URL/check timestamp: hel_food_001",
        "file": null,
        "path": null,
        "object_id": null,
        "related_ids": []
      },
      {
        "code": "UNSUPPORTED_FACTS",
        "message": "Unconfirmed fields for hel_food_001: ['booking', 'duration', 'opening_hours', 'price']",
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
        "message": "Missing source URL/check timestamp: hel_transport_070",
        "file": null,
        "path": null,
        "object_id": null,
        "related_ids": []
      },
      {
        "code": "UNSUPPORTED_FACTS",
        "message": "Unconfirmed fields for hel_transport_070: ['availability', 'price', 'timetable']",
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
        "object_id": "hel_transport_008",
        "related_ids": []
      },
      {
        "code": "UNKNOWN_FULL_PRICE",
        "message": "Full price not confirmed: e05",
        "file": null,
        "path": null,
        "object_id": "hel_food_004",
        "related_ids": []
      },
      {
        "code": "UNKNOWN_FULL_PRICE",
        "message": "Full price not confirmed: e07",
        "file": null,
        "path": null,
        "object_id": "hel_place_005",
        "related_ids": []
      },
      {
        "code": "UNKNOWN_FULL_PRICE",
        "message": "Full price not confirmed: e11",
        "file": null,
        "path": null,
        "object_id": "hel_food_001",
        "related_ids": []
      },
      {
        "code": "UNKNOWN_FULL_PRICE",
        "message": "Full price not confirmed: e13",
        "file": null,
        "path": null,
        "object_id": "hel_place_001",
        "related_ids": []
      },
      {
        "code": "UNKNOWN_FULL_PRICE",
        "message": "Full price not confirmed: e18",
        "file": null,
        "path": null,
        "object_id": "hel_transport_070",
        "related_ids": []
      }
    ],
    "snapshot": "passed",
    "assumptions": [
      {
        "rule": "listed_offer_available_in_snapshot",
        "reference_id": "hel_transport_008",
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
        "rule": "listed_offer_available_in_snapshot",
        "reference_id": "hel_stay_003",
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
        "rule": "cafes_modelled_as_walk_in",
        "reference_id": "hel_food_004",
        "strict_issue": {
          "code": "BOOKING_UNCONFIRMED",
          "message": "Reservation requirement unknown",
          "file": null,
          "path": null,
          "object_id": "e05",
          "related_ids": []
        }
      },
      {
        "rule": "catalogued_visit_open_during_saved_hours",
        "reference_id": "hel_place_005",
        "strict_issue": {
          "code": "UNKNOWN_AVAILABILITY",
          "message": "Offer availability unknown",
          "file": null,
          "path": null,
          "object_id": "e07",
          "related_ids": []
        }
      },
      {
        "rule": "cafes_modelled_as_walk_in",
        "reference_id": "hel_food_001",
        "strict_issue": {
          "code": "BOOKING_UNCONFIRMED",
          "message": "Reservation requirement unknown",
          "file": null,
          "path": null,
          "object_id": "e11",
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
          "object_id": "e13",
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
          "object_id": "e15",
          "related_ids": []
        }
      },
      {
        "rule": "listed_offer_available_in_snapshot",
        "reference_id": "hel_transport_070",
        "strict_issue": {
          "code": "UNKNOWN_AVAILABILITY",
          "message": "Offer availability unknown",
          "file": null,
          "path": null,
          "object_id": "e18",
          "related_ids": []
        }
      },
      {
        "rule": "catalog_fields_with_source_url_used_as_frozen_inputs",
        "reference_id": "hel_transport_008",
        "strict_issue": {
          "code": "MISSING_SOURCE",
          "message": "Missing source URL/check timestamp: hel_transport_008",
          "file": null,
          "path": null,
          "object_id": null,
          "related_ids": []
        }
      },
      {
        "rule": "catalog_fields_with_source_url_used_as_frozen_inputs",
        "reference_id": "hel_transport_008",
        "strict_issue": {
          "code": "UNSUPPORTED_FACTS",
          "message": "Unconfirmed fields for hel_transport_008: ['availability', 'price', 'timetable']",
          "file": null,
          "path": null,
          "object_id": null,
          "related_ids": []
        }
      },
      {
        "rule": "catalog_fields_with_source_url_used_as_frozen_inputs",
        "reference_id": "hel_food_004",
        "strict_issue": {
          "code": "MISSING_SOURCE",
          "message": "Missing source URL/check timestamp: hel_food_004",
          "file": null,
          "path": null,
          "object_id": null,
          "related_ids": []
        }
      },
      {
        "rule": "catalog_fields_with_source_url_used_as_frozen_inputs",
        "reference_id": "hel_food_004",
        "strict_issue": {
          "code": "UNSUPPORTED_FACTS",
          "message": "Unconfirmed fields for hel_food_004: ['booking', 'duration', 'opening_hours', 'price']",
          "file": null,
          "path": null,
          "object_id": null,
          "related_ids": []
        }
      },
      {
        "rule": "catalog_fields_with_source_url_used_as_frozen_inputs",
        "reference_id": "hel_place_005",
        "strict_issue": {
          "code": "UNSUPPORTED_FACTS",
          "message": "Unconfirmed fields for hel_place_005: ['booking', 'duration', 'opening_hours', 'price']",
          "file": null,
          "path": null,
          "object_id": null,
          "related_ids": []
        }
      },
      {
        "rule": "catalog_fields_with_source_url_used_as_frozen_inputs",
        "reference_id": "hel_food_001",
        "strict_issue": {
          "code": "MISSING_SOURCE",
          "message": "Missing source URL/check timestamp: hel_food_001",
          "file": null,
          "path": null,
          "object_id": null,
          "related_ids": []
        }
      },
      {
        "rule": "catalog_fields_with_source_url_used_as_frozen_inputs",
        "reference_id": "hel_food_001",
        "strict_issue": {
          "code": "UNSUPPORTED_FACTS",
          "message": "Unconfirmed fields for hel_food_001: ['booking', 'duration', 'opening_hours', 'price']",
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
        "reference_id": "hel_transport_070",
        "strict_issue": {
          "code": "MISSING_SOURCE",
          "message": "Missing source URL/check timestamp: hel_transport_070",
          "file": null,
          "path": null,
          "object_id": null,
          "related_ids": []
        }
      },
      {
        "rule": "catalog_fields_with_source_url_used_as_frozen_inputs",
        "reference_id": "hel_transport_070",
        "strict_issue": {
          "code": "UNSUPPORTED_FACTS",
          "message": "Unconfirmed fields for hel_transport_070: ['availability', 'price', 'timetable']",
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
        "reference_id": "hel_transport_008",
        "strict_issue": {
          "code": "UNKNOWN_FULL_PRICE",
          "message": "Full price not confirmed: e01",
          "file": null,
          "path": null,
          "object_id": "hel_transport_008",
          "related_ids": []
        }
      },
      {
        "rule": "food_catalog_estimate",
        "reference_id": "hel_food_004",
        "strict_issue": {
          "code": "UNKNOWN_FULL_PRICE",
          "message": "Full price not confirmed: e05",
          "file": null,
          "path": null,
          "object_id": "hel_food_004",
          "related_ids": []
        }
      },
      {
        "rule": "fixed_snapshot_quote",
        "reference_id": "hel_place_005",
        "strict_issue": {
          "code": "UNKNOWN_FULL_PRICE",
          "message": "Full price not confirmed: e07",
          "file": null,
          "path": null,
          "object_id": "hel_place_005",
          "related_ids": []
        }
      },
      {
        "rule": "food_catalog_estimate",
        "reference_id": "hel_food_001",
        "strict_issue": {
          "code": "UNKNOWN_FULL_PRICE",
          "message": "Full price not confirmed: e11",
          "file": null,
          "path": null,
          "object_id": "hel_food_001",
          "related_ids": []
        }
      },
      {
        "rule": "fixed_snapshot_quote",
        "reference_id": "hel_place_001",
        "strict_issue": {
          "code": "UNKNOWN_FULL_PRICE",
          "message": "Full price not confirmed: e13",
          "file": null,
          "path": null,
          "object_id": "hel_place_001",
          "related_ids": []
        }
      },
      {
        "rule": "fixed_snapshot_quote",
        "reference_id": "hel_transport_070",
        "strict_issue": {
          "code": "UNKNOWN_FULL_PRICE",
          "message": "Full price not confirmed: e18",
          "file": null,
          "path": null,
          "object_id": "hel_transport_070",
          "related_ids": []
        }
      }
    ]
  },
  {
    "status": "incomplete",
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
        "code": "BOOKING_UNCONFIRMED",
        "message": "Reservation requirement unknown",
        "file": null,
        "path": null,
        "object_id": "e05",
        "related_ids": []
      },
      {
        "code": "UNKNOWN_AVAILABILITY",
        "message": "Offer availability unknown",
        "file": null,
        "path": null,
        "object_id": "e07",
        "related_ids": []
      },
      {
        "code": "BOOKING_UNCONFIRMED",
        "message": "Reservation requirement unknown",
        "file": null,
        "path": null,
        "object_id": "e11",
        "related_ids": []
      },
      {
        "code": "UNKNOWN_AVAILABILITY",
        "message": "Offer availability unknown",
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
        "object_id": "e18",
        "related_ids": []
      },
      {
        "code": "MISSING_SOURCE",
        "message": "Missing source URL/check timestamp: hel_transport_008",
        "file": null,
        "path": null,
        "object_id": null,
        "related_ids": []
      },
      {
        "code": "UNSUPPORTED_FACTS",
        "message": "Unconfirmed fields for hel_transport_008: ['availability', 'price', 'timetable']",
        "file": null,
        "path": null,
        "object_id": null,
        "related_ids": []
      },
      {
        "code": "MISSING_SOURCE",
        "message": "Missing source URL/check timestamp: hel_food_005",
        "file": null,
        "path": null,
        "object_id": null,
        "related_ids": []
      },
      {
        "code": "UNSUPPORTED_FACTS",
        "message": "Unconfirmed fields for hel_food_005: ['booking', 'duration', 'opening_hours', 'price']",
        "file": null,
        "path": null,
        "object_id": null,
        "related_ids": []
      },
      {
        "code": "UNSUPPORTED_FACTS",
        "message": "Unconfirmed fields for hel_place_005: ['booking', 'duration', 'opening_hours', 'price']",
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
        "code": "UNSUPPORTED_FACTS",
        "message": "Unconfirmed fields for hel_place_001: ['booking', 'duration', 'opening_hours', 'price']",
        "file": null,
        "path": null,
        "object_id": null,
        "related_ids": []
      },
      {
        "code": "MISSING_SOURCE",
        "message": "Missing source URL/check timestamp: hel_transport_070",
        "file": null,
        "path": null,
        "object_id": null,
        "related_ids": []
      },
      {
        "code": "UNSUPPORTED_FACTS",
        "message": "Unconfirmed fields for hel_transport_070: ['availability', 'price', 'timetable']",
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
        "object_id": "hel_transport_008",
        "related_ids": []
      },
      {
        "code": "UNKNOWN_FULL_PRICE",
        "message": "Full price not confirmed: e05",
        "file": null,
        "path": null,
        "object_id": "hel_food_005",
        "related_ids": []
      },
      {
        "code": "UNKNOWN_FULL_PRICE",
        "message": "Full price not confirmed: e07",
        "file": null,
        "path": null,
        "object_id": "hel_place_005",
        "related_ids": []
      },
      {
        "code": "UNKNOWN_FULL_PRICE",
        "message": "Full price not confirmed: e11",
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
        "object_id": "hel_place_001",
        "related_ids": []
      },
      {
        "code": "UNKNOWN_FULL_PRICE",
        "message": "Full price not confirmed: e18",
        "file": null,
        "path": null,
        "object_id": "hel_transport_070",
        "related_ids": []
      }
    ],
    "snapshot": "passed",
    "assumptions": [
      {
        "rule": "listed_offer_available_in_snapshot",
        "reference_id": "hel_transport_008",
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
        "rule": "listed_offer_available_in_snapshot",
        "reference_id": "hel_stay_003",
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
        "rule": "cafes_modelled_as_walk_in",
        "reference_id": "hel_food_005",
        "strict_issue": {
          "code": "BOOKING_UNCONFIRMED",
          "message": "Reservation requirement unknown",
          "file": null,
          "path": null,
          "object_id": "e05",
          "related_ids": []
        }
      },
      {
        "rule": "catalogued_visit_open_during_saved_hours",
        "reference_id": "hel_place_005",
        "strict_issue": {
          "code": "UNKNOWN_AVAILABILITY",
          "message": "Offer availability unknown",
          "file": null,
          "path": null,
          "object_id": "e07",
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
          "object_id": "e11",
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
          "object_id": "e13",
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
          "object_id": "e15",
          "related_ids": []
        }
      },
      {
        "rule": "listed_offer_available_in_snapshot",
        "reference_id": "hel_transport_070",
        "strict_issue": {
          "code": "UNKNOWN_AVAILABILITY",
          "message": "Offer availability unknown",
          "file": null,
          "path": null,
          "object_id": "e18",
          "related_ids": []
        }
      },
      {
        "rule": "catalog_fields_with_source_url_used_as_frozen_inputs",
        "reference_id": "hel_transport_008",
        "strict_issue": {
          "code": "MISSING_SOURCE",
          "message": "Missing source URL/check timestamp: hel_transport_008",
          "file": null,
          "path": null,
          "object_id": null,
          "related_ids": []
        }
      },
      {
        "rule": "catalog_fields_with_source_url_used_as_frozen_inputs",
        "reference_id": "hel_transport_008",
        "strict_issue": {
          "code": "UNSUPPORTED_FACTS",
          "message": "Unconfirmed fields for hel_transport_008: ['availability', 'price', 'timetable']",
          "file": null,
          "path": null,
          "object_id": null,
          "related_ids": []
        }
      },
      {
        "rule": "catalog_fields_with_source_url_used_as_frozen_inputs",
        "reference_id": "hel_food_005",
        "strict_issue": {
          "code": "MISSING_SOURCE",
          "message": "Missing source URL/check timestamp: hel_food_005",
          "file": null,
          "path": null,
          "object_id": null,
          "related_ids": []
        }
      },
      {
        "rule": "catalog_fields_with_source_url_used_as_frozen_inputs",
        "reference_id": "hel_food_005",
        "strict_issue": {
          "code": "UNSUPPORTED_FACTS",
          "message": "Unconfirmed fields for hel_food_005: ['booking', 'duration', 'opening_hours', 'price']",
          "file": null,
          "path": null,
          "object_id": null,
          "related_ids": []
        }
      },
      {
        "rule": "catalog_fields_with_source_url_used_as_frozen_inputs",
        "reference_id": "hel_place_005",
        "strict_issue": {
          "code": "UNSUPPORTED_FACTS",
          "message": "Unconfirmed fields for hel_place_005: ['booking', 'duration', 'opening_hours', 'price']",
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
        "reference_id": "hel_transport_070",
        "strict_issue": {
          "code": "MISSING_SOURCE",
          "message": "Missing source URL/check timestamp: hel_transport_070",
          "file": null,
          "path": null,
          "object_id": null,
          "related_ids": []
        }
      },
      {
        "rule": "catalog_fields_with_source_url_used_as_frozen_inputs",
        "reference_id": "hel_transport_070",
        "strict_issue": {
          "code": "UNSUPPORTED_FACTS",
          "message": "Unconfirmed fields for hel_transport_070: ['availability', 'price', 'timetable']",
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
        "reference_id": "hel_transport_008",
        "strict_issue": {
          "code": "UNKNOWN_FULL_PRICE",
          "message": "Full price not confirmed: e01",
          "file": null,
          "path": null,
          "object_id": "hel_transport_008",
          "related_ids": []
        }
      },
      {
        "rule": "food_catalog_estimate",
        "reference_id": "hel_food_005",
        "strict_issue": {
          "code": "UNKNOWN_FULL_PRICE",
          "message": "Full price not confirmed: e05",
          "file": null,
          "path": null,
          "object_id": "hel_food_005",
          "related_ids": []
        }
      },
      {
        "rule": "fixed_snapshot_quote",
        "reference_id": "hel_place_005",
        "strict_issue": {
          "code": "UNKNOWN_FULL_PRICE",
          "message": "Full price not confirmed: e07",
          "file": null,
          "path": null,
          "object_id": "hel_place_005",
          "related_ids": []
        }
      },
      {
        "rule": "food_catalog_estimate",
        "reference_id": "hel_food_002",
        "strict_issue": {
          "code": "UNKNOWN_FULL_PRICE",
          "message": "Full price not confirmed: e11",
          "file": null,
          "path": null,
          "object_id": "hel_food_002",
          "related_ids": []
        }
      },
      {
        "rule": "fixed_snapshot_quote",
        "reference_id": "hel_place_001",
        "strict_issue": {
          "code": "UNKNOWN_FULL_PRICE",
          "message": "Full price not confirmed: e13",
          "file": null,
          "path": null,
          "object_id": "hel_place_001",
          "related_ids": []
        }
      },
      {
        "rule": "fixed_snapshot_quote",
        "reference_id": "hel_transport_070",
        "strict_issue": {
          "code": "UNKNOWN_FULL_PRICE",
          "message": "Full price not confirmed: e18",
          "file": null,
          "path": null,
          "object_id": "hel_transport_070",
          "related_ids": []
        }
      }
    ]
  }
]
```

</details>

В [experiments.py](../src/experiments.py#L134) ветвь v2 заполняет snapshot_plans и строгие plans, после чего выполняет continue до legacy-вызова conditional_candidates. Ниже conditional_plan_count получает длину оставшегося пустым списка. Доли вычислены независимо по двум проверкам до отбора, то есть 0/2 и 2/2. Ноль ожидаем по реализации прежнего поля. Использование его как числа условно выполнимых программ v2 было бы дефектом отчётности. Для сопоставления версий считать отдельно snapshot и не strict среди поданных (2) и выданных (1). Нельзя суммировать эти два среза.

## 12. Лимиты и завершение

|Ресурс|Факт|Предел manifest|
|---|---:|---:|
|LLM|11|30|
|Вход|48176|110000|
|Выход|6039|20000, до 9000 за ответ|
|Инструменты|11|45, по 6 карточек|
|Вопросы|0|3|
|Секунды|47,718|600|
|USD|0,143128|0,30|
|Valhalla HTTP|63|450|
|Внутренние узлы|32|32|
|Проходы Scheduler|33|72|
|Компиляции|2|24|
|Восстановления|2|2|
|Возвраты к Transport|0|1|
|Дополнительные раунды уточнений|0|0|

32 = 6+6+6+4+6+4. Проверка Runtime.planning_attempt срабатывает перед следующим инкрементом. Последний разрешённый узел b10 успешно обработан. Попытки №33 не было. Повтор b9 потребил узел, но использовал существующее состояние. На 31 уникальное намерение пришлись два дополнительных прохода после снятия предпочтительных времён для версий 15 и 26, отсюда 33. Scheduler занял 2,140 с, из них маршрутизация 1,861 с. Из 63 HTTP было 29 route, 34 status, повторных HTTP-попыток нет. Зарегистрировано 15 точных повторных использований компилятором и 16 чтений сохранённых маршрутов, route_cache_hits=0. Общие городские инструменты модель не вызывала.

Сработало штатное завершение seq 256, completed, search_incomplete=false, затем итоговый snapshot_feasible. При ширине 6 и пределе 10 предложений фактического отбрасывания heuristic_width нет. Поиск ограничен модельными предложениями, шириной, двумя восстановлениями и отбором. limited_generation в shortfall добавляется при малой выдаче. Это не сигнал аварийного прерывания. Риск на следующем запуске остаётся. Перед №11 модель видела remaining_slots=10 при четырёх оставшихся внутренних узлах. Она подала ровно четыре. Лимит узлов не был причиной одного финального варианта.

## 13. Семь реальных запусков

Использованы только каталоги full и поля result.json. Расходы предварительных проб исключены. Последняя пара чисел показывает число поданных и число итоговых snapshot-планов.


|TASK / версия|Статус|LLM|Вход/выход|Tools|HTTP|USD|с|Подано/итог|Причина или результат|
|---|---|---|---|---|---|---|---|---|---|
|11 Typed|invalid_decision|14|25413/1198|11|0|0.055610|20.79|0/0|Короткое окно Activities|
|12 Typed|insufficient_data|18|36827/3127|10|12|0.093678|32.50|0/0|transfer_overlap к 10:15, ремонт не дошёл до повторной компиляции|
|13 Typed|invalid_decision|19|47819/2176|15|6|0.106902|86.98|0/0|Пропущен переход, порядок и буфер|
|14 Joint|invalid_decision|10|32974/2647|15|12|0.076756|30.68|0/0|Время события, маршрут и отдых вне проживания|
|17 Sequential|snapshot_feasible|12|26676/1656|10|45|0.059880|25.24|1/1|Одноплановая программа прошла snapshot|
|22 Pool|insufficient_data|9|41501/3953|10|0|0.108290|36.48|0/0|Шесть invalid_stop|
|24 Pool v2|snapshot_feasible|11|48176/6039|11|63|0.143128|47.72|2/1|Два snapshot, один доминируемый|

Суммарно 0,644244 USD за полные запуски. Менялись контракты, поиск, запрос числа альтернатив, профили и оценка. Это семь диагностических наблюдений на разных версиях, без статистической оценки превосходства. Ретроспективное применение новых метрик к ранним версиям не выполнялось.

## 14. Общие компоненты перед переходом к другим архитектурам

|Интерфейс текущего проекта|Что можно переиспользовать|Что требуется отделить или согласовать|
|---|---|---|
|src.helsinki_runs.load_pilot_case(config, scenario_id), src.experiments.run_one(architecture, request, catalogs, client, runtime, profile, *, changes=None, context=None, routing=None, route_evidence=None, alternative_limit=None, snapshot_policy=None, workflow_contract="legacy")|Единые snapshot, публичный запрос, симулятор, результат|PrivateProfile остаётся у раннера. Планировщик получает client и registry. В v2 нужны доказательства и POLICY, контекст исключён. Изменения запроса ограничены контрактами пула.|
|client.generate(messages, tools, runtime, actor, schema=None), src.architectures.common.session(client, registry, role, task, *, schema=None, allowed=None, history=None, extra_tools=None, dispatch=None, stop_at_question_limit=False, discovery_turns=None, discovery_tools=6, question_answers=None)|Схемы, история, расход и проверка инструментов|Не переносить число ходов Discovery и порядок стадий как обязательную стратегию агента. Проверить формат завершения и численность подаваемого пула.|
|Runtime(run_id, path=None, limits=None, pricing=None), attempt_tool(), planning_attempt(key), reserve_llm(input_tokens, *, actor="llm", monetary_input_tokens=None, output_ceiling=None), summary()|Общий бюджет и события|Один Runtime на весь прогон, включая все роли, делегирования и повторы. Внутренние лимиты branch_limits сейчас настраиваются только в профиле workflow.|
|ToolRegistry(catalogs, request, runtime, simulator=None, *, context=None, routing=None, route_evidence=None, alternative_limit=None, snapshot_policy=None, workflow_contract="legacy"), execute(name, arguments, actor="planner", *, parent_id=None, model_page=False)|Одинаковые определения, карточки, ошибки, ask_user и лог|Согласовать учёт attempt_tool и доступ к кешу страниц, сейчас зависящему от версии пула. Различать вызовы модели и программную работу.|
|src.architectures.joint_workflow.Evidence(registry).collect(events), src.transport_coverage.cover(registry, evidence, bounds, return_by=None, *, revisit=False)|Доступные ID, доказательства и ограниченные поисковые страницы|Evidence находится в joint_workflow, meal_bounds(registry) в sequential. Согласовать общедоступный вызов покрытия или его отсутствие у всех. Не передавать накопленные факты между прогонами.|
|src.intent_adapter.content_schema(decision), bind(value, scope, prior=None), project(value), semantic_hash(stage, intent)|Детерминированные экземпляры и точные ссылки|Внешний адаптер должен выдавать стабильный scope версии и родителя. Отдельно проверять доступность ID и содержательную проекцию. apply_choice(intent, stage, value, offers) предполагает четыре фиксированных стадии.|
|src.temporal.PlanningIntent(transport, stay=None, stops=(), return_mode=None, return_depart_at=None), TemporalScheduler(registry, *, shift_checkout=False, quality=None).schedule(intent, *, complete=False) → TravelState|Проверка выбранного содержания и вычисление времени|Фиксировать одинаковые shift_checkout=True и ScheduleQuality. Для полного результата нужен complete=True и проверенный state.candidate.payload. Оставить модели выбор содержания и реакцию на диагностику.|
|src.architectures.plan_compiler.PlanCompiler(registry).compile(state, version) → Compilation|Переходы, route_id, проверка проекции|Вход компилятора — WorkflowState. Scheduler уже создаёт его и вызывает внутренний _route. Не передавать TravelState вместо WorkflowState и не компилировать второй раз.|
|src.routing.evidence.open_routing(dataset, graph_manifest, store_path, *, access_path=None, client=None), RoutingService.get_route(request), RouteStore.get(route_id), RouteEvidence.resolve(route_id)|Единые неизменяемые доказательства, тарифы и проверка графа|Один холодный Store на прогон. Между ролями передавать ссылки. Соблюдать границы разрешённого контекста и общий счётчик HTTP.|
|src.checks.trip.validate_trip(catalogs, request, plan, *, context=None, route_evidence=None), src.checks.snapshot_feasibility.assess_snapshot(catalogs, request, plan, strict, policy=POLICY)|Общие строгая и экспериментальная проверки|Разделять статусы. Не восстанавливать истинность плана по тексту или факту успеха Scheduler.|
|EvaluatorV2(catalogs, request, evidence, parameters=Parameters()).review(raw, public), select(pool, public, limit=10), evaluate(final, profile, *, limit=10, public=None, status="completed")|Проверки, публичный фронт, независимая оценка|Приватная цель допускается только в независимой оценке и симуляторе. Не давать агенту приватную utility для ремонта. Подавать исходный пул, хранить индексы и отказы.|
|src.helsinki_runs.persist_helsinki_run(directory, config, architecture, scenario_id, client, profile, *, valhalla_client=None, pricing=None, run_id=None), replay_helsinki_run(directory, config, profile=None)|Изоляция каталога, хеши, replay|Текущая конфигурация sequential_pool_v2 явно требует architecture=workflow. Для других архитектур выбирается legacy. Нужен отдельный согласованный вход v2 и равные настройки исполнения, запуск с простой подменой имени некорректен.|

Single Agent должен сам выбирать действия через доступный набор инструментов. Для Simple MAS важны изолированные контексты ролей, явное происхождение сообщений и общий бюджет. Для будущей Blackboard MAS понадобятся версионные ссылки, правила конкурирующих изменений и учёт публикаций. Содержимое trace, контролей и скрытого профиля нельзя использовать в качестве подсказок. Порядок четырёх стадий, ширина, выбор родителей, локальный ремонт и стратегия contrast принадлежат конкретному Workflow.

## 15. Готовность baseline

**Что подтверждено.** В этом development-сценарии не найдено блокирующего дефекта вычисления двух планов, сохранения их происхождения или независимого отбора. Код можно зафиксировать с указанным хешем, оставить семь диагностик вне тестовой статистики и перейти к проектированию интерфейса следующей архитектуры.

**Что блокирует сопоставимый эксперимент.** Нельзя просто переиспользовать профиль Workflow для другого планировщика. До сравнительного запуска необходимо проверить одинаковый доступ к расчёту времени и доказательствам, цены всех действий, политику кеша, обработку исчерпания лимитов и форму подачи кандидатов. Отдельно согласовать отчётность по условным результатам v2. Если исследование требует подтверждённого реального бронирования, оно заблокировано неполнотой источников. Для snapshot-проверки эта неполнота формально отражена.

**Ограничения архитектуры и данных.** Непокрытый родитель A3b, привязка всех десяти вариантов Food к E1a, узкие точные категории, запас ноль внутренних узлов и расхождение remaining_slots с глобальным остатком уменьшают устойчивость. У ранних этапов нет гарантии продолжения. Ожидания свыше трёх часов и ночной выход при Q=2/3 требуют отдельного анализа практического качества. Эти факты не дают оснований ослаблять проверку или добавлять искусственные альтернативы. Единичное SnapshotSuccess@5 не измеряет вероятность успеха и не доказывает наличие пяти различных планов.

Рекомендуемая следующая проверка после согласования — общий офлайн-контракт для одинаковых входов, квот, доказательств, публичного отбора и независимого replay. Реализация других архитектур, изменение метрик и новые эксперименты не выполнялись.

## Приложение. Ответы OpenAI и диагностические сообщения

Ниже приведено содержимое JSON-решений и аргументов функций с сохранением формулировок модели. Служебные оболочки исключены. Для двух ремонтов включено фактическое поле revision из входного сообщения. Номера исходных запросов позволяют проверить всю переданную карточную выборку в локальном архиве.


<details><summary>№1 · transport_search</summary>

```json
{
  "call": 1,
  "stage": "transport_search",
  "request_seq": 3,
  "response_seq": 4,
  "parents": [],
  "revision": null,
  "response": [
    {
      "arguments": "{\"filters_json\":\"{\\\"direction\\\":\\\"outbound\\\",\\\"service_date\\\":\\\"2026-12-19\\\"}\",\"offset\":0,\"limit\":3}",
      "name": "search_transport"
    },
    {
      "arguments": "{\"filters_json\":\"{\\\"direction\\\":\\\"return\\\",\\\"service_date\\\":\\\"2026-12-20\\\"}\",\"offset\":0,\"limit\":3}",
      "name": "search_transport"
    }
  ]
}
```

</details>


<details><summary>№2 · transport_search</summary>

```json
{
  "call": 2,
  "stage": "transport_search",
  "request_seq": 14,
  "response_seq": 15,
  "parents": [],
  "revision": null,
  "response": [
    {
      "arguments": "{\"filters_json\":\"{\\\"direction\\\":\\\"outbound\\\",\\\"service_date\\\":\\\"2026-12-19\\\",\\\"departure_time_from\\\":\\\"06:00\\\"}\",\"offset\":0,\"limit\":3}",
      "name": "search_transport"
    },
    {
      "arguments": "{\"filters_json\":\"{\\\"direction\\\":\\\"return\\\",\\\"service_date\\\":\\\"2026-12-20\\\",\\\"departure_time_from\\\":\\\"15:00\\\"}\",\"offset\":0,\"limit\":3}",
      "name": "search_transport"
    }
  ]
}
```

</details>


<details><summary>№3 · transport</summary>

```json
{
  "call": 3,
  "stage": "transport",
  "request_seq": 28,
  "response_seq": 29,
  "parents": [
    "root"
  ],
  "revision": null,
  "response": {
    "branches": [
      {
        "id": "A",
        "parent_id": "root",
        "decision": {
          "outbound_id": "hel_transport_008",
          "return_id": "hel_transport_069"
        },
        "change": "Earliest reasonable morning outbound (arrive 08:49), latest shown return (depart 15:00).",
        "tradeoff": "Maximizes time in Helsinki (over 6 hours full day), affordable price (36.60+39.80=76.40 EUR), but return is not the cheapest. Good for full day activities and meals."
      },
      {
        "id": "B",
        "parent_id": "root",
        "decision": {
          "outbound_id": "hel_transport_009",
          "return_id": "hel_transport_070"
        },
        "change": "Slightly later outbound (arrive 08:59), second-latest return (depart 15:10), both affordable.",
        "tradeoff": "Nearly as much time in city as A, slightly higher outbound cost (43.80+36.60=80.40 EUR), but return is cheaper. Good for those preferring a bit more morning rest."
      },
      {
        "id": "C",
        "parent_id": "root",
        "decision": {
          "outbound_id": "hel_transport_007",
          "return_id": "hel_transport_051"
        },
        "change": "Early morning outbound (arrive 09:15), earliest shown return (depart 07:10).",
        "tradeoff": "Least time in Helsinki (less than 24 hours, early return), but lowest total cost among early returns (38.00+36.60=74.60 EUR). Suitable for those prioritizing budget and not needing much time on the second day."
      },
      {
        "id": "D",
        "parent_id": "root",
        "decision": {
          "outbound_id": "hel_transport_002",
          "return_id": "hel_transport_049"
        },
        "change": "Very early arrival (06:09), very early return (depart 06:20).",
        "tradeoff": "Allows a full first day but almost no time on the second day. Cheapest outbound (31.80+69.80=101.60 EUR), but expensive return. Useful if only the first day matters."
      },
      {
        "id": "E",
        "parent_id": "root",
        "decision": {
          "outbound_id": "hel_transport_008",
          "return_id": "hel_transport_070"
        },
        "change": "Morning outbound (arrive 08:49), affordable late afternoon return (depart 15:10).",
        "tradeoff": "Good balance of time in city and cost (36.60+36.60=73.20 EUR). Slightly less time than A, but lowest total cost for a late return. Best for maximizing value and time."
      },
      {
        "id": "F",
        "parent_id": "root",
        "decision": {
          "outbound_id": "hel_transport_009",
          "return_id": "hel_transport_069"
        },
        "change": "Later outbound (arrive 08:59), latest shown return (depart 15:00).",
        "tradeoff": "Maximizes time in city, but highest total cost among these (43.80+39.80=83.60 EUR). Good for those who want the most time and are willing to pay a bit more."
      }
    ],
    "unresolved": []
  }
}
```

</details>


<details><summary>№4 · accommodation_search</summary>

```json
{
  "call": 4,
  "stage": "accommodation_search",
  "request_seq": 44,
  "response_seq": 45,
  "parents": [],
  "revision": null,
  "response": [
    {
      "arguments": "{\"filters_json\":\"{\\\"city\\\":\\\"Helsinki\\\",\\\"check_in_date\\\":\\\"2026-12-19\\\",\\\"check_out_date\\\":\\\"2026-12-20\\\",\\\"room_capacity_adults\\\":2}\",\"offset\":0,\"limit\":6}",
      "name": "search_stays"
    },
    {
      "arguments": "{\"filters_json\":\"{\\\"city\\\":\\\"Helsinki\\\",\\\"check_in_date\\\":\\\"2026-12-19\\\",\\\"check_out_date\\\":\\\"2026-12-20\\\",\\\"room_capacity_adults\\\":2}\",\"offset\":6,\"limit\":6}",
      "name": "search_stays"
    }
  ]
}
```

</details>


<details><summary>№5 · accommodation</summary>

```json
{
  "call": 5,
  "stage": "accommodation",
  "request_seq": 57,
  "response_seq": 58,
  "parents": [
    "v1.0.transport.A",
    "v1.0.transport.B",
    "v1.0.transport.C",
    "v1.0.transport.D",
    "v1.0.transport.E",
    "v1.0.transport.F"
  ],
  "revision": null,
  "response": {
    "branches": [
      {
        "id": "A1",
        "parent_id": "v1.0.transport.A",
        "decision": {
          "offer_id": "hel_stay_002",
          "rooms": 1
        },
        "change": "Select Cozy Room Near Itäkeskus Metro (guesthouse, breakfast included, shared bathroom, check-in from 17:00).",
        "tradeoff": "Lowest price (48 EUR), but check-in is late and location is not central. Shared bathroom and kitchen may not suit all, but breakfast is included. Maximizes budget for activities."
      },
      {
        "id": "A2",
        "parent_id": "v1.0.transport.A",
        "decision": {
          "offer_id": "hel_stay_001",
          "rooms": 1
        },
        "change": "Select Cozy Studio Near The City (apartment, private bathroom, check-in from 15:00).",
        "tradeoff": "Affordable (62 EUR), private facilities, but no breakfast. Location is described as near city, but exact centrality/access unknown. Earlier check-in than guesthouse."
      },
      {
        "id": "A3",
        "parent_id": "v1.0.transport.A",
        "decision": {
          "offer_id": "hel_stay_003",
          "rooms": 1
        },
        "change": "Select Hotel F6 (central hotel, breakfast included, private bathroom, check-in from 14:00).",
        "tradeoff": "Much higher price (224 EUR), but central location, hotel amenities, and breakfast included. Maximizes comfort and convenience, but reduces budget for other activities."
      },
      {
        "id": "B1",
        "parent_id": "v1.0.transport.B",
        "decision": {
          "offer_id": "hel_stay_002",
          "rooms": 1
        },
        "change": "Select Cozy Room Near Itäkeskus Metro (guesthouse, breakfast included, shared bathroom, check-in from 17:00).",
        "tradeoff": "Lowest price, but late check-in and not central. Budget-friendly, but less convenient for early arrival."
      },
      {
        "id": "C1",
        "parent_id": "v1.0.transport.C",
        "decision": {
          "offer_id": "hel_stay_001",
          "rooms": 1
        },
        "change": "Select Cozy Studio Near The City (apartment, private bathroom, check-in from 15:00).",
        "tradeoff": "Affordable, private, but no breakfast. Early return means less time to use hotel amenities."
      },
      {
        "id": "E1",
        "parent_id": "v1.0.transport.E",
        "decision": {
          "offer_id": "hel_stay_003",
          "rooms": 1
        },
        "change": "Select Hotel F6 (central hotel, breakfast included, private bathroom, check-in from 14:00).",
        "tradeoff": "Best value for central hotel experience with late return, but high price. Maximizes comfort and time in city."
      }
    ],
    "unresolved": [
      "missing_check_in",
      "missing_check_out",
      "insufficient_rest",
      "daily_visit_missing",
      "daily_meal_missing"
    ]
  }
}
```

</details>


<details><summary>№6 · activities_search</summary>

```json
{
  "call": 6,
  "stage": "activities_search",
  "request_seq": 73,
  "response_seq": 74,
  "parents": [],
  "revision": null,
  "response": [
    {
      "arguments": "{\"filters_json\":\"{\\\"city\\\":\\\"Helsinki\\\",\\\"category\\\":\\\"museum; art; painting\\\"}\",\"offset\":0,\"limit\":6}",
      "name": "search_places"
    },
    {
      "arguments": "{\"filters_json\":\"{\\\"city\\\":\\\"Helsinki\\\",\\\"category\\\":\\\"museum; history\\\"}\",\"offset\":0,\"limit\":6}",
      "name": "search_places"
    },
    {
      "arguments": "{\"filters_json\":\"{\\\"city\\\":\\\"Helsinki\\\",\\\"category\\\":\\\"architecture\\\"}\",\"offset\":0,\"limit\":6}",
      "name": "search_places"
    }
  ]
}
```

</details>


<details><summary>№7 · activities</summary>

```json
{
  "call": 7,
  "stage": "activities",
  "request_seq": 90,
  "response_seq": 91,
  "parents": [
    "v1.0.accommodation.A1",
    "v1.0.accommodation.A2",
    "v1.0.accommodation.A3",
    "v1.0.accommodation.B1",
    "v1.0.accommodation.C1",
    "v1.0.accommodation.E1"
  ],
  "revision": null,
  "response": {
    "branches": [
      {
        "id": "A1a",
        "parent_id": "v1.0.accommodation.A1",
        "decision": {
          "stops": [
            {
              "kind": "check_in",
              "day": "2026-12-19",
              "minutes": 10,
              "mode": "walk"
            },
            {
              "kind": "visit",
              "day": "2026-12-19",
              "minutes": 90,
              "mode": "walk",
              "offer_id": "hel_place_001",
              "booking_id": null
            },
            {
              "kind": "rest",
              "day": "2026-12-19",
              "minutes": 360,
              "mode": "walk"
            },
            {
              "kind": "visit",
              "day": "2026-12-20",
              "minutes": 75,
              "mode": "walk",
              "offer_id": "hel_place_005",
              "booking_id": null
            },
            {
              "kind": "check_out",
              "day": "2026-12-20",
              "minutes": 10,
              "mode": "walk"
            }
          ],
          "return_mode": "walk"
        },
        "change": "Ateneum on arrival day, Sinebrychoff on departure. Both are central, walkable, and fit the art/museum theme. Budget maximized for meals and other activities.",
        "tradeoff": "Late check-in means luggage may need to be carried until 17:00. Shared facilities, but lowest price. Walking only."
      },
      {
        "id": "A2a",
        "parent_id": "v1.0.accommodation.A2",
        "decision": {
          "stops": [
            {
              "kind": "check_in",
              "day": "2026-12-19",
              "minutes": 10,
              "mode": "walk"
            },
            {
              "kind": "visit",
              "day": "2026-12-19",
              "minutes": 75,
              "mode": "walk",
              "offer_id": "hel_place_005",
              "booking_id": null
            },
            {
              "kind": "rest",
              "day": "2026-12-19",
              "minutes": 360,
              "mode": "walk"
            },
            {
              "kind": "visit",
              "day": "2026-12-20",
              "minutes": 90,
              "mode": "walk",
              "offer_id": "hel_place_001",
              "booking_id": null
            },
            {
              "kind": "check_out",
              "day": "2026-12-20",
              "minutes": 10,
              "mode": "walk"
            }
          ],
          "return_mode": "walk"
        },
        "change": "Sinebrychoff on first day, Ateneum on second. Private room, earlier check-in, no breakfast. Both museums are central and walkable.",
        "tradeoff": "Slightly higher price than A1, but more comfort. No breakfast included, but more flexibility for affordable cafes."
      },
      {
        "id": "A3a",
        "parent_id": "v1.0.accommodation.A3",
        "decision": {
          "stops": [
            {
              "kind": "check_in",
              "day": "2026-12-19",
              "minutes": 10,
              "mode": "walk"
            },
            {
              "kind": "visit",
              "day": "2026-12-19",
              "minutes": 90,
              "mode": "walk",
              "offer_id": "hel_place_001",
              "booking_id": null
            },
            {
              "kind": "rest",
              "day": "2026-12-19",
              "minutes": 360,
              "mode": "walk"
            },
            {
              "kind": "visit",
              "day": "2026-12-20",
              "minutes": 75,
              "mode": "walk",
              "offer_id": "hel_place_020",
              "booking_id": null
            },
            {
              "kind": "check_out",
              "day": "2026-12-20",
              "minutes": 10,
              "mode": "walk"
            }
          ],
          "return_mode": "walk"
        },
        "change": "Ateneum on first day, Didrichsen (modernist villa, architecture interest) on second. Central hotel, breakfast included, highest comfort.",
        "tradeoff": "Much higher price, but maximizes comfort and includes a museum with architectural value. Didrichsen is less central, may require public transport or longer walk."
      },
      {
        "id": "B1a",
        "parent_id": "v1.0.accommodation.B1",
        "decision": {
          "stops": [
            {
              "kind": "check_in",
              "day": "2026-12-19",
              "minutes": 10,
              "mode": "walk"
            },
            {
              "kind": "visit",
              "day": "2026-12-19",
              "minutes": 75,
              "mode": "walk",
              "offer_id": "hel_place_020",
              "booking_id": null
            },
            {
              "kind": "rest",
              "day": "2026-12-19",
              "minutes": 360,
              "mode": "walk"
            },
            {
              "kind": "visit",
              "day": "2026-12-20",
              "minutes": 90,
              "mode": "walk",
              "offer_id": "hel_place_001",
              "booking_id": null
            },
            {
              "kind": "check_out",
              "day": "2026-12-20",
              "minutes": 10,
              "mode": "walk"
            }
          ],
          "return_mode": "walk"
        },
        "change": "Didrichsen on first day, Ateneum on second. Budget hotel, breakfast included, but late check-in and not central.",
        "tradeoff": "Lowest price, but Didrichsen is less central and may require more travel. Maximizes budget for meals and activities."
      },
      {
        "id": "C1a",
        "parent_id": "v1.0.accommodation.C1",
        "decision": {
          "stops": [
            {
              "kind": "check_in",
              "day": "2026-12-19",
              "minutes": 10,
              "mode": "walk"
            },
            {
              "kind": "visit",
              "day": "2026-12-19",
              "minutes": 90,
              "mode": "walk",
              "offer_id": "hel_place_001",
              "booking_id": null
            },
            {
              "kind": "rest",
              "day": "2026-12-19",
              "minutes": 360,
              "mode": "walk"
            },
            {
              "kind": "visit",
              "day": "2026-12-20",
              "minutes": 75,
              "mode": "walk",
              "offer_id": "hel_place_005",
              "booking_id": null
            },
            {
              "kind": "check_out",
              "day": "2026-12-20",
              "minutes": 10,
              "mode": "walk"
            }
          ],
          "return_mode": "walk"
        },
        "change": "Ateneum on first day, Sinebrychoff on second. Early return means less time on second day, but both museums are central and walkable.",
        "tradeoff": "Affordable, private, but no breakfast. Early departure limits time for activities on 20th."
      },
      {
        "id": "E1a",
        "parent_id": "v1.0.accommodation.E1",
        "decision": {
          "stops": [
            {
              "kind": "check_in",
              "day": "2026-12-19",
              "minutes": 10,
              "mode": "walk"
            },
            {
              "kind": "visit",
              "day": "2026-12-19",
              "minutes": 75,
              "mode": "walk",
              "offer_id": "hel_place_005",
              "booking_id": null
            },
            {
              "kind": "rest",
              "day": "2026-12-19",
              "minutes": 360,
              "mode": "walk"
            },
            {
              "kind": "visit",
              "day": "2026-12-20",
              "minutes": 90,
              "mode": "walk",
              "offer_id": "hel_place_001",
              "booking_id": null
            },
            {
              "kind": "check_out",
              "day": "2026-12-20",
              "minutes": 10,
              "mode": "walk"
            }
          ],
          "return_mode": "walk"
        },
        "change": "Sinebrychoff on first day, Ateneum on second. Central hotel, breakfast included, late return maximizes time in city.",
        "tradeoff": "High price, but best for comfort, location, and time in Helsinki."
      }
    ],
    "unresolved": []
  }
}
```

</details>


<details><summary>№8 · activities</summary>

```json
{
  "call": 8,
  "stage": "activities",
  "request_seq": 146,
  "response_seq": 147,
  "parents": [
    "v1.0.accommodation.A1",
    "v1.0.accommodation.A2",
    "v1.0.accommodation.A3",
    "v1.0.accommodation.B1",
    "v1.0.accommodation.C1"
  ],
  "revision": {
    "failed_stage": "activities",
    "restart": "activities",
    "rejected": [
      {
        "id": "v1.0.activities.A1a",
        "parent": "v1.0.accommodation.A1",
        "outcome": "conflict",
        "issue": {
          "code": "time_lower_bound",
          "keys": [
            "s-d8dd184ce58342ea-1",
            "s-d8dd184ce58342ea-5",
            "s-d8dd184ce58342ea-4",
            "s-d8dd184ce58342ea-3",
            "s-d8dd184ce58342ea-2",
            "return"
          ],
          "observed": {
            "windows": [
              [
                "2026-12-19T15:00:00+00:00",
                "2026-12-19T21:59:00+00:00"
              ]
            ],
            "earliest": "2026-12-19T06:49:00+00:00"
          },
          "required": {
            "finish_by": "2026-12-19T13:30:00+00:00",
            "minutes": 10,
            "optimistic_travel_minutes": 0
          },
          "deficit_minutes": 100.0,
          "deficit_minor": null,
          "offer_ids": [
            "hel_transport_008",
            "hel_transport_069",
            "hel_stay_002",
            "hel_place_001",
            "hel_place_005"
          ]
        }
      },
      {
        "id": "v1.0.activities.A2a",
        "parent": "v1.0.accommodation.A2",
        "outcome": "conflict",
        "issue": {
          "code": "time_lower_bound",
          "keys": [
            "s-7b7980625f0fc742-4",
            "s-7b7980625f0fc742-5",
            "return"
          ],
          "observed": {
            "windows": [
              [
                "2026-12-20T08:00:00+00:00",
                "2026-12-20T11:10:00+00:00"
              ]
            ],
            "earliest": "2026-12-19T06:49:00+00:00"
          },
          "required": {
            "finish_by": "2026-12-20T08:50:00+00:00",
            "minutes": 90,
            "optimistic_travel_minutes": 0
          },
          "deficit_minutes": 40.0,
          "deficit_minor": null,
          "offer_ids": [
            "hel_transport_008",
            "hel_transport_069",
            "hel_stay_001",
            "hel_place_001"
          ]
        }
      },
      {
        "id": "v1.0.activities.A3a",
        "parent": "v1.0.accommodation.A3",
        "outcome": "unknown",
        "issue": {
          "code": "arrival_window",
          "keys": [
            "s-9bd3373a3ca94599-5"
          ],
          "observed": "2026-12-20T10:43:32.529000+00:00",
          "required": "2026-12-20T09:50:00+00:00",
          "deficit_minutes": 53.54215,
          "deficit_minor": null,
          "offer_ids": [
            "hel_transport_008",
            "hel_transport_069",
            "hel_stay_003"
          ]
        }
      },
      {
        "id": "v1.0.activities.B1a",
        "parent": "v1.0.accommodation.B1",
        "outcome": "conflict",
        "issue": {
          "code": "time_lower_bound",
          "keys": [
            "s-bd5d3df836457a24-1",
            "s-bd5d3df836457a24-5",
            "s-bd5d3df836457a24-4",
            "s-bd5d3df836457a24-3",
            "s-bd5d3df836457a24-2",
            "return"
          ],
          "observed": {
            "windows": [
              [
                "2026-12-19T15:00:00+00:00",
                "2026-12-19T21:59:00+00:00"
              ]
            ],
            "earliest": "2026-12-19T06:59:00+00:00"
          },
          "required": {
            "finish_by": "2026-12-19T14:45:00+00:00",
            "minutes": 10,
            "optimistic_travel_minutes": 0
          },
          "deficit_minutes": 25.0,
          "deficit_minor": null,
          "offer_ids": [
            "hel_transport_009",
            "hel_transport_070",
            "hel_stay_002",
            "hel_place_020",
            "hel_place_001"
          ]
        }
      },
      {
        "id": "v1.0.activities.C1a",
        "parent": "v1.0.accommodation.C1",
        "outcome": "conflict",
        "issue": {
          "code": "activity_window_too_short",
          "observed": {
            "date": "2026-12-20",
            "offer_id": "hel_place_005",
            "opening_hours": [
              [
                "2026-12-20T10:00:00+02:00",
                "2026-12-20T17:00:00+02:00"
              ]
            ],
            "minimum_minutes": 75,
            "return_cutoff": "2026-12-20T06:50:00+02:00",
            "transport_decision": {
              "outbound_id": "hel_transport_007",
              "return_id": "hel_transport_051"
            },
            "affected_transport_fields": [
              "return_id"
            ]
          }
        }
      }
    ],
    "latest_notes": [],
    "preserve": [
      "v1.0.activities.E1a"
    ],
    "action": "Propose only new replacements. Keep accepted siblings."
  },
  "response": {
    "branches": [
      {
        "id": "A1b",
        "parent_id": "v1.0.accommodation.A1",
        "decision": {
          "stops": [
            {
              "kind": "check_in",
              "day": "2026-12-19",
              "minutes": 10,
              "mode": "walk"
            },
            {
              "kind": "visit",
              "day": "2026-12-19",
              "minutes": 75,
              "mode": "walk",
              "offer_id": "hel_place_005",
              "booking_id": null
            },
            {
              "kind": "rest",
              "day": "2026-12-19",
              "minutes": 360,
              "mode": "walk"
            },
            {
              "kind": "visit",
              "day": "2026-12-20",
              "minutes": 90,
              "mode": "walk",
              "offer_id": "hel_place_001",
              "booking_id": null
            },
            {
              "kind": "check_out",
              "day": "2026-12-20",
              "minutes": 10,
              "mode": "walk"
            }
          ],
          "return_mode": "walk"
        },
        "change": "Switches the order of museum visits to fit within opening hours and check-in constraints. Sinebrychoff (shorter visit) on arrival day, Ateneum (longer) on departure day.",
        "tradeoff": "Keeps lowest lodging cost and breakfast, but requires careful timing due to late check-in and location."
      },
      {
        "id": "A2b",
        "parent_id": "v1.0.accommodation.A2",
        "decision": {
          "stops": [
            {
              "kind": "check_in",
              "day": "2026-12-19",
              "minutes": 10,
              "mode": "walk"
            },
            {
              "kind": "visit",
              "day": "2026-12-19",
              "minutes": 90,
              "mode": "walk",
              "offer_id": "hel_place_001",
              "booking_id": null
            },
            {
              "kind": "rest",
              "day": "2026-12-19",
              "minutes": 360,
              "mode": "walk"
            },
            {
              "kind": "visit",
              "day": "2026-12-20",
              "minutes": 75,
              "mode": "walk",
              "offer_id": "hel_place_020",
              "booking_id": null
            },
            {
              "kind": "check_out",
              "day": "2026-12-20",
              "minutes": 10,
              "mode": "walk"
            }
          ],
          "return_mode": "walk"
        },
        "change": "Swaps Sinebrychoff for Didrichsen on day 2, using Ateneum on day 1. Didrichsen's longer hours allow a visit before check-out.",
        "tradeoff": "Slightly higher lodging cost, no breakfast, but more central and private. Didrichsen offers a modernist architecture angle."
      },
      {
        "id": "A3b",
        "parent_id": "v1.0.accommodation.A3",
        "decision": {
          "stops": [
            {
              "kind": "check_in",
              "day": "2026-12-19",
              "minutes": 10,
              "mode": "walk"
            },
            {
              "kind": "visit",
              "day": "2026-12-19",
              "minutes": 75,
              "mode": "walk",
              "offer_id": "hel_place_005",
              "booking_id": null
            },
            {
              "kind": "rest",
              "day": "2026-12-19",
              "minutes": 360,
              "mode": "walk"
            },
            {
              "kind": "visit",
              "day": "2026-12-20",
              "minutes": 90,
              "mode": "walk",
              "offer_id": "hel_place_001",
              "booking_id": null
            },
            {
              "kind": "check_out",
              "day": "2026-12-20",
              "minutes": 10,
              "mode": "walk"
            }
          ],
          "return_mode": "walk"
        },
        "change": "Uses Sinebrychoff on day 1 and Ateneum on day 2, matching opening hours and maximizing time in central Helsinki.",
        "tradeoff": "Highest lodging cost, but best location and comfort. Both museums are central and walkable."
      },
      {
        "id": "B1b",
        "parent_id": "v1.0.accommodation.B1",
        "decision": {
          "stops": [
            {
              "kind": "check_in",
              "day": "2026-12-19",
              "minutes": 10,
              "mode": "walk"
            },
            {
              "kind": "visit",
              "day": "2026-12-19",
              "minutes": 90,
              "mode": "walk",
              "offer_id": "hel_place_001",
              "booking_id": null
            },
            {
              "kind": "rest",
              "day": "2026-12-19",
              "minutes": 360,
              "mode": "walk"
            },
            {
              "kind": "visit",
              "day": "2026-12-20",
              "minutes": 75,
              "mode": "walk",
              "offer_id": "hel_place_020",
              "booking_id": null
            },
            {
              "kind": "check_out",
              "day": "2026-12-20",
              "minutes": 10,
              "mode": "walk"
            }
          ],
          "return_mode": "walk"
        },
        "change": "Ateneum on day 1, Didrichsen on day 2. Both fit within opening hours and allow for required rest.",
        "tradeoff": "Lowest price, but less central and later check-in. Didrichsen adds architectural interest."
      }
    ],
    "unresolved": [
      "v1.0.accommodation.C1"
    ]
  }
}
```

</details>


<details><summary>№9 · food_search</summary>

```json
{
  "call": 9,
  "stage": "food_search",
  "request_seq": 158,
  "response_seq": 159,
  "parents": [],
  "revision": null,
  "response": [
    {
      "arguments": "{\"filters_json\":\"{\\\"city\\\":\\\"Helsinki\\\"}\",\"offset\":0,\"limit\":6}",
      "name": "search_food"
    },
    {
      "arguments": "{\"filters_json\":\"{\\\"city\\\":\\\"Helsinki\\\"}\",\"offset\":6,\"limit\":6}",
      "name": "search_food"
    }
  ]
}
```

</details>


<details><summary>№10 · food</summary>

```json
{
  "call": 10,
  "stage": "food",
  "request_seq": 171,
  "response_seq": 172,
  "parents": [
    "v1.0.activities.E1a",
    "v1.0r1.activities.A3b"
  ],
  "revision": null,
  "response": {
    "branches": [
      {
        "id": "b1",
        "parent_id": "v1.0.activities.E1a",
        "decision": {
          "meals": [
            {
              "day": "2026-12-19",
              "minutes": 45,
              "mode": "walk",
              "offer_id": "hel_food_004",
              "meal_type": "lunch",
              "booking_id": null,
              "before_key": "s-f35bc2cd783cff0b-2",
              "onward_mode": "walk"
            },
            {
              "day": "2026-12-20",
              "minutes": 30,
              "mode": "walk",
              "offer_id": "hel_food_001",
              "meal_type": "snack",
              "booking_id": null,
              "before_key": "s-f35bc2cd783cff0b-4",
              "onward_mode": "walk"
            }
          ]
        },
        "change": "Add lunch at Cafe Engel before museum on 19th (central, Finnish, affordable, long breakfast hours). Add snack at Cafe Regatta before museum on 20th (iconic, scenic, low cost).",
        "tradeoff": "Engel is more expensive than a basic snack but offers a full meal and local atmosphere. Regatta is a budget-friendly, classic Helsinki experience."
      },
      {
        "id": "b2",
        "parent_id": "v1.0.activities.E1a",
        "decision": {
          "meals": [
            {
              "day": "2026-12-19",
              "minutes": 45,
              "mode": "walk",
              "offer_id": "hel_food_002",
              "meal_type": "lunch",
              "booking_id": null,
              "before_key": "s-f35bc2cd783cff0b-2",
              "onward_mode": "walk"
            },
            {
              "day": "2026-12-20",
              "minutes": 45,
              "mode": "walk",
              "offer_id": "hel_food_003",
              "meal_type": "snack",
              "booking_id": null,
              "before_key": "s-f35bc2cd783cff0b-4",
              "onward_mode": "walk"
            }
          ]
        },
        "change": "Add lunch at Ekberg Café before museum on 19th (historic, central, brunch/lunch options). Add snack at Fazer Café before museum on 20th (famous, central, affordable).",
        "tradeoff": "Ekberg is pricier but historic and offers brunch. Fazer is a classic Helsinki cafe, less expensive than Engel, but snack only."
      },
      {
        "id": "b3",
        "parent_id": "v1.0.activities.E1a",
        "decision": {
          "meals": [
            {
              "day": "2026-12-19",
              "minutes": 30,
              "mode": "walk",
              "offer_id": "hel_food_005",
              "meal_type": "lunch",
              "booking_id": null,
              "before_key": "s-f35bc2cd783cff0b-2",
              "onward_mode": "walk"
            },
            {
              "day": "2026-12-20",
              "minutes": 45,
              "mode": "walk",
              "offer_id": "hel_food_004",
              "meal_type": "lunch",
              "booking_id": null,
              "before_key": "s-f35bc2cd783cff0b-4",
              "onward_mode": "walk"
            }
          ]
        },
        "change": "Add lunch at Oodi Food & Co before museum on 19th (modern, affordable, quick). Add lunch at Cafe Engel before museum on 20th (central, Finnish, full meal).",
        "tradeoff": "Oodi is cheaper and faster, but less atmospheric than Engel or Ekberg. Engel on the 20th offers a more substantial meal."
      },
      {
        "id": "b4",
        "parent_id": "v1.0.activities.E1a",
        "decision": {
          "meals": [
            {
              "day": "2026-12-19",
              "minutes": 30,
              "mode": "walk",
              "offer_id": "hel_food_001",
              "meal_type": "snack",
              "booking_id": null,
              "before_key": "s-f35bc2cd783cff0b-2",
              "onward_mode": "walk"
            },
            {
              "day": "2026-12-20",
              "minutes": 45,
              "mode": "walk",
              "offer_id": "hel_food_002",
              "meal_type": "lunch",
              "booking_id": null,
              "before_key": "s-f35bc2cd783cff0b-4",
              "onward_mode": "walk"
            }
          ]
        },
        "change": "Add snack at Cafe Regatta before museum on 19th (budget, scenic). Add lunch at Ekberg Café before museum on 20th (historic, brunch/lunch).",
        "tradeoff": "Regatta is the lowest cost, but only a snack. Ekberg on the 20th provides a more filling meal and classic setting."
      },
      {
        "id": "b5",
        "parent_id": "v1.0.activities.E1a",
        "decision": {
          "meals": [
            {
              "day": "2026-12-19",
              "minutes": 45,
              "mode": "walk",
              "offer_id": "hel_food_003",
              "meal_type": "snack",
              "booking_id": null,
              "before_key": "s-f35bc2cd783cff0b-2",
              "onward_mode": "walk"
            },
            {
              "day": "2026-12-20",
              "minutes": 30,
              "mode": "walk",
              "offer_id": "hel_food_005",
              "meal_type": "lunch",
              "booking_id": null,
              "before_key": "s-f35bc2cd783cff0b-4",
              "onward_mode": "walk"
            }
          ]
        },
        "change": "Add snack at Fazer Café before museum on 19th (central, affordable, classic). Add lunch at Oodi Food & Co before museum on 20th (modern, affordable, quick).",
        "tradeoff": "Both are affordable and central, but Oodi is more modern and less atmospheric than traditional cafes."
      },
      {
        "id": "b6",
        "parent_id": "v1.0.activities.E1a",
        "decision": {
          "meals": [
            {
              "day": "2026-12-19",
              "minutes": 45,
              "mode": "walk",
              "offer_id": "hel_food_004",
              "meal_type": "lunch",
              "booking_id": null,
              "before_key": "s-f35bc2cd783cff0b-2",
              "onward_mode": "walk"
            },
            {
              "day": "2026-12-20",
              "minutes": 45,
              "mode": "walk",
              "offer_id": "hel_food_004",
              "meal_type": "lunch",
              "booking_id": null,
              "before_key": "s-f35bc2cd783cff0b-4",
              "onward_mode": "walk"
            }
          ]
        },
        "change": "Add lunch at Cafe Engel before museum on both days (central, Finnish, full meal, long breakfast hours).",
        "tradeoff": "Consistent, classic Helsinki experience, but higher cost than snacks or Oodi. Maximizes local atmosphere."
      }
    ],
    "unresolved": []
  }
}
```

</details>


<details><summary>№11 · food</summary>

```json
{
  "call": 11,
  "stage": "food",
  "request_seq": 222,
  "response_seq": 223,
  "parents": [
    "v1.0.activities.E1a"
  ],
  "revision": {
    "failed_stage": "food",
    "restart": "food",
    "rejected": [
      {
        "id": "v1.0.food.b2",
        "parent": "v1.0.activities.E1a",
        "outcome": "conflict",
        "issue": {
          "code": "time_lower_bound",
          "keys": [
            "m-4b6f9ed40f83c743-2",
            "s-f35bc2cd783cff0b-5",
            "s-f35bc2cd783cff0b-4",
            "return"
          ],
          "observed": {
            "windows": [
              [
                "2026-12-20T08:00:00+00:00",
                "2026-12-20T12:05:00+00:00"
              ]
            ],
            "earliest": "2026-12-19T06:49:00+00:00"
          },
          "required": {
            "finish_by": "2026-12-20T08:20:00+00:00",
            "minutes": 45,
            "optimistic_travel_minutes": 0
          },
          "deficit_minutes": 25.0,
          "deficit_minor": null,
          "offer_ids": [
            "hel_transport_008",
            "hel_transport_070",
            "hel_stay_003",
            "hel_food_003",
            "hel_place_001"
          ]
        }
      },
      {
        "id": "v1.0.food.b3",
        "parent": "v1.0.activities.E1a",
        "outcome": "conflict",
        "issue": {
          "code": "time_lower_bound",
          "keys": [
            "m-144f88b559761709-2",
            "s-f35bc2cd783cff0b-5",
            "s-f35bc2cd783cff0b-4",
            "return"
          ],
          "observed": {
            "windows": [
              [
                "2026-12-20T08:00:00+00:00",
                "2026-12-20T12:05:00+00:00"
              ]
            ],
            "earliest": "2026-12-19T06:49:00+00:00"
          },
          "required": {
            "finish_by": "2026-12-20T08:20:00+00:00",
            "minutes": 45,
            "optimistic_travel_minutes": 0
          },
          "deficit_minutes": 25.0,
          "deficit_minor": null,
          "offer_ids": [
            "hel_transport_008",
            "hel_transport_070",
            "hel_stay_003",
            "hel_food_004",
            "hel_place_001"
          ]
        }
      },
      {
        "id": "v1.0.food.b4",
        "parent": "v1.0.activities.E1a",
        "outcome": "unknown",
        "issue": {
          "code": "arrival_window",
          "keys": [
            "s-f35bc2cd783cff0b-2"
          ],
          "observed": "2026-12-19T13:50:03.765000+00:00",
          "required": "2026-12-19T13:45:00+00:00",
          "deficit_minutes": 5.06275,
          "deficit_minor": null,
          "offer_ids": [
            "hel_transport_008",
            "hel_transport_070",
            "hel_stay_003",
            "hel_place_005"
          ]
        }
      },
      {
        "id": "v1.0.food.b5",
        "parent": "v1.0.activities.E1a",
        "outcome": "conflict",
        "issue": {
          "code": "time_lower_bound",
          "keys": [
            "m-1f604e0e8cead645-2",
            "s-f35bc2cd783cff0b-5",
            "s-f35bc2cd783cff0b-4",
            "return"
          ],
          "observed": {
            "windows": [
              [
                "2026-12-20T10:00:00+00:00",
                "2026-12-20T12:20:00+00:00"
              ]
            ],
            "earliest": "2026-12-19T06:49:00+00:00"
          },
          "required": {
            "finish_by": "2026-12-20T08:20:00+00:00",
            "minutes": 30,
            "optimistic_travel_minutes": 0
          },
          "deficit_minutes": 130.0,
          "deficit_minor": null,
          "offer_ids": [
            "hel_transport_008",
            "hel_transport_070",
            "hel_stay_003",
            "hel_food_005",
            "hel_place_001"
          ]
        }
      },
      {
        "id": "v1.0.food.b6",
        "parent": "v1.0.activities.E1a",
        "outcome": "conflict",
        "issue": {
          "code": "time_lower_bound",
          "keys": [
            "m-a2a190466e708791-2",
            "s-f35bc2cd783cff0b-5",
            "s-f35bc2cd783cff0b-4",
            "return"
          ],
          "observed": {
            "windows": [
              [
                "2026-12-20T08:00:00+00:00",
                "2026-12-20T12:05:00+00:00"
              ]
            ],
            "earliest": "2026-12-19T06:49:00+00:00"
          },
          "required": {
            "finish_by": "2026-12-20T08:20:00+00:00",
            "minutes": 45,
            "optimistic_travel_minutes": 0
          },
          "deficit_minutes": 25.0,
          "deficit_minor": null,
          "offer_ids": [
            "hel_transport_008",
            "hel_transport_070",
            "hel_stay_003",
            "hel_food_004",
            "hel_place_001"
          ]
        }
      }
    ],
    "latest_notes": [],
    "preserve": [
      "v1.0.food.b1"
    ],
    "action": "Propose only new replacements. Keep accepted siblings."
  },
  "response": {
    "branches": [
      {
        "id": "v1.0.food.b7",
        "parent_id": "v1.0.activities.E1a",
        "decision": {
          "meals": [
            {
              "day": "2026-12-19",
              "minutes": 30,
              "mode": "walk",
              "offer_id": "hel_food_001",
              "meal_type": "snack",
              "booking_id": null,
              "before_key": "s-f35bc2cd783cff0b-2",
              "onward_mode": "walk"
            },
            {
              "day": "2026-12-20",
              "minutes": 45,
              "mode": "walk",
              "offer_id": "hel_food_003",
              "meal_type": "snack",
              "booking_id": null,
              "before_key": "s-f35bc2cd783cff0b-4",
              "onward_mode": "walk"
            }
          ]
        },
        "change": "Both days use affordable, central cafes for snacks (Regatta and Fazer).",
        "tradeoff": "Lowest cost, but lighter meals and less variety."
      },
      {
        "id": "v1.0.food.b8",
        "parent_id": "v1.0.activities.E1a",
        "decision": {
          "meals": [
            {
              "day": "2026-12-19",
              "minutes": 45,
              "mode": "walk",
              "offer_id": "hel_food_002",
              "meal_type": "lunch",
              "booking_id": null,
              "before_key": "s-f35bc2cd783cff0b-2",
              "onward_mode": "walk"
            },
            {
              "day": "2026-12-20",
              "minutes": 30,
              "mode": "walk",
              "offer_id": "hel_food_005",
              "meal_type": "lunch",
              "booking_id": null,
              "before_key": "s-f35bc2cd783cff0b-4",
              "onward_mode": "walk"
            }
          ]
        },
        "change": "Day 1: Ekberg Café for a more substantial lunch; Day 2: Oodi Food & Co for a quick lunch.",
        "tradeoff": "Slightly higher cost, more filling meals, still central and walkable."
      },
      {
        "id": "v1.0.food.b9",
        "parent_id": "v1.0.activities.E1a",
        "decision": {
          "meals": [
            {
              "day": "2026-12-19",
              "minutes": 45,
              "mode": "walk",
              "offer_id": "hel_food_004",
              "meal_type": "lunch",
              "booking_id": null,
              "before_key": "s-f35bc2cd783cff0b-2",
              "onward_mode": "walk"
            },
            {
              "day": "2026-12-20",
              "minutes": 30,
              "mode": "walk",
              "offer_id": "hel_food_001",
              "meal_type": "snack",
              "booking_id": null,
              "before_key": "s-f35bc2cd783cff0b-4",
              "onward_mode": "walk"
            }
          ]
        },
        "change": "Day 1: Cafe Engel for a classic lunch; Day 2: Regatta for a light snack.",
        "tradeoff": "Mixes a more atmospheric lunch with a budget snack; balances cost and experience."
      },
      {
        "id": "v1.0.food.b10",
        "parent_id": "v1.0.activities.E1a",
        "decision": {
          "meals": [
            {
              "day": "2026-12-19",
              "minutes": 30,
              "mode": "walk",
              "offer_id": "hel_food_005",
              "meal_type": "lunch",
              "booking_id": null,
              "before_key": "s-f35bc2cd783cff0b-2",
              "onward_mode": "walk"
            },
            {
              "day": "2026-12-20",
              "minutes": 45,
              "mode": "walk",
              "offer_id": "hel_food_002",
              "meal_type": "lunch",
              "booking_id": null,
              "before_key": "s-f35bc2cd783cff0b-4",
              "onward_mode": "walk"
            }
          ]
        },
        "change": "Day 1: Oodi Food & Co for a quick lunch; Day 2: Ekberg Café for a more relaxed lunch.",
        "tradeoff": "Switches the order of quick and leisurely meals; both days remain central and walkable."
      }
    ],
    "unresolved": []
  }
}
```

</details>

