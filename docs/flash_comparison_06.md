# Тампере — Хельсинки — Тампере, 19–20 декабря 2026 года

Двое взрослых, потолок 600 €. DeepSeek Flash без reasoning. Серия 06, четыре параллельных запуска, всего $0,03269222. Независимая оценка без сети совпала во всех четырёх случаях.

Время местное, отображено до минуты. Суммы за двоих, номер учтён один раз. Цены питания оценочные. Строгого подтверждения бронирования нет. Наличие мест, столиков и доступность посещений предполагаются только в snapshot. Ссылки ведут к источникам каталога. Паузы показывают незаполненное время, включая время в гостинице.

|Архитектура|Подано / осталось|Вызовы|Секунды|USD|Результат|
|---|---:|---:|---:|---:|---|
|Blackboard MAS|1 / 1|27|45.2|0.00964332|resource_limit|
|Simple MAS|0 / 0|33|51.8|0.01032334|resource_limit|
|Single Agent|1 / 1|20|34.6|0.00798890|resource_limit|
|Fixed Workflow|3 / 1|9|35.9|0.00473666|snapshot_feasible|

## Blackboard MAS

Запуск `helsinki_smoke_01-flash-blackboard-06`. Вход 239519 токенов, выход 9903, reasoning 0. Уточнений 0.

**320.00 €** · Q 0.333 · нижняя граница персонализации 0.583.
Три музея, повтор кафе. Отдых начинается в 16:38 и заканчивается ночью. Долгое окно перед автобусом.

|Дата|Время|Событие|€|
|---|---|---|---:|
|19.12|09:30–11:45|[OB3 · Tampere Bus Station → Helsinki Kamppi Bus Station](<https://www.onnibus.com/>)|27.00|
|19.12|11:45–11:58|Пешком до Fazer Café Kluuvikatu · 1105 м|—|
|19.12|11:58–12:04|Без программы|—|
|19.12|12:04–12:49|[Питание · Fazer Café Kluuvikatu](<https://www.fazer.fi/fazer-cafe/kahvilat/karl-fazer-cafe/>)|17.60|
|19.12|12:49–12:55|Пешком до Helsinki City Museum · 573 м|—|
|19.12|12:55–13:01|Без программы|—|
|19.12|13:01–14:16|[Посещение · Helsinki City Museum](<https://www.helsinginkaupunginmuseo.fi/en/museum/helsinki-city-museum/>)|0.00|
|19.12|14:16–14:24|Пешком до Ateneum Art Museum · 756 м|—|
|19.12|14:24–14:30|Без программы|—|
|19.12|14:30–16:00|[Посещение · Ateneum Art Museum](<https://ateneum.fi/en/opening-hours-and-tickets/>)|46.00|
|19.12|16:00–16:17|Пешком до Citybox Helsinki · 1487 м|—|
|19.12|16:18–16:38|[Заселение · Citybox Helsinki](<https://www.booking.com/hotel/fi/citybox-helsinki.ru.html>) · Kolmas Linja 8 B, Kallio|122.00|
|19.12|16:38–02:38 (+1)|[Отдых · Citybox Helsinki](<https://www.booking.com/hotel/fi/citybox-helsinki.ru.html>)|—|
|20.12|02:38–02:57|Пешком до Fazer Café Kluuvikatu · 1592 м|—|
|20.12|02:57–10:00|Без программы|—|
|20.12|10:00–10:45|[Питание · Fazer Café Kluuvikatu](<https://www.fazer.fi/fazer-cafe/kahvilat/karl-fazer-cafe/>)|17.60|
|20.12|10:45–11:04|Пешком до Citybox Helsinki · 1592 м|—|
|20.12|11:05–11:20|[Выселение · Citybox Helsinki](<https://www.booking.com/hotel/fi/citybox-helsinki.ru.html>)|—|
|20.12|11:20–11:42|Пешком до Amos Rex · 1896 м|—|
|20.12|11:42–11:48|Без программы|—|
|20.12|11:48–13:18|[Посещение · Amos Rex](<https://amosrex.fi/en/visit-us/>)|44.00|
|20.12|13:18–13:24|Пешком до Oodi Food & Co — first floor · 530 м|—|
|20.12|13:24–13:30|Без программы|—|
|20.12|13:30–14:00|[Питание · Oodi Food & Co — first floor](<https://www.compass-group.fi/en/ravintolat-ja-ruokalistat/food--co/kaupungit/helsinki/oodi/>)|26.00|
|20.12|14:00–14:10|Пешком до Helsinki Kamppi Bus Station · 858 м|—|
|20.12|14:10–18:15|Без программы|—|
|20.12|18:15–18:35|[Запас перед отправлением · Helsinki Kamppi Bus Station](<https://www.openstreetmap.org/node/256276576>)|—|
|20.12|18:35–20:50|[OB3 · Helsinki Kamppi Bus Station → Tampere Bus Station](<https://www.onnibus.com/>)|19.80|

Пешком 19 декабря 46.9 мин, 20 декабря 77.7 мин.

## Simple MAS

Запуск `helsinki_smoke_01-flash-mas-06`. Вход 245572 токенов, выход 11067, reasoning 0. Уточнений 0.

Плана нет. Четыре поручения превысили старый предел в 800 символов. Из семи расчётов три остановились на сдаче багажа без получения, три на выборе ужина и один на выборе завтрака вне указанных типов питания. Резерв следующего вызова превысил остаток входного лимита. После запуска все десять поручений прошли обновлённую проверку формата офлайн. Это не подтверждает выполнимость черновика.

## Single Agent

Запуск `helsinki_smoke_01-flash-single_agent-06`. Вход 243768 токенов, выход 6565, reasoning 0. Уточнений 1.

**410.80 €** · Q 0.333 · нижняя граница персонализации 0.643.
Разнообразное питание и архитектура. Очень много ходьбы, отдых заканчивается в 03:12.

|Дата|Время|Событие|€|
|---|---|---|---:|
|19.12|07:04–08:59|[InterCity 164 · Tampere Railway Station → Helsinki Central Railway Station](<https://www.vr.fi/en>)|43.80|
|19.12|08:59–09:05|Пешком до Fazer Café Kluuvikatu · 576 м|—|
|19.12|09:05–09:11|Без программы|—|
|19.12|09:11–09:56|[Питание · Fazer Café Kluuvikatu](<https://www.fazer.fi/fazer-cafe/kahvilat/karl-fazer-cafe/>)|17.60|
|19.12|09:56–10:04|Пешком до Architecture & Design Museum — Korkeavuorenkatu · 680 м|—|
|19.12|10:04–11:00|Без программы|—|
|19.12|11:00–12:15|[Посещение · Architecture & Design Museum — Korkeavuorenkatu](<https://admuseo.fi/en/visit-us/>)|46.00|
|19.12|12:15–12:27|Пешком до Helsinki City Museum · 1093 м|—|
|19.12|12:27–12:33|Без программы|—|
|19.12|12:33–13:48|[Посещение · Helsinki City Museum](<https://www.helsinginkaupunginmuseo.fi/en/museum/helsinki-city-museum/>)|0.00|
|19.12|13:48–13:50|Пешком до Torikorttelit — historic outdoor blocks · 191 м|—|
|19.12|13:50–13:56|Без программы|—|
|19.12|13:56–14:41|[Посещение · Torikorttelit — historic outdoor blocks](<https://torikorttelit.fi/en/contact-information/>)|0.00|
|19.12|14:41–15:17|Пешком до The Folks Hotel Konepaja · 3036 м|—|
|19.12|15:18–15:38|[Заселение · The Folks Hotel Konepaja](<https://www.booking.com/hotel/fi/the-folks-konepaja.ru.html>) · Aleksis Kiven katu 23|140.00|
|19.12|15:38–16:14|Пешком до Savotta · 3041 м|—|
|19.12|16:14–16:20|Без программы|—|
|19.12|16:20–17:35|[Питание · Savotta](<https://ravintolasavotta.fi/en/info/>)|59.80|
|19.12|17:35–18:11|Пешком до The Folks Hotel Konepaja · 3041 м|—|
|19.12|18:12–03:12 (+1)|[Отдых · The Folks Hotel Konepaja](<https://www.booking.com/hotel/fi/the-folks-konepaja.ru.html>)|—|
|20.12|03:12–03:56|Пешком до Ekberg Café · 3749 м|—|
|20.12|03:56–09:00|Без программы|—|
|20.12|09:00–09:45|[Питание · Ekberg Café](<https://www.ekberg.fi/en/cafe>)|37.80|
|20.12|09:45–10:29|Пешком до The Folks Hotel Konepaja · 3749 м|—|
|20.12|10:30–10:50|[Выселение · The Folks Hotel Konepaja](<https://www.booking.com/hotel/fi/the-folks-konepaja.ru.html>)|—|
|20.12|10:50–11:24|Пешком до Oodi Central Library · 2891 м|—|
|20.12|11:24–11:30|Без программы|—|
|20.12|11:30–12:15|[Посещение · Oodi Central Library](<https://oodihelsinki.fi/en/arrival/>)|0.00|
|20.12|12:15–12:16|Пешком до Oodi Food & Co — first floor · 137 м|—|
|20.12|12:16–12:22|Без программы|—|
|20.12|12:22–12:52|[Питание · Oodi Food & Co — first floor](<https://www.compass-group.fi/en/ravintolat-ja-ruokalistat/food--co/kaupungit/helsinki/oodi/>)|26.00|
|20.12|12:52–12:58|Пешком до Helsinki Central Railway Station · 555 м|—|
|20.12|12:58–15:39|Без программы|—|
|20.12|15:39–15:59|[Запас перед отправлением · Helsinki Central Railway Station](<https://www.openstreetmap.org/node/315279616>)|—|
|20.12|15:59–17:53|[InterCity 147 → · Helsinki Central Railway Station → Tampere Railway Station](<https://www.vr.fi/en>)|39.80|

Пешком 19 декабря 140.7 мин, 20 декабря 131.9 мин.

## Fixed Workflow

Запуск `helsinki_smoke_01-flash-workflow-06`. Вход 57442 токенов, выход 7191, reasoning 0. Уточнений 0.

**405.00 €** · Q 0.667 · нижняя граница персонализации 0.607.
Полноценная ночь, но нет запланированного ужина и субботний вечер пуст.

|Дата|Время|Событие|€|
|---|---|---|---:|
|19.12|07:04–08:59|[InterCity 164 · Tampere Railway Station → Helsinki Central Railway Station](<https://www.vr.fi/en>)|43.80|
|19.12|08:59–09:01|Пешком до Ateneum Art Museum · 196 м|—|
|19.12|09:01–10:00|Без программы|—|
|19.12|10:00–11:30|[Посещение · Ateneum Art Museum](<https://ateneum.fi/en/opening-hours-and-tickets/>)|46.00|
|19.12|11:30–11:40|Пешком до Ekberg Café · 853 м|—|
|19.12|11:40–11:46|Без программы|—|
|19.12|11:46–12:31|[Питание · Ekberg Café](<https://www.ekberg.fi/en/cafe>)|37.80|
|19.12|12:31–12:43|Пешком до Torikorttelit — historic outdoor blocks · 1010 м|—|
|19.12|12:43–12:49|Без программы|—|
|19.12|12:49–13:34|[Посещение · Torikorttelit — historic outdoor blocks](<https://torikorttelit.fi/en/contact-information/>)|0.00|
|19.12|13:34–14:10|Пешком до The Folks Hotel Konepaja · 3036 м|—|
|19.12|14:10–15:00|Без программы|—|
|19.12|15:00–15:20|[Заселение · The Folks Hotel Konepaja](<https://www.booking.com/hotel/fi/the-folks-konepaja.ru.html>) · Aleksis Kiven katu 23|140.00|
|19.12|15:20–23:00|Без программы|—|
|19.12|23:00–07:00 (+1)|[Отдых · The Folks Hotel Konepaja](<https://www.booking.com/hotel/fi/the-folks-konepaja.ru.html>)|—|
|20.12|07:00–09:50|Без программы|—|
|20.12|09:50–10:10|[Выселение · The Folks Hotel Konepaja](<https://www.booking.com/hotel/fi/the-folks-konepaja.ru.html>)|—|
|20.12|10:10–10:54|Пешком до Architecture & Design Museum — Korkeavuorenkatu · 3687 м|—|
|20.12|10:54–11:00|Без программы|—|
|20.12|11:00–12:15|[Посещение · Architecture & Design Museum — Korkeavuorenkatu](<https://admuseo.fi/en/visit-us/>)|46.00|
|20.12|12:15–12:27|Пешком до Helsinki City Museum · 1093 м|—|
|20.12|12:27–12:33|Без программы|—|
|20.12|12:33–13:48|[Посещение · Helsinki City Museum](<https://www.helsinginkaupunginmuseo.fi/en/museum/helsinki-city-museum/>)|0.00|
|20.12|13:48–13:49|Пешком до Cafe Engel · 149 м|—|
|20.12|13:49–13:55|Без программы|—|
|20.12|13:55–14:40|[Питание · Cafe Engel](<https://www.cafeengel.fi/>)|35.60|
|20.12|14:40–14:54|Пешком до Oodi Central Library · 1182 м|—|
|20.12|14:54–15:00|Без программы|—|
|20.12|15:00–15:45|[Посещение · Oodi Central Library](<https://oodihelsinki.fi/en/arrival/>)|0.00|
|20.12|15:45–15:49|Пешком до Helsinki Central Railway Station · 417 м|—|
|20.12|15:49–18:00|Без программы|—|
|20.12|18:00–18:20|[Запас перед отправлением · Helsinki Central Railway Station](<https://www.openstreetmap.org/node/315279616>)|—|
|20.12|18:20–19:58|[InterCity 29 · Helsinki Central Railway Station → Tampere Railway Station](<https://www.vr.fi/en>)|55.80|

Пешком 19 декабря 61.5 мин, 20 декабря 78.4 мин.
