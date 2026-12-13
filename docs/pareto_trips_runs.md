# Контрольный поиск альтернатив

DeepSeek Flash, reasoning выключен. Helsinki, 19–20 декабря 2026 года, два взрослых. [Спецификация](pareto_trips_v1.md). Серии 12 и 13 промежуточные. Серия 14 после устранения повторных проверок. 15 — отдельная проверка Fixed Workflow после разделения квоты генерации и сравнения. Везде холодный кеш. Указана выполнимость по snapshot, бронирования не подтверждены.

Программа считается отдельно по рейсам, условиям номера и множеству посещений по дням. Вариации кафе, темпа, порядка и внутренних перемещений при фиксированной основе не увеличивают это число. Колонка «Фронт» до удаления повторов. В скобках после номера варианта указан индекс в selection_v2.pool с нуля. U — нижняя граница персонализации после завершения.

|Серия|Архитектура|Поданы|Выполнимы|Основы|Фронт|Выданы|Вопросы|Success@10|Остановка|Вызовы|Секунды|USD|
|---|---|---:|---:|---:|---:|---:|---:|---|---|---:|---:|---:|
|15|workflow|13|13|13|1|1|3|True|snapshot_feasible|10|54.4|0.00665930|
|14|workflow|3|3|3|2|2|0|True|resource_limit|10|40.7|0.00566680|
|14|single_agent|4|4|4|3|2|2|False|tools|24|41.6|0.00858728|
|14|mas|4|4|4|2|2|2|False|llm_attempts|40|67.4|0.01330388|
|14|blackboard|5|5|5|4|4|0|False|board_reserve|35|70.2|0.01484066|
|13|workflow|9|9|6|6|5|2|True|snapshot_feasible|10|46.8|0.00570616|
|13|single_agent|3|3|3|2|2|2|True|tools|33|46.8|0.01050118|
|13|mas|1|1|1|1|1|0|False|llm_attempts|40|61.6|0.01278742|
|13|blackboard|2|2|2|1|1|0|False|board_reserve|35|63.2|0.01434942|
|12|workflow|8|8|8|7|7|3|True|snapshot_feasible|10|41.4|0.00527594|
|12|single_agent|9|9|8|6|5|0|False|tools|31|47.9|0.01119858|
|12|mas|3|3|3|1|1|0|True|llm_attempts|40|56.1|0.01113492|
|12|blackboard|2|2|2|2|2|0|True|board_reserve|35|60.1|0.01323760|

Итого $0.13324914. Независимый replay без сети совпал во всех перечисленных прогонах. Локальные журналы находятся в `runs/helsinki-openrouter/<имя прогона>/full`. Стоимость в таблицах путешествий дана на двоих. Время в Хельсинки от прибытия 19-го до отправления 20-го. Номера билетов и номеров проживания сокращены до последних трёх цифр. Ответ null означает отсутствие сведений. Влияние вопросов рассчитывается повторным отбором на том же составе проверенных вариантов до и после ответа.

## Что изменили ответы

- В отдельной проверке 15 после первых пяти планов бесплатная отмена не была приоритетом. Комфортные €450 подняли вариант 2 на первое место, затем запрос включённого завтрака вернул лидерство варианту 0. Модель предложила ещё восемь проверенных вариантов. У победителя 12 она заменила Cozy Studio на Hotel F6 с завтраком и убрала дополнительный перекус. Ходьба сократилась со 111 до 68 минут, цена выросла с €308,50 до €422,80. В пояснении модель ошибочно ожидала превышения комфортной суммы. Решение проверено по рассчитанной стоимости. У победителя максимальные открытые C, F, H и M, нейтральный P, лучший Q наравне с другими вариантами и минимум ходьбы. При суммах ниже €450 дополнительная экономия не улучшала цель. Все 12 исключений объяснены доминированием.
- В серии 14 Single Agent поменял лидера после уточнения суммы. Отель Citybox с большей ходьбой опередил Radisson RED. Программа у всех четырёх кандидатов совпадала. В Simple MAS два последних ответа изменили публичные баллы, но все четыре поездки превышали нежелательные 90 минут ходьбы. На содержательную переработку уже не осталось вызовов. У Blackboard порог для вопроса не достигнут ни в одной серии.
- В серии 14 Fixed Workflow достиг лимита 32 внутренних ветвей до вопросов. После этой серии сравнение доступного пула разрешено и при исчерпании локальной квоты генерации. Глобальные ограничения продолжают действовать. В отдельном запуске 15 полностью использованы 32 ветви без попытки превысить квоту, поэтому обработка именно такого прерывания там не воспроизведена.

## Интерпретация

Порог успеха SnapshotSuccess@10 сохранён. Полезность скрытого профиля вычисляется только при оценке. Статус resource_limit отдельно отражает остановку. Выданные доказанные результаты учитываются по прежнему протоколу. Результаты промежуточных серий не объединены в общий пул. Стабильная выдача 5–10 вариантов и раннее использование вопросов всеми архитектурами не продемонстрированы.

## helsinki_smoke_01-flash-workflow-15

Различных пар билетов, условий жилья, последовательностей посещений, наборов питания и дневных длительностей посещений соответственно — 1, 3, 12, 13, 9.

- Событие 479. Is free cancellation a priority? Ответ false. На доступных вариантах [0, 2, 4, 1] → [0, 2, 4, 1]. Баллы по порядку подачи [0.7143, 0.6429, 0.6964, 0.6825, 0.6607] → [0.7143, 0.6429, 0.6964, 0.6825, 0.6607].

- Событие 485. What trip cost is comfortable in minor currency units? Ответ 45000. На доступных вариантах [0, 2, 4, 1] → [2, 0, 4, 1]. Баллы по порядку подачи [0.7143, 0.6429, 0.6964, 0.6825, 0.6607] → [0.7567, 0.66, 0.7679, 0.754, 0.7321].

- Событие 491. Is included breakfast a priority? Ответ true. На доступных вариантах [2, 0, 4, 1] → [0, 1, 2, 4]. Баллы по порядку подачи [0.7567, 0.66, 0.7679, 0.754, 0.7321] → [0.8281, 0.7314, 0.6964, 0.6825, 0.6607].

|№ (индекс)|Билеты и время в Хельсинки|Жильё|Посещения и питание 19-го / 20-го|Минуты посещений|€|Ходьба, мин|Q|U|
|---|---|---|---|---|---:|---:|---:|---:|
|1 (12)|009 + 079, 08:59 — 18:20|Hotel F6 (003)|Oodi Central Library → Helsinki City Museum → Fazer Café Kluuvikatu / Kiasma Museum of Contemporary Art → Cafe Engel|[120.0, 90.0]|422.80|68|0.667|0.904|

Причины исключения по индексам — 0 dominated (9), 1 dominated (7), 2 dominated (10), 3 dominated (2), 4 dominated (12), 5 dominated (12), 6 dominated (9), 7 dominated (12), 8 dominated (9), 9 dominated (12), 10 dominated (12), 11 dominated (12)

## helsinki_smoke_01-flash-workflow-14

Различных пар билетов, условий жилья, последовательностей посещений, наборов питания и дневных длительностей посещений соответственно — 3, 2, 3, 3, 3.

Вопросов не было.

|№ (индекс)|Билеты и время в Хельсинки|Жильё|Посещения и питание 19-го / 20-го|Минуты посещений|€|Ходьба, мин|Q|U|
|---|---|---|---|---|---:|---:|---:|---:|
|1 (1)|009 + 079, 08:59 — 18:20|Hotel F6 (003)|Ateneum Art Museum → Cafe Regatta → Cafe Engel / Oodi Food & Co — first floor → Helsinki City Museum|[90.0, 90.0]|444.50|127|0.667|0.750|
|2 (2)|009 + 065, 08:59 — 13:20|Hotel F6 (003)|Kiasma Museum of Contemporary Art → Oodi Food & Co — first floor → Savotta / Ekberg Café → Helsinki City Museum|[90.0, 75.0]|507.20|77|0.667|0.738|

Причины исключения по индексам — 0 dominated (1)

## helsinki_smoke_01-flash-single_agent-14

Различных пар билетов, условий жилья, последовательностей посещений, наборов питания и дневных длительностей посещений соответственно — 2, 3, 1, 1, 1.

- Событие 519. Is free cancellation a priority? Ответ false. На доступных вариантах [2, 1] → [2, 1]. Баллы по порядку подачи [0.7143, 0.7143, 0.7143, 0.7143] → [0.7143, 0.7143, 0.7143, 0.7143].

- Событие 526. What trip cost is comfortable in minor currency units? Ответ 45000. На доступных вариантах [2, 1] → [1, 2]. Баллы по порядку подачи [0.7143, 0.7143, 0.7143, 0.7143] → [0.7857, 0.7857, 0.7772, 0.7857].

|№ (индекс)|Билеты и время в Хельсинки|Жильё|Посещения и питание 19-го / 20-го|Минуты посещений|€|Ходьба, мин|Q|U|
|---|---|---|---|---|---:|---:|---:|---:|
|1 (1)|019 + 072, 11:59 — 15:59|Citybox Helsinki (133)|Torikorttelit — historic outdoor blocks → Fazer Café Kluuvikatu → Helsinki City Museum → Architecture & Design Museum — Korkeavuorenkatu → Cafe Engel / Ekberg Café → Ateneum Art Museum → Oodi Central Library → Cafe Regatta|[210.0, 135.0]|400.10|198|0.667|0.607|
|2 (2)|018 + 072, 11:39 — 15:59|Radisson RED Helsinki (054)|Torikorttelit — historic outdoor blocks → Fazer Café Kluuvikatu → Helsinki City Museum → Architecture & Design Museum — Korkeavuorenkatu → Cafe Engel / Ekberg Café → Ateneum Art Museum → Oodi Central Library → Cafe Regatta|[210.0, 135.0]|458.90|154|0.667|0.599|

Причины исключения по индексам — 3 dominated (0), 0 duplicate (1)

## helsinki_smoke_01-flash-mas-14

Различных пар билетов, условий жилья, последовательностей посещений, наборов питания и дневных длительностей посещений соответственно — 3, 2, 2, 2, 2.

- Событие 574. What are your comfortable and undesirable total walking minutes? Ответ [45, 90]. На доступных вариантах [3, 0] → [3, 0]. Баллы по порядку подачи [0.6429, 0.6429, 0.6429, 0.6429] → [0.5714, 0.5714, 0.5714, 0.5714].

- Событие 582. What daily visit-minute range is comfortable? Ответ [[0, 90], [0, 90]]. На доступных вариантах [3, 0] → [3, 0]. Баллы по порядку подачи [0.5714, 0.5714, 0.5714, 0.5714] → [0.5833, 0.5833, 0.5357, 0.5833].

|№ (индекс)|Билеты и время в Хельсинки|Жильё|Посещения и питание 19-го / 20-го|Минуты посещений|€|Ходьба, мин|Q|U|
|---|---|---|---|---|---:|---:|---:|---:|
|1 (3)|013 + 080, 09:39 — 19:00|Citybox Helsinki (133)|Helsinki City Museum → Fazer Café Kluuvikatu → Ateneum Art Museum / Fazer Café Kluuvikatu → Amos Rex → Cafe Regatta|[165.0, 90.0]|340.10|155|0.667|0.583|
|2 (0)|014 + 080, 09:59 — 19:00|Radisson RED Helsinki (054)|Helsinki City Museum → Fazer Café Kluuvikatu → Ateneum Art Museum / Fazer Café Kluuvikatu → Amos Rex → Cafe Regatta|[165.0, 90.0]|363.10|105|0.667|0.583|

Причины исключения по индексам — 1 dominated (3), 2 dominated (0)

## helsinki_smoke_01-flash-blackboard-14

Различных пар билетов, условий жилья, последовательностей посещений, наборов питания и дневных длительностей посещений соответственно — 3, 2, 4, 3, 4.

Вопросов не было.

|№ (индекс)|Билеты и время в Хельсинки|Жильё|Посещения и питание 19-го / 20-го|Минуты посещений|€|Ходьба, мин|Q|U|
|---|---|---|---|---|---:|---:|---:|---:|
|1 (4)|014 + 079, 09:59 — 18:20|The Folks Hotel Konepaja (030)|Helsinki City Museum → Fazer Café Kluuvikatu → Ateneum Art Museum → Kiasma Museum of Contemporary Art → Cafe Regatta / Ekberg Café → HAM Helsinki Art Museum → Oodi Food & Co — first floor|[255.0, 75.0]|460.30|160|0.667|0.562|
|2 (1)|014 + 077, 09:59 — 17:20|The Folks Hotel Konepaja (030)|Helsinki City Museum → Fazer Café Kluuvikatu → Ateneum Art Museum → Cafe Regatta / Ekberg Café → HAM Helsinki Art Museum → Amos Rex → Oodi Food & Co — first floor|[165.0, 175.0]|466.30|160|0.667|0.500|
|3 (0)|014 + 079, 09:59 — 18:20|Hotel F6 (003)|Helsinki City Museum → Fazer Café Kluuvikatu → Ateneum Art Museum → Kiasma Museum of Contemporary Art → Cafe Regatta / Ekberg Café → HAM Helsinki Art Museum → Oodi Food & Co — first floor|[255.0, 75.0]|544.30|130|0.667|0.624|
|4 (3)|014 + 072, 09:59 — 15:59|Hotel F6 (003)|Helsinki City Museum → Fazer Café Kluuvikatu → Ateneum Art Museum → Cafe Regatta / Oodi Food & Co — first floor → Amos Rex → Fazer Café Kluuvikatu|[165.0, 90.0]|466.10|131|0.722|0.675|

Причины исключения по индексам — 2 dominated (0)

## helsinki_smoke_01-flash-workflow-13

Различных пар билетов, условий жилья, последовательностей посещений, наборов питания и дневных длительностей посещений соответственно — 3, 2, 5, 7, 4.

- Событие 372. Is free cancellation a priority? Ответ false. На доступных вариантах [0, 2, 3, 1] → [0, 2, 3, 1]. Баллы по порядку подачи [0.6429, 0.5714, 0.6071, 0.5816] → [0.6429, 0.5714, 0.6071, 0.5816].

- Событие 378. What are your comfortable and undesirable total walking minutes? Ответ [45, 90]. На доступных вариантах [0, 2, 3, 1] → [1, 0, 2, 3]. Баллы по порядку подачи [0.6429, 0.5714, 0.6071, 0.5816] → [0.5714, 0.6033, 0.5357, 0.5212].

|№ (индекс)|Билеты и время в Хельсинки|Жильё|Посещения и питание 19-го / 20-го|Минуты посещений|€|Ходьба, мин|Q|U|
|---|---|---|---|---|---:|---:|---:|---:|
|1 (6)|009 + 072, 08:59 — 15:59|Hotel F6 (003)|Helsinki City Museum → Fazer Café Kluuvikatu → Cafe Engel / Ateneum Art Museum → Ekberg Café|[90.0, 90.0]|444.60|63|0.667|0.872|
|2 (8)|009 + 072, 08:59 — 15:59|The Folks Hotel Konepaja (030)|Helsinki City Museum → Cafe Regatta → Savotta / Ateneum Art Museum → Fazer Café Kluuvikatu|[75.0, 90.0]|360.30|204|0.667|0.643|
|3 (4)|009 + 072, 08:59 — 15:59|Hotel F6 (003)|Helsinki City Museum → Cafe Regatta → Cafe Engel / Ateneum Art Museum → Cafe Engel|[90.0, 90.0]|438.10|123|0.667|0.786|
|4 (2)|009 + 072, 08:59 — 15:59|The Folks Hotel Konepaja (030)|Helsinki City Museum → Cafe Regatta → Savotta / HAM Helsinki Art Museum → Ekberg Café|[75.0, 75.0]|398.90|161|0.667|0.607|
|5 (3)|025 + 079, 14:49 — 18:20|The Folks Hotel Konepaja (030)|Amos Rex → Cafe Engel / Kiasma Museum of Contemporary Art → Ekberg Café|[90.0, 90.0]|420.20|87|0.283|0.593|

Причины исключения по индексам — 0 dominated (4), 5 dominated (0), 7 dominated (1), 1 duplicate (6)

## helsinki_smoke_01-flash-single_agent-13

Различных пар билетов, условий жилья, последовательностей посещений, наборов питания и дневных длительностей посещений соответственно — 2, 1, 3, 2, 3.

- Событие 295. What daily visit-minute range is comfortable? Ответ [[0, 90], [0, 90]]. На доступных вариантах [0] → [0]. Баллы по порядку подачи [0.7143, 0.7143] → [0.7381, 0.7024].

- Событие 472. Which intercity mode do you prefer? Ответ null. На доступных вариантах [0, 2] → [0, 2]. Баллы по порядку подачи [0.7381, 0.7024, 0.7262] → [0.7381, 0.7024, 0.7262].

|№ (индекс)|Билеты и время в Хельсинки|Жильё|Посещения и питание 19-го / 20-го|Минуты посещений|€|Ходьба, мин|Q|U|
|---|---|---|---|---|---:|---:|---:|---:|
|1 (0)|099 + 072, 11:45 — 15:59|Hotel F6 (003)|Fazer Café Kluuvikatu → Helsinki City Museum → Torikorttelit — historic outdoor blocks → Savotta / Ekberg Café → Architecture & Design Museum — Korkeavuorenkatu → Oodi Central Library|[120.0, 120.0]|452.00|79|0.667|0.842|
|2 (2)|016 + 072, 10:39 — 15:59|Hotel F6 (003)|Fazer Café Kluuvikatu → Ateneum Art Museum → Torikorttelit — historic outdoor blocks → Savotta / Ekberg Café → Architecture & Design Museum — Korkeavuorenkatu → Oodi Food & Co — first floor → Oodi Central Library|[135.0, 120.0]|536.80|76|0.667|0.758|

Причины исключения по индексам — 1 dominated (0)

## helsinki_smoke_01-flash-mas-13

Различных пар билетов, условий жилья, последовательностей посещений, наборов питания и дневных длительностей посещений соответственно — 1, 1, 1, 1, 1.

Вопросов не было.

|№ (индекс)|Билеты и время в Хельсинки|Жильё|Посещения и питание 19-го / 20-го|Минуты посещений|€|Ходьба, мин|Q|U|
|---|---|---|---|---|---:|---:|---:|---:|
|1 (0)|097 + 075, 09:40 — 17:00|Radisson RED Helsinki (054)|Fazer Café Kluuvikatu → Helsinki City Museum → Oodi Food & Co — first floor → Ateneum Art Museum / Fazer Café Kluuvikatu → Amos Rex → Oodi Food & Co — first floor|[165.0, 60.0]|395.80|94|0.619|0.583|

Исключений нет.

## helsinki_smoke_01-flash-blackboard-13

Различных пар билетов, условий жилья, последовательностей посещений, наборов питания и дневных длительностей посещений соответственно — 1, 1, 2, 2, 2.

Вопросов не было.

|№ (индекс)|Билеты и время в Хельсинки|Жильё|Посещения и питание 19-го / 20-го|Минуты посещений|€|Ходьба, мин|Q|U|
|---|---|---|---|---|---:|---:|---:|---:|
|1 (0)|016 + 079, 10:39 — 18:20|Citybox Helsinki (133)|Fazer Café Kluuvikatu → Helsinki City Museum / Cafe Engel → Ateneum Art Museum → Oodi Food & Co — first floor|[75.0, 90.0]|342.80|104|0.667|0.643|

Причины исключения по индексам — 1 dominated (0)

## helsinki_smoke_01-flash-workflow-12

Различных пар билетов, условий жилья, последовательностей посещений, наборов питания и дневных длительностей посещений соответственно — 3, 4, 7, 8, 5.

- Событие 390. Is free cancellation a priority? Ответ false. На доступных вариантах [3, 1, 0] → [3, 1, 0]. Баллы по порядку подачи [0.6429, 0.6429, 0.6071, 0.6429] → [0.6429, 0.6429, 0.6071, 0.6429].

- Событие 396. What daily visit-minute range is comfortable? Ответ [[0, 90], [0, 90]]. На доступных вариантах [3, 1, 0] → [3, 1, 0]. Баллы по порядку подачи [0.6429, 0.6429, 0.6071, 0.6429] → [0.7143, 0.7143, 0.6786, 0.7143].

- Событие 402. Is included breakfast a priority? Ответ true. На доступных вариантах [3, 1, 0] → [1, 0, 3]. Баллы по порядку подачи [0.7143, 0.7143, 0.6786, 0.7143] → [0.7857, 0.7857, 0.6071, 0.6429].

|№ (индекс)|Билеты и время в Хельсинки|Жильё|Посещения и питание 19-го / 20-го|Минуты посещений|€|Ходьба, мин|Q|U|
|---|---|---|---|---|---:|---:|---:|---:|
|1 (1)|009 + 072, 08:59 — 15:59|Hotel F6 (003)|Helsinki City Museum → Ekberg Café → Savotta / Amos Rex → Fazer Café Kluuvikatu|[75.0, 90.0]|466.80|78|0.667|0.809|
|2 (0)|009 + 072, 08:59 — 15:59|Hotel F6 (003)|Ateneum Art Museum → Fazer Café Kluuvikatu → Savotta / Kiasma Museum of Contemporary Art → Fazer Café Kluuvikatu|[90.0, 90.0]|494.60|56|0.667|0.852|
|3 (7)|009 + 072, 08:59 — 15:59|Cozy Room Near Itäkeskus Metro (002)|Ateneum Art Museum → Ekberg Café / Kiasma Museum of Contemporary Art → Fazer Café Kluuvikatu|[90.0, 90.0]|303.40|53|0.667|0.856|
|4 (5)|009 + 072, 08:59 — 15:59|Hotel F6 (003)|Helsinki City Museum → Fazer Café Kluuvikatu → Kiasma Museum of Contemporary Art / Ateneum Art Museum → Fazer Café Kluuvikatu|[165.0, 90.0]|434.80|69|0.667|0.791|
|5 (4)|009 + 072, 08:59 — 15:59|Hotel F6 (003)|Oodi Food & Co — first floor → Amos Rex → Fazer Café Kluuvikatu / HAM Helsinki Art Museum → Ekberg Café|[90.0, 75.0]|473.00|72|0.667|0.784|
|6 (3)|025 + 072, 14:49 — 15:59|The Folks Hotel Konepaja (030)|Amos Rex → Cafe Engel / Helsinki City Museum → Ekberg Café|[90.0, 75.0]|333.80|116|0.667|0.643|
|7 (6)|009 + 079, 08:59 — 18:20|Cozy Room Near Itäkeskus Metro (002)|Helsinki City Museum → Oodi Food & Co — first floor / HAM Helsinki Art Museum → Cafe Regatta|[75.0, 75.0]|263.50|87|0.667|0.687|

Причины исключения по индексам — 2 dominated (3)

## helsinki_smoke_01-flash-single_agent-12

Различных пар билетов, условий жилья, последовательностей посещений, наборов питания и дневных длительностей посещений соответственно — 2, 4, 4, 2, 3.

Вопросов не было.

|№ (индекс)|Билеты и время в Хельсинки|Жильё|Посещения и питание 19-го / 20-го|Минуты посещений|€|Ходьба, мин|Q|U|
|---|---|---|---|---|---:|---:|---:|---:|
|1 (5)|009 + 079, 08:59 — 18:20|Citybox Helsinki (133)|Kiasma Museum of Contemporary Art → Fazer Café Kluuvikatu → Amos Rex → Oodi Central Library → Oodi Food & Co — first floor → KuuKuu / Cafe Engel → Old Market Hall → Helsinki City Museum → Ateneum Art Museum → Via Tribunali Centrum|[225.0, 210.0]|510.60|170|0.667|0.514|
|2 (6)|009 + 079, 08:59 — 18:20|Radisson RED Helsinki (054)|Kiasma Museum of Contemporary Art → Fazer Café Kluuvikatu → Amos Rex → Oodi Central Library → Oodi Food & Co — first floor → KuuKuu / Cafe Engel → Old Market Hall → Helsinki City Museum → Ateneum Art Museum → Via Tribunali Centrum|[225.0, 210.0]|541.60|125|0.667|0.484|
|3 (1)|009 + 079, 08:59 — 18:20|Citybox Helsinki (133)|Kiasma Museum of Contemporary Art → Fazer Café Kluuvikatu → Amos Rex → Old Market Hall → KuuKuu / Cafe Engel → Helsinki City Museum → Ateneum Art Museum → Via Tribunali Centrum|[225.0, 165.0]|484.60|175|0.667|0.550|
|4 (2)|009 + 072, 08:59 — 15:59|Radisson RED Helsinki (054)|Kiasma Museum of Contemporary Art → Fazer Café Kluuvikatu → Amos Rex → KuuKuu / Cafe Engel → Helsinki City Museum → Ateneum Art Museum → Via Tribunali Centrum|[180.0, 165.0]|499.60|109|0.684|0.465|
|5 (0)|009 + 079, 08:59 — 18:20|Citybox Helsinki (133)|Kiasma Museum of Contemporary Art → Fazer Café Kluuvikatu → Amos Rex → KuuKuu / Cafe Engel → Helsinki City Museum → Ateneum Art Museum → Via Tribunali Centrum|[180.0, 165.0]|484.60|155|0.667|0.479|

Причины исключения по индексам — 4 dominated (0), 7 dominated (1), 8 dominated (1), 3 duplicate (2)

## helsinki_smoke_01-flash-mas-12

Различных пар билетов, условий жилья, последовательностей посещений, наборов питания и дневных длительностей посещений соответственно — 2, 3, 3, 3, 2.

Вопросов не было.

|№ (индекс)|Билеты и время в Хельсинки|Жильё|Посещения и питание 19-го / 20-го|Минуты посещений|€|Ходьба, мин|Q|U|
|---|---|---|---|---|---:|---:|---:|---:|
|1 (0)|014 + 078, 09:59 — 18:00|Radisson RED Helsinki (054)|Fazer Café Kluuvikatu → Helsinki City Museum / Ateneum Art Museum → Fazer Café Kluuvikatu|[75.0, 90.0]|309.80|41|0.667|0.786|

Причины исключения по индексам — 1 dominated (0), 2 dominated (0)

## helsinki_smoke_01-flash-blackboard-12

Различных пар билетов, условий жилья, последовательностей посещений, наборов питания и дневных длительностей посещений соответственно — 1, 2, 1, 1, 1.

Вопросов не было.

|№ (индекс)|Билеты и время в Хельсинки|Жильё|Посещения и питание 19-го / 20-го|Минуты посещений|€|Ходьба, мин|Q|U|
|---|---|---|---|---|---:|---:|---:|---:|
|1 (0)|013 + 078, 09:39 — 18:00|Hotel F6 (003)|Helsinki City Museum → Fazer Café Kluuvikatu → Ateneum Art Museum → Oodi Food & Co — first floor / Fazer Café Kluuvikatu → Helsinki City Museum → Oodi Food & Co — first floor|[180.0, 90.0]|440.80|97|0.667|0.714|
|2 (1)|013 + 078, 09:39 — 18:00|Radisson RED Helsinki (054)|Helsinki City Museum → Fazer Café Kluuvikatu → Ateneum Art Museum → Oodi Food & Co — first floor / Fazer Café Kluuvikatu → Helsinki City Museum → Oodi Food & Co — first floor|[180.0, 90.0]|369.80|95|0.619|0.571|

Исключений нет.
