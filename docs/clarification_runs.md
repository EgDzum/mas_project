# Уточнения и адаптация путешествий

Контрольные запуски на одном сценарии. 16 — общий старт, 17 — адресные исправления MAS, 18 — проверка явных отклонений от целей, 19–20 — темп в черновике Single Agent, 21 — передача раскрытых предпочтений по жилью в Simple MAS. Это последовательные итерации, сравнивать их как единый benchmark нельзя. [Парето-отбор](pareto_trips_v1.md) сохранён. Основы различаются парой рейсов, условиями жилья или множеством посещений по дням. Фронт учитывается до дедупликации. U — нижняя граница персонализации, вычисленная после завершения.

|Серия|Архитектура|Поданы|Выполнимы|Основы|Фронт|Выданы|Вопросы|Success@10|Остановка|Вызовы|Секунды|USD|
|---|---|---:|---:|---:|---:|---:|---:|---|---|---:|---:|---:|
|21|mas|5|5|4|1|1|3|True|llm_attempts|40|59.1|0.01301216|
|20|single_agent|4|4|4|4|4|3|True|token_reservation|35|54.0|0.01240508|
|19|single_agent|2|2|2|1|1|3|False|tools|31|39.3|0.01005738|
|18|single_agent|1|1|1|1|1|0|False|tools|36|44.8|0.01216156|
|18|mas|3|3|3|1|1|3|False|llm_attempts|40|58.9|0.01221212|
|17|mas|2|2|2|1|1|3|False|llm_attempts|40|59.1|0.01267976|
|17|blackboard|4|4|4|3|3|0|False|token_reservation|34|67.0|0.01531346|
|16|workflow|7|7|5|1|1|3|True|snapshot_feasible|11|43.5|0.00614106|
|16|single_agent|7|7|6|2|2|3|False|finish_search|27|41.4|0.01002484|
|16|mas|0|0|0|0|0|0|False|llm_attempts|40|56.8|0.01146168|
|16|blackboard|0|0|0|0|0|0|False|board_quiescent|24|32.5|0.00697328|

Итого $0.12244238. Независимый replay без сети совпал во всех перечисленных прогонах. Локальные журналы находятся в `runs/helsinki-openrouter/<имя прогона>/full`. Стоимость в таблицах путешествий дана на двоих. Время в Хельсинки от прибытия 19-го до отправления 20-го. Номера билетов и номеров проживания сокращены до последних трёх цифр. Ответ null означает отсутствие сведений. Влияние вопросов рассчитывается повторным отбором на том же составе проверенных вариантов до и после ответа.

## helsinki_smoke_01-flash-mas-21

Различных пар билетов, условий жилья, последовательностей посещений, наборов питания и дневных длительностей посещений соответственно — 1, 1, 4, 3, 3.

Вне выдачи дополнительно доступны 4 проверенных поездок. Индексы в candidates.json — [0, 1, 3, 4].

- Вызов 12 из 40. Событие 167. Is included breakfast a priority? Ответ true. Вопрос задан до первой проверенной поездки.

- Вызов 28 из 40. Событие 371. What are your comfortable and undesirable total walking minutes? Ответ [45, 90]. На доступных вариантах [0] → [0]. Баллы по порядку подачи [0.7857] → [0.7143].

- Вызов 29 из 40. Событие 379. What daily visit-minute range is comfortable? Ответ [[0, 90], [0, 90]]. На доступных вариантах [0] → [0]. Баллы по порядку подачи [0.7143] → [0.7262].

|№ (индекс)|Билеты и время в Хельсинки|Жильё|Посещения и питание 19-го / 20-го|Минуты посещений|€|Ходьба, мин|Q|U|
|---|---|---|---|---|---:|---:|---:|---:|
|1 (2)|009 + 072, 08:59 — 15:59|Hotel F6 (003)|Torikorttelit — historic outdoor blocks → Fazer Café Kluuvikatu → Helsinki City Museum → Cafe Regatta → Old Market Hall / Ekberg Café → Oodi Central Library → Oodi Food & Co — first floor|[150.0, 60.0]|402.30|169|0.667|0.810|

Причины исключения по индексам — 0 dominated (2), 1 dominated (2), 3 dominated (2), 4 dominated (2)

## helsinki_smoke_01-flash-single_agent-20

Различных пар билетов, условий жилья, последовательностей посещений, наборов питания и дневных длительностей посещений соответственно — 1, 2, 2, 1, 2.

Вне выдачи дополнительно доступны 0 проверенных поездок. Индексы в candidates.json — [].

- Вызов 9 из 35. Событие 121. What daily visit-minute range is comfortable? Ответ [[0, 90], [0, 90]]. Вопрос задан до первой проверенной поездки.

- Вызов 17 из 35. Событие 252. What are your comfortable and undesirable total walking minutes? Ответ [45, 90]. На доступных вариантах [0] → [0]. Баллы по порядку подачи [0.6857] → [0.6143].

- Вызов 18 из 35. Событие 259. What trip cost is comfortable in minor currency units? Ответ 45000. На доступных вариантах [0] → [0]. Баллы по порядку подачи [0.6143] → [0.6857].

|№ (индекс)|Билеты и время в Хельсинки|Жильё|Посещения и питание 19-го / 20-го|Минуты посещений|€|Ходьба, мин|Q|U|
|---|---|---|---|---|---:|---:|---:|---:|
|1 (3)|017 + 118, 10:59 — 16:45|The Folks Hotel Konepaja (030)|Fazer Café Kluuvikatu → Helsinki City Museum → KuuKuu / Ekberg Café → Ateneum Art Museum → Villa Hakasalmi → Fazer Café Kluuvikatu|[75.0, 135.0]|445.00|226|0.667|0.653|
|2 (2)|017 + 118, 10:59 — 16:45|Hotel F6 (003)|Fazer Café Kluuvikatu → Helsinki City Museum → KuuKuu / Ekberg Café → Ateneum Art Museum → Villa Hakasalmi → Fazer Café Kluuvikatu|[75.0, 135.0]|504.60|136|0.667|0.769|
|3 (1)|017 + 118, 10:59 — 16:45|Hotel F6 (003)|Fazer Café Kluuvikatu → Helsinki City Museum → KuuKuu / Ekberg Café → Ateneum Art Museum → Fazer Café Kluuvikatu|[75.0, 75.0]|470.60|114|0.667|0.766|
|4 (0)|017 + 118, 10:59 — 16:45|The Folks Hotel Konepaja (030)|Fazer Café Kluuvikatu → Helsinki City Museum → KuuKuu / Ekberg Café → Ateneum Art Museum → Fazer Café Kluuvikatu|[75.0, 75.0]|411.00|204|0.667|0.614|

Исключений нет.

## helsinki_smoke_01-flash-single_agent-19

Различных пар билетов, условий жилья, последовательностей посещений, наборов питания и дневных длительностей посещений соответственно — 1, 1, 2, 1, 2.

Вне выдачи дополнительно доступны 1 проверенных поездок. Индексы в candidates.json — [1].

- Вызов 14 из 31. Событие 276. What daily visit-minute range is comfortable? Ответ [[0, 90], [0, 90]]. Вопрос задан до первой проверенной поездки.

- Вызов 27 из 31. Событие 448. What trip cost is comfortable in minor currency units? Ответ 45000. На доступных вариантах [0] → [0]. Баллы по порядку подачи [0.7381] → [0.8095].

- Вызов 28 из 31. Событие 455. What are your comfortable and undesirable total walking minutes? Ответ [45, 90]. На доступных вариантах [0] → [0]. Баллы по порядку подачи [0.8095] → [0.7381].

|№ (индекс)|Билеты и время в Хельсинки|Жильё|Посещения и питание 19-го / 20-го|Минуты посещений|€|Ходьба, мин|Q|U|
|---|---|---|---|---|---:|---:|---:|---:|
|1 (0)|099 + 118, 11:45 — 16:45|Radisson RED Helsinki (054)|Old Market Hall → Ekberg Café → Architecture & Design Museum — Korkeavuorenkatu → Savotta / Fazer Café Kluuvikatu → Oodi Central Library → Oodi Food & Co — first floor|[150.0, 45.0]|387.00|117|0.667|0.667|

Причины исключения по индексам — 1 dominated (0)

## helsinki_smoke_01-flash-single_agent-18

Различных пар билетов, условий жилья, последовательностей посещений, наборов питания и дневных длительностей посещений соответственно — 1, 1, 1, 1, 1.

Вне выдачи дополнительно доступны 0 проверенных поездок. Индексы в candidates.json — [].

Вопросов не было.

|№ (индекс)|Билеты и время в Хельсинки|Жильё|Посещения и питание 19-го / 20-го|Минуты посещений|€|Ходьба, мин|Q|U|
|---|---|---|---|---|---:|---:|---:|---:|
|1 (0)|009 + 072, 08:59 — 15:59|The Folks Hotel Konepaja (030)|Ekberg Café → Helsinki City Museum → Torikorttelit — historic outdoor blocks → KuuKuu / Fazer Café Kluuvikatu → Oodi Central Library → Architecture & Design Museum — Korkeavuorenkatu|[120.0, 120.0]|377.20|212|0.667|0.641|

Исключений нет.

## helsinki_smoke_01-flash-mas-18

Различных пар билетов, условий жилья, последовательностей посещений, наборов питания и дневных длительностей посещений соответственно — 1, 2, 2, 2, 2.

Вне выдачи дополнительно доступны 2 проверенных поездок. Индексы в candidates.json — [1, 2].

- Вызов 12 из 40. Событие 151. Is included breakfast a priority? Ответ true. Вопрос задан до первой проверенной поездки.

- Вызов 22 из 40. Событие 295. What trip cost is comfortable in minor currency units? Ответ 45000. На доступных вариантах [0] → [0]. Баллы по порядку подачи [0.5714] → [0.6429].

- Вызов 23 из 40. Событие 303. What are your comfortable and undesirable total walking minutes? Ответ [45, 90]. На доступных вариантах [0] → [0]. Баллы по порядку подачи [0.6429] → [0.5714].

|№ (индекс)|Билеты и время в Хельсинки|Жильё|Посещения и питание 19-го / 20-го|Минуты посещений|€|Ходьба, мин|Q|U|
|---|---|---|---|---|---:|---:|---:|---:|
|1 (0)|098 + 118, 11:15 — 16:45|Radisson RED Helsinki (054)|Helsinki City Museum → Fazer Café Kluuvikatu → Kiasma Museum of Contemporary Art / Fazer Café Kluuvikatu → Amos Rex → Oodi Food & Co — first floor → Helsinki City Museum|[165.0, 150.0]|347.80|103|0.667|0.536|

Причины исключения по индексам — 1 dominated (0), 2 dominated (0)

## helsinki_smoke_01-flash-mas-17

Различных пар билетов, условий жилья, последовательностей посещений, наборов питания и дневных длительностей посещений соответственно — 1, 1, 2, 2, 2.

Вне выдачи дополнительно доступны 1 проверенных поездок. Индексы в candidates.json — [1].

- Вызов 12 из 40. Событие 161. Is included breakfast a priority? Ответ true. Вопрос задан до первой проверенной поездки.

- Вызов 22 из 40. Событие 314. What trip cost is comfortable in minor currency units? Ответ 45000. На доступных вариантах [0] → [0]. Баллы по порядку подачи [0.7143] → [0.7415].

- Вызов 23 из 40. Событие 322. What daily visit-minute range is comfortable? Ответ [[0, 90], [0, 90]]. На доступных вариантах [0] → [0]. Баллы по порядку подачи [0.7415] → [0.7534].

|№ (индекс)|Билеты и время в Хельсинки|Жильё|Посещения и питание 19-го / 20-го|Минуты посещений|€|Ходьба, мин|Q|U|
|---|---|---|---|---|---:|---:|---:|---:|
|1 (0)|014 + 080, 09:59 — 19:00|Hotel F6 (003)|Fazer Café Kluuvikatu → Helsinki City Museum → Ateneum Art Museum → Ekberg Café / Ekberg Café → Amos Rex → Fazer Café Kluuvikatu|[165.0, 90.0]|496.40|90|0.667|0.682|

Причины исключения по индексам — 1 dominated (0)

## helsinki_smoke_01-flash-blackboard-17

Различных пар билетов, условий жилья, последовательностей посещений, наборов питания и дневных длительностей посещений соответственно — 4, 2, 2, 1, 1.

Вне выдачи дополнительно доступны 1 проверенных поездок. Индексы в candidates.json — [1].

Вопросов не было.

|№ (индекс)|Билеты и время в Хельсинки|Жильё|Посещения и питание 19-го / 20-го|Минуты посещений|€|Ходьба, мин|Q|U|
|---|---|---|---|---|---:|---:|---:|---:|
|1 (2)|022 + 120, 12:59 — 18:35|Radisson RED Helsinki (054)|Torikorttelit — historic outdoor blocks → Oodi Food & Co — first floor → Amos Rex → Oodi Central Library → Fazer Café Kluuvikatu / Helsinki City Museum → Ekberg Café → Helsinki Winter Garden → Architecture & Design Museum — Korkeavuorenkatu → Fazer Café Kluuvikatu|[180.0, 195.0]|407.60|175|0.884|0.536|
|2 (3)|099 + 120, 11:45 — 18:35|Citybox Helsinki (133)|Torikorttelit — historic outdoor blocks → Oodi Food & Co — first floor → Amos Rex → Oodi Central Library → Fazer Café Kluuvikatu / Helsinki City Museum → Ekberg Café → Helsinki Winter Garden → Architecture & Design Museum — Korkeavuorenkatu → Fazer Café Kluuvikatu|[180.0, 195.0]|357.80|227|0.884|0.536|
|3 (0)|016 + 120, 10:39 — 18:35|Citybox Helsinki (133)|Oodi Central Library → Oodi Food & Co — first floor → Amos Rex → Torikorttelit — historic outdoor blocks → Fazer Café Kluuvikatu / Ekberg Café → Helsinki City Museum → Helsinki Winter Garden → Architecture & Design Museum — Korkeavuorenkatu → Fazer Café Kluuvikatu|[180.0, 195.0]|370.60|219|0.667|0.536|

Причины исключения по индексам — 1 dominated (2)

## helsinki_smoke_01-flash-workflow-16

Различных пар билетов, условий жилья, последовательностей посещений, наборов питания и дневных длительностей посещений соответственно — 3, 2, 5, 7, 5.

Вне выдачи дополнительно доступны 6 проверенных поездок. Индексы в candidates.json — [0, 2, 3, 4, 5, 6].

- Вызов 10 из 11. Событие 420. What are your comfortable and undesirable total walking minutes? Ответ [45, 90]. На доступных вариантах [1, 0] → [1, 0]. Баллы по порядку подачи [0.6429, 0.6429, 0.6429, 0.6429] → [0.5714, 0.7143, 0.6922, 0.713].

- Вызов 10 из 11. Событие 426. What trip cost is comfortable in minor currency units? Ответ 45000. На доступных вариантах [1, 0] → [1]. Баллы по порядку подачи [0.5714, 0.7143, 0.6922, 0.713] → [0.6429, 0.7857, 0.7263, 0.7512].

- Вызов 10 из 11. Событие 432. What daily visit-minute range is comfortable? Ответ [[0, 90], [0, 90]]. На доступных вариантах [1] → [1]. Баллы по порядку подачи [0.6429, 0.7857, 0.7263, 0.7512] → [0.7143, 0.8571, 0.7977, 0.8227].

|№ (индекс)|Билеты и время в Хельсинки|Жильё|Посещения и питание 19-го / 20-го|Минуты посещений|€|Ходьба, мин|Q|U|
|---|---|---|---|---|---:|---:|---:|---:|
|1 (1)|009 + 079, 08:59 — 18:20|Hotel F6 (003)|Helsinki City Museum → Fazer Café Kluuvikatu / Fazer Café Kluuvikatu → Ateneum Art Museum|[90.0, 75.0]|404.80|34|0.667|0.929|

Причины исключения по индексам — 0 dominated (1), 2 dominated (1), 3 dominated (1), 4 dominated (1), 5 dominated (0), 6 dominated (1)

## helsinki_smoke_01-flash-single_agent-16

Различных пар билетов, условий жилья, последовательностей посещений, наборов питания и дневных длительностей посещений соответственно — 3, 3, 2, 2, 1.

Вне выдачи дополнительно доступны 5 проверенных поездок. Индексы в candidates.json — [0, 1, 2, 3, 6].

- Вызов 9 из 27. Событие 138. What trip cost is comfortable in minor currency units? Ответ 45000. На доступных вариантах [0] → [0]. Баллы по порядку подачи [0.6286] → [0.7].

- Вызов 10 из 27. Событие 145. What daily visit-minute range is comfortable? Ответ [[0, 90], [0, 90]]. На доступных вариантах [0] → [0]. Баллы по порядку подачи [0.7] → [0.6524].

- Вызов 11 из 27. Событие 152. What are your comfortable and undesirable total walking minutes? Ответ [45, 90]. На доступных вариантах [0] → [0]. Баллы по порядку подачи [0.6524] → [0.581].

|№ (индекс)|Билеты и время в Хельсинки|Жильё|Посещения и питание 19-го / 20-го|Минуты посещений|€|Ходьба, мин|Q|U|
|---|---|---|---|---|---:|---:|---:|---:|
|1 (5)|099 + 117, 11:45 — 16:30|Radisson RED Helsinki (054)|Helsinki City Museum → Fazer Café Kluuvikatu → Ateneum Art Museum → Cafe Engel / Ekberg Café → Kiasma Museum of Contemporary Art → Oodi Food & Co — first floor → HAM Helsinki Art Museum|[165.0, 165.0]|452.00|90|0.667|0.522|
|2 (4)|099 + 117, 11:45 — 16:30|Citybox Helsinki (133)|Helsinki City Museum → Fazer Café Kluuvikatu → Ateneum Art Museum → Cafe Engel / Ekberg Café → Kiasma Museum of Contemporary Art → Oodi Food & Co — first floor → HAM Helsinki Art Museum|[165.0, 165.0]|433.20|104|0.667|0.510|

Причины исключения по индексам — 0 dominated (4), 1 dominated (4), 2 dominated (5), 3 dominated (4), 6 dominated (4)

## helsinki_smoke_01-flash-mas-16

Различных пар билетов, условий жилья, последовательностей посещений, наборов питания и дневных длительностей посещений соответственно — 0, 0, 0, 0, 0.

Вне выдачи дополнительно доступны 0 проверенных поездок. Индексы в candidates.json — [].

Вопросов не было.

## helsinki_smoke_01-flash-blackboard-16

Различных пар билетов, условий жилья, последовательностей посещений, наборов питания и дневных длительностей посещений соответственно — 0, 0, 0, 0, 0.

Вне выдачи дополнительно доступны 0 проверенных поездок. Индексы в candidates.json — [].

Вопросов не было.
