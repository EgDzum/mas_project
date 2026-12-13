# Тампере — Хельсинки — Тампере · 19–20 декабря 2026 года

Двое взрослых, до 600 € на поездку. Серия 08, четыре одновременных запуска DeepSeek Flash без reasoning. Стоимость всей серии $0,02916320. Результаты всех четырёх запусков совпали с независимой оценкой без сети. [Описание Q2](quality_q2.md).

|Архитектура|Подано / осталось|Вызовы|Секунды|USD|Остановка|
|---|---:|---:|---:|---:|---|
|Blackboard MAS|0 / 0|23|40.6|0.00849276|Резерв токенов следующего вызова|
|Simple MAS|1 / 1|32|43.6|0.00791194|Выполнимо в snapshot|
|Single Agent|0 / 0|22|30.4|0.00827894|Резерв токенов следующего вызова|
|Fixed Workflow|6 / 2|10|34.9|0.00447956|Выполнимо в snapshot|

Обе остановки по резерву связаны с лимитом 250 000 входных токенов. У всех трёх вариантов Q2 = 0,667. При L свыше часа компонент ожидания уже равен нулю, поэтому дальнейший рост пауз не виден в итоговом балле.

Все три маршрута прошли проверку snapshot. Ни один не подтверждён для реального бронирования. Местное время, округление отметок вниз до минуты. Цены за двоих, номер учтён при заселении. Еда оценочная. Наличие мест, столиков и доступность посещений остаются допущениями. Ужин отдельно не запланирован и не включён в суммы. Промежутки с неизвестной целью не считаются запланированным досугом. Точные route_id и секунды сохранены в result.json каждого запуска.

## Blackboard MAS

Запуск `helsinki_smoke_01-flash-blackboard-08`. Вход 237918 токенов, выход 7648, reasoning 0. Уточнений 0.

Первая подборка уже стоила 605,70 € при бюджете 600 €. В последующих попытках прибытие выходило за допустимое окно как минимум на 5 мин 24 с. До верификации дело не дошло.

## Simple MAS

Запуск `helsinki_smoke_01-flash-mas-08`. Вход 202678 токенов, выход 7919, reasoning 0. Уточнений 0.

Один вариант прошёл верификацию специалистом. Ещё один остался черновиком.

### Вариант 1 · 377.80 €

Q2 0.667 · нижняя граница персонализации 0.627 · показатель ожидания L 437 мин.

|Дата|Время|Событие|€|
|---|---|---|---:|
|19.12|07:04–08:59|[InterCity 164 · Tampere Railway Station → Helsinki Central Railway Station](<https://www.vr.fi/en>)|43.80|
|19.12|08:59–09:09|Пешком до Helsinki City Museum · 914 м|—|
|19.12|09:09–11:00|Без программы · Helsinki City Museum|—|
|19.12|11:00–12:15|[Посещение · Helsinki City Museum](<https://www.helsinginkaupunginmuseo.fi/en/museum/helsinki-city-museum/>)|0.00|
|19.12|12:15–12:21|Пешком до Fazer Café Kluuvikatu · 573 м|—|
|19.12|12:21–12:27|Без программы · Fazer Café Kluuvikatu|—|
|19.12|12:27–13:12|[Питание · Fazer Café Kluuvikatu](<https://www.fazer.fi/fazer-cafe/kahvilat/karl-fazer-cafe/>)|17.60|
|19.12|13:12–13:16|Пешком до Ateneum Art Museum · 418 м|—|
|19.12|13:16–13:22|Без программы · Ateneum Art Museum|—|
|19.12|13:22–14:52|[Посещение · Ateneum Art Museum](<https://ateneum.fi/en/opening-hours-and-tickets/>)|46.00|
|19.12|14:52–14:57|Пешком до Radisson RED Helsinki · 462 м|—|
|19.12|14:57–15:00|Без программы · Radisson RED Helsinki|—|
|19.12|15:00–15:20|[Заселение · Radisson RED Helsinki](<https://www.booking.com/hotel/fi/radisson-red-helsinki.ru.html>) · VUORIKATU 24, Kluuvi|153.00|
|19.12|15:20–23:00|Время в доступном номере|—|
|19.12|23:00–07:00 (+1)|[Отдых · Radisson RED Helsinki](<https://www.booking.com/hotel/fi/radisson-red-helsinki.ru.html>)|—|
|20.12|07:00–10:29|Время в доступном номере|—|
|20.12|10:29–10:44|[Выселение · Radisson RED Helsinki](<https://www.booking.com/hotel/fi/radisson-red-helsinki.ru.html>)|—|
|20.12|10:44–10:54|Пешком до Amos Rex · 820 м|—|
|20.12|10:54–11:00|Без программы · Amos Rex|—|
|20.12|11:00–12:30|[Посещение · Amos Rex](<https://amosrex.fi/en/visit-us/>)|44.00|
|20.12|12:30–12:36|Пешком до Oodi Food & Co — first floor · 530 м|—|
|20.12|12:36–12:42|Без программы · Oodi Food & Co — first floor|—|
|20.12|12:42–13:12|[Питание · Oodi Food & Co — first floor](<https://www.compass-group.fi/en/ravintolat-ja-ruokalistat/food--co/kaupungit/helsinki/oodi/>)|26.00|
|20.12|13:12–13:25|Пешком до Fazer Café Kluuvikatu · 1132 м|—|
|20.12|13:25–13:31|Без программы · Fazer Café Kluuvikatu|—|
|20.12|13:31–14:16|[Питание · Fazer Café Kluuvikatu](<https://www.fazer.fi/fazer-cafe/kahvilat/karl-fazer-cafe/>)|17.60|
|20.12|14:16–21:28|Без программы · Fazer Café Kluuvikatu|—|
|20.12|21:28–21:34|Пешком до Helsinki Central Railway Station · 576 м|—|
|20.12|21:34–21:40|Без программы · Helsinki Central Railway Station|—|
|20.12|21:40–22:00|[Запас перед отправлением · Helsinki Central Railway Station](<https://www.openstreetmap.org/node/315279616>)|—|
|20.12|22:00–23:53|[InterCity 187 · Helsinki Central Railway Station → Tampere Railway Station](<https://www.vr.fi/en>)|29.80|

Пешком 19 декабря 28.3 мин, 20 декабря 36.8 мин.

## Single Agent

Запуск `helsinki_smoke_01-flash-single_agent-08`. Вход 237194 токенов, выход 7641, reasoning 0. Уточнений 0.

Повтор Helsinki City Museum в программе, проблемы с временем, бюджетом и порядком операций с багажом. До запросов Valhalla дело не дошло.

## Fixed Workflow

Запуск `helsinki_smoke_01-flash-workflow-08`. Вход 62526 токенов, выход 6476, reasoning 0. Уточнений 2.

Два уточнения. Гибкость отмены не приоритетна, комфортная суммарная длительность посещений без еды до 90 минут в день. Второй вариант лучше соответствует профилю, но в исходном отборе он второй.

### Вариант 1 · 411.30 €

Q2 0.667 · нижняя граница персонализации 0.786 · показатель ожидания L 382 мин.

|Дата|Время|Событие|€|
|---|---|---|---:|
|19.12|12:35–14:49|[Commuter train R · Tampere Railway Station → Helsinki Central Railway Station](<https://www.vr.fi/en>)|36.60|
|19.12|14:49–14:59|Пешком до Helsinki City Museum · 914 м|—|
|19.12|14:59–15:05|Без программы · Helsinki City Museum|—|
|19.12|15:05–16:35|[Посещение · Helsinki City Museum](<https://www.helsinginkaupunginmuseo.fi/en/museum/helsinki-city-museum/>)|0.00|
|19.12|16:35–16:41|Пешком до Hotel F6 · 552 м|—|
|19.12|16:42–17:02|[Заселение · Hotel F6](<https://www.booking.com/hotel/fi/f6.ru.html>) · Fabianinkatu 6|224.00|
|19.12|17:02–17:07|Пешком до Cafe Engel · 430 м|—|
|19.12|17:07–17:13|Без программы · Cafe Engel|—|
|19.12|17:13–17:58|[Питание · Cafe Engel](<https://www.cafeengel.fi/>)|35.60|
|19.12|17:58–18:03|Пешком до Hotel F6 · 430 м|—|
|19.12|18:03–21:00|Время в доступном номере|—|
|19.12|21:00–07:00 (+1)|[Отдых · Hotel F6](<https://www.booking.com/hotel/fi/f6.ru.html>)|—|
|20.12|07:00–07:57|Время в доступном номере|—|
|20.12|07:57–08:17|[Выселение · Hotel F6](<https://www.booking.com/hotel/fi/f6.ru.html>)|—|
|20.12|08:17–08:54|Пешком до Cafe Regatta · 3098 м|—|
|20.12|08:54–09:00|Без программы · Cafe Regatta|—|
|20.12|09:00–09:30|[Питание · Cafe Regatta](<https://www.caferegatta.fi/>)|13.30|
|20.12|09:30–10:00|Пешком до Ateneum Art Museum · 2551 м|—|
|20.12|10:00–10:06|Без программы · Ateneum Art Museum|—|
|20.12|10:06–11:36|[Посещение · Ateneum Art Museum](<https://ateneum.fi/en/opening-hours-and-tickets/>)|46.00|
|20.12|11:36–17:52|Без программы · Ateneum Art Museum|—|
|20.12|17:52–17:54|Пешком до Helsinki Central Railway Station · 197 м|—|
|20.12|17:54–18:00|Без программы · Helsinki Central Railway Station|—|
|20.12|18:00–18:20|[Запас перед отправлением · Helsinki Central Railway Station](<https://www.openstreetmap.org/node/315279616>)|—|
|20.12|18:20–19:58|[InterCity 29 · Helsinki Central Railway Station → Tampere Railway Station](<https://www.vr.fi/en>)|55.80|

Пешком 19 декабря 28.2 мин, 20 декабря 70.5 мин.

### Вариант 2 · 483.00 €

Q2 0.667 · нижняя граница персонализации 0.897 · показатель ожидания L 336 мин.

|Дата|Время|Событие|€|
|---|---|---|---:|
|19.12|07:04–08:59|[InterCity 164 · Tampere Railway Station → Helsinki Central Railway Station](<https://www.vr.fi/en>)|43.80|
|19.12|08:59–09:01|Пешком до Ateneum Art Museum · 196 м|—|
|19.12|09:01–10:00|Без программы · Ateneum Art Museum|—|
|19.12|10:00–11:30|[Посещение · Ateneum Art Museum](<https://ateneum.fi/en/opening-hours-and-tickets/>)|46.00|
|19.12|11:30–11:37|Пешком до Cafe Engel · 606 м|—|
|19.12|11:37–11:43|Без программы · Cafe Engel|—|
|19.12|11:43–12:28|[Питание · Cafe Engel](<https://www.cafeengel.fi/>)|35.60|
|19.12|12:28–12:33|Пешком до Hotel F6 · 430 м|—|
|19.12|12:33–14:00|Без программы · Hotel F6|—|
|19.12|14:00–14:20|[Заселение · Hotel F6](<https://www.booking.com/hotel/fi/f6.ru.html>) · Fabianinkatu 6|224.00|
|19.12|14:20–21:00|Время в доступном номере|—|
|19.12|21:00–07:00 (+1)|[Отдых · Hotel F6](<https://www.booking.com/hotel/fi/f6.ru.html>)|—|
|20.12|07:00–08:24|Время в доступном номере|—|
|20.12|08:24–08:44|[Выселение · Hotel F6](<https://www.booking.com/hotel/fi/f6.ru.html>)|—|
|20.12|08:44–08:54|Пешком до Ekberg Café · 836 м|—|
|20.12|08:54–09:00|Без программы · Ekberg Café|—|
|20.12|09:00–09:45|[Питание · Ekberg Café](<https://www.ekberg.fi/en/cafe>)|37.80|
|20.12|09:45–09:55|Пешком до HAM Helsinki Art Museum · 846 м|—|
|20.12|09:55–11:00|Без программы · HAM Helsinki Art Museum|—|
|20.12|11:00–12:15|[Посещение · HAM Helsinki Art Museum](<https://www.hamhelsinki.fi/en/visitors/opening-hours/>)|40.00|
|20.12|12:15–17:45|Без программы · HAM Helsinki Art Museum|—|
|20.12|17:45–17:54|Пешком до Helsinki Central Railway Station · 788 м|—|
|20.12|17:54–18:00|Без программы · Helsinki Central Railway Station|—|
|20.12|18:00–18:20|[Запас перед отправлением · Helsinki Central Railway Station](<https://www.openstreetmap.org/node/315279616>)|—|
|20.12|18:20–19:58|[InterCity 29 · Helsinki Central Railway Station → Tampere Railway Station](<https://www.vr.fi/en>)|55.80|

Пешком 19 декабря 15.0 мин, 20 декабря 29.9 мин.
