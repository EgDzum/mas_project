# Контрольные поездки · Тампере — Хельсинки · 19–20 декабря 2026 года

DeepSeek Flash, Relace. Два взрослых, общий бюджет 600 €. Лимит расходов на запуск $0,05. Серии 09 и 11 включают четыре параллельных запуска. В серии 10 повторены только Single Agent и Blackboard. Версии кода между сериями отличаются. Это диагностика на одном сценарии.

|Серия|Архитектура|Статус|Подано / итог|LLM|Вход|Выход|Время, с|USD|
|---|---|---|---:|---:|---:|---:|---:|---:|
|09|Blackboard MAS|resource_limit|2 / 1|38|392915|12931|63.4|0.01412028|
|10|Blackboard MAS|resource_limit|1 / 1|35|306570|10261|53.9|0.01105070|
|11|Blackboard MAS|snapshot_feasible|1 / 1|35|343762|12692|58.2|0.01297932|
|09|Simple MAS|snapshot_feasible|1 / 1|28|150139|6883|39.6|0.00631372|
|11|Simple MAS|snapshot_feasible|1 / 1|39|314885|10675|56.1|0.01140096|
|09|Single Agent|snapshot_feasible|1 / 1|15|123570|2401|17.0|0.00351062|
|10|Single Agent|resource_limit|1 / 1|38|396192|9501|52.6|0.01237354|
|11|Single Agent|resource_limit|2 / 1|36|313677|7985|45.9|0.01002412|
|09|Fixed Workflow|snapshot_feasible|7 / 4|10|70203|7439|37.3|0.00509924|
|11|Fixed Workflow|insufficient_data|0 / 0|11|57885|8369|32.0|0.00529484|

Всего $0.09216734 из $0.30. По всем десяти запускам стоимость и число ответов совпали с учётом провайдера с точностью до округления. На вход разрешено 400 000 токенов. Расход reasoning равен нулю. Независимая повторная оценка без сети совпала с evaluation.json во всех десяти случаях, включая пустой результат.

### Что изменилось

В серии 08 Fixed Workflow передавал модели только решения текущей стадии и работал с несколькими ветвями за вызов. Single Agent повторно читал одни и те же версии, помимо истории вариантов получал растущий список прежних конфликтов. Blackboard при каждом обращении к специалисту повторял весь набор карточек и подробности старых версий. Стоимость контекста складывалась из числа ходов и размера каждого хода. Например, в конце серии 08 только доска для Logistics занимала около 26,5 тысячи символов в одном запросе.

В серии 09 появился общий вид текущего черновика для Single Agent и Logistics с унаследованными билетами, жильём и списком событий с нумерацией от единицы. В нём видны позиции конфликтов, включая ключи с префиксом stop. Агент может исправить фрагмент или заменить отдельное решение и сразу проверить результат. Инструкции предлагают сначала составить выполнимую основу с запасом времени, затем улучшать её. Самостоятельный выбор содержания, порядка, длительности и режимов сохранился. Предварительную оценку даёт матрица, точные маршруты строит планировщик. Доска передаёт участникам таблицы фактов, сохраняя исходные публикации и полный доступ для верификатора.

В серии 10 из повторных действий Single Agent исключены уже доступные проверки и отбор по неизменным данным. На доске сравнение уже опубликованных вариантов самим предметным специалистом больше не будит его автоматически. Недостающие сведения и запросы других участников остаются поводами для работы. В серии 11 Single Agent видит последнее открытое состояние до смены версии или редактирования. Logistics не вызывает сам себя после явного решения закончить при подтверждённых вариантах. Верификация не пропускается.

### Что видно в журналах

* Single Agent впервые получил положительную проверку на вызовах 5, 15 и 14, использовав к этому моменту 35 710, 137 845 и 104 603 входных токена соответственно. В серии 11 версия v1.7 прошла проверку после правки v1.6. Неудачная v1.8 не вытеснила её. После следующей правки v1.9 тоже прошла. Лимит инструментов остановил дальнейший поиск.
* Blackboard впервые получил подтверждение верификатора на вызовах 20, 29 и 32 при накопленном входе 140 762, 227 429 и 280 345 токенов. В серии 11 система начала вторую ветвь после ошибки в первой. В v1.7 прибытие к посещению №14 было возможно в 15:21:32 при крайнем старте 15:15. Агент вызвал edit_program с position=14, remove=1 и пустым списком вставки. Верификатор подтвердил v1.8. Причина завершения board_quiescent. В сериях 09 и 10 дальнейшую работу остановил board_reserve.
* Simple MAS в обоих случаях получила подтверждение специалиста Verification. В серии 11 формальная проверка не исключила неудобный отдых с 16:43 до 02:43. Низкое Q2 отражает этот недостаток.
* Fixed Workflow в серии 09 подал семь вариантов, четыре остались после отбора. В серии 11 все семь полных попыток получили time_lower_bound с дефицитом 30–150 минут даже без переходов. В последней ветви на еду после открытия оставалось 15 минут из выбранных 45. Два раунда восстановления не устранили конфликт.
* Доходить до проверенного результата стало возможно во всех четырёх реализациях, но успешность персонализации и экономия контекста не гарантированы. В последней серии вход Single Agent и Blackboard по-прежнему выше, чем у Fixed Workflow, который остановился без кандидата. Смена лимита и интерфейса была совместной. Выделить независимый причинный эффект каждого изменения по этим наблюдениям нельзя.

Все указанные варианты прошли проверку по snapshot. Реальные бронирования не подтверждены. Время местное, отображение до минуты. Паузы от минуты показаны у последней известной точки, цель паузы и возможность оставаться внутри объекта не подтверждены. Питание оценочное. Оценочные билеты отмечены estimated. Персонализация рассчитана после отбора. ID маршрутов и точные секунды доступны в result.json в папках runs/helsinki-openrouter/<ID запуска>/full.

## Blackboard MAS · 09

helsinki_smoke_01-flash-blackboard-09

### Вариант 1 · 428.20 €

ID plan-v1-4-a8d3c9df9ac59e17 · Q2 0.667 · нижняя граница персонализации 0.569 · показатель ожидания L 233 мин.

|Дата|Время|Событие|€|
|---|---|---|---:|
|19.12|09:30–11:45|[OB3 · Tampere Bus Station → Helsinki Kamppi Bus Station](<https://www.onnibus.com/>)|27.00|
|19.12|11:45–11:58|Пешком до Fazer Café Kluuvikatu · 1105 м|—|
|19.12|11:58–12:04|Без программы · Fazer Café Kluuvikatu|—|
|19.12|12:04–12:49|[Питание · Fazer Café Kluuvikatu](<https://www.fazer.fi/fazer-cafe/kahvilat/karl-fazer-cafe/>)|17.60|
|19.12|12:49–12:55|Пешком до Helsinki City Museum · 573 м|—|
|19.12|12:55–13:01|Без программы · Helsinki City Museum|—|
|19.12|13:01–14:16|[Посещение · Helsinki City Museum](<https://www.helsinginkaupunginmuseo.fi/en/museum/helsinki-city-museum/>)|0.00|
|19.12|14:16–14:40|Общественный транспорт до The Folks Hotel Konepaja · hsl_1009|—|
|19.12|14:40–15:00|Без программы · The Folks Hotel Konepaja|—|
|19.12|15:00–15:20|[Заселение · The Folks Hotel Konepaja](<https://www.booking.com/hotel/fi/the-folks-konepaja.ru.html>) · Aleksis Kiven katu 23|140.00|
|19.12|15:20–15:56|Пешком до Savotta · 3041 м|—|
|19.12|15:56–16:02|Без программы · Savotta|—|
|19.12|16:02–17:17|[Питание · Savotta](<https://ravintolasavotta.fi/en/info/>)|59.80|
|19.12|17:17–17:53|Пешком до The Folks Hotel Konepaja · 3041 м|—|
|19.12|17:53–21:00|Время в доступном номере|—|
|19.12|21:00–07:00 (+1)|[Отдых · The Folks Hotel Konepaja](<https://www.booking.com/hotel/fi/the-folks-konepaja.ru.html>)|—|
|20.12|07:00–07:55|Время в доступном номере|—|
|20.12|07:55–08:10|[Выселение · The Folks Hotel Konepaja](<https://www.booking.com/hotel/fi/the-folks-konepaja.ru.html>)|—|
|20.12|08:10–08:54|Пешком до Ekberg Café · 3749 м|—|
|20.12|08:54–09:00|Без программы · Ekberg Café|—|
|20.12|09:00–09:45|[Питание · Ekberg Café](<https://www.ekberg.fi/en/cafe>)|37.80|
|20.12|09:45–09:55|Пешком до Ateneum Art Museum · 853 м|—|
|20.12|09:55–10:01|Без программы · Ateneum Art Museum|—|
|20.12|10:01–11:31|[Посещение · Ateneum Art Museum](<https://ateneum.fi/en/opening-hours-and-tickets/>)|46.00|
|20.12|11:31–11:40|Пешком до Oodi Food & Co — first floor · 753 м|—|
|20.12|11:40–12:00|Без программы · Oodi Food & Co — first floor|—|
|20.12|12:00–12:30|[Питание · Oodi Food & Co — first floor](<https://www.compass-group.fi/en/ravintolat-ja-ruokalistat/food--co/kaupungit/helsinki/oodi/>)|26.00|
|20.12|12:30–12:50|Пешком до Sinebrychoff Art Museum — paid exhibitions · 1701 м|—|
|20.12|12:50–12:56|Без программы · Sinebrychoff Art Museum — paid exhibitions|—|
|20.12|12:56–14:11|[Посещение · Sinebrychoff Art Museum — paid exhibitions](<https://sinebrychoffintaidemuseo.fi/en/opening-hours-tickets-and-getting-here/>)|42.00|
|20.12|14:11–17:59|Без программы · Sinebrychoff Art Museum — paid exhibitions|—|
|20.12|17:59–18:09|Пешком до Helsinki Kamppi Bus Station · 879 м|—|
|20.12|18:09–18:15|Без программы · Helsinki Kamppi Bus Station|—|
|20.12|18:15–18:35|[Запас перед отправлением · Helsinki Kamppi Bus Station](<https://www.openstreetmap.org/node/256276576>)|—|
|20.12|18:35–20:50|[OB3 · Helsinki Kamppi Bus Station → Tampere Bus Station](<https://www.onnibus.com/>)|19.80|
|—|—|Городской билет hsl_abcde_single:1 · estimated_HSL_ABCDE|12.20|

Пешком 19 декабря 103.6 мин, 20 декабря 95.0 мин.

## Blackboard MAS · 10

helsinki_smoke_01-flash-blackboard-10

### Вариант 1 · 403.60 €

ID plan-v1-4-dd1491a0689f829c · Q2 0.667 · нижняя граница персонализации 0.655 · показатель ожидания L 248 мин.

|Дата|Время|Событие|€|
|---|---|---|---:|
|19.12|09:00–10:39|[InterCity 150 · Tampere Railway Station → Helsinki Central Railway Station](<https://www.vr.fi/en>)|39.80|
|19.12|10:39–10:45|Пешком до Fazer Café Kluuvikatu · 576 м|—|
|19.12|10:45–10:51|Без программы · Fazer Café Kluuvikatu|—|
|19.12|10:51–11:36|[Питание · Fazer Café Kluuvikatu](<https://www.fazer.fi/fazer-cafe/kahvilat/karl-fazer-cafe/>)|17.60|
|19.12|11:36–11:42|Пешком до Helsinki City Museum · 573 м|—|
|19.12|11:42–11:48|Без программы · Helsinki City Museum|—|
|19.12|11:48–13:03|[Посещение · Helsinki City Museum](<https://www.helsinginkaupunginmuseo.fi/en/museum/helsinki-city-museum/>)|0.00|
|19.12|13:03–13:05|Пешком до Torikorttelit — historic outdoor blocks · 191 м|—|
|19.12|13:05–13:11|Без программы · Torikorttelit — historic outdoor blocks|—|
|19.12|13:11–13:56|[Посещение · Torikorttelit — historic outdoor blocks](<https://torikorttelit.fi/en/contact-information/>)|0.00|
|19.12|13:56–14:12|Пешком до Oodi Food & Co — first floor · 1402 м|—|
|19.12|14:12–14:18|Без программы · Oodi Food & Co — first floor|—|
|19.12|14:18–15:03|[Питание · Oodi Food & Co — first floor](<https://www.compass-group.fi/en/ravintolat-ja-ruokalistat/food--co/kaupungit/helsinki/oodi/>)|26.00|
|19.12|15:03–15:23|Пешком до Citybox Helsinki · 1746 м|—|
|19.12|15:24–15:39|[Заселение · Citybox Helsinki](<https://www.booking.com/hotel/fi/citybox-helsinki.ru.html>) · Kolmas Linja 8 B, Kallio|122.00|
|19.12|15:39–16:02|Пешком до Old Market Hall · 1991 м|—|
|19.12|16:02–16:08|Без программы · Old Market Hall|—|
|19.12|16:08–16:53|[Посещение · Old Market Hall](<https://vanhakauppahalli.fi/en/contact-information/>)|0.00|
|19.12|16:53–17:08|Пешком до Kolme Kruunua · 1331 м|—|
|19.12|17:08–17:14|Без программы · Kolme Kruunua|—|
|19.12|17:14–18:14|[Питание · Kolme Kruunua](<https://www.kolmekruunua.fi/en>)|45.00|
|19.12|18:14–18:28|Пешком до Citybox Helsinki · 1198 м|—|
|19.12|18:28–22:00|Время в доступном номере|—|
|19.12|22:00–07:00 (+1)|[Отдых · Citybox Helsinki](<https://www.booking.com/hotel/fi/citybox-helsinki.ru.html>)|—|
|20.12|07:00–09:20|Время в доступном номере|—|
|20.12|09:20–09:35|[Выселение · Citybox Helsinki](<https://www.booking.com/hotel/fi/citybox-helsinki.ru.html>)|—|
|20.12|09:35–09:54|Пешком до Fazer Café Kluuvikatu · 1592 м|—|
|20.12|09:54–10:00|Без программы · Fazer Café Kluuvikatu|—|
|20.12|10:00–10:45|[Питание · Fazer Café Kluuvikatu](<https://www.fazer.fi/fazer-cafe/kahvilat/karl-fazer-cafe/>)|17.60|
|20.12|10:45–10:49|Пешком до Ateneum Art Museum · 418 м|—|
|20.12|10:49–10:55|Без программы · Ateneum Art Museum|—|
|20.12|10:55–12:25|[Посещение · Ateneum Art Museum](<https://ateneum.fi/en/opening-hours-and-tickets/>)|46.00|
|20.12|12:25–12:31|Пешком до Putte’s Bar & Pizza · 562 м|—|
|20.12|12:31–13:00|Без программы · Putte’s Bar & Pizza|—|
|20.12|13:00–13:45|[Питание · Putte’s Bar & Pizza](<https://puttes.fi/tag/helsinki/>)|33.80|
|20.12|13:45–17:48|Без программы · Putte’s Bar & Pizza|—|
|20.12|17:48–17:54|Пешком до Helsinki Central Railway Station · 557 м|—|
|20.12|17:54–18:00|Без программы · Helsinki Central Railway Station|—|
|20.12|18:00–18:20|[Запас перед отправлением · Helsinki Central Railway Station](<https://www.openstreetmap.org/node/315279616>)|—|
|20.12|18:20–19:58|[InterCity 29 · Helsinki Central Railway Station → Tampere Railway Station](<https://www.vr.fi/en>)|55.80|

Пешком 19 декабря 107.4 мин, 20 декабря 37.7 мин.

## Blackboard MAS · 11

helsinki_smoke_01-flash-blackboard-11

### Вариант 1 · 396.90 €

ID plan-v1-7-6754a1facf07f6f6 · Q2 0.667 · нижняя граница персонализации 0.583 · показатель ожидания L 67 мин.

|Дата|Время|Событие|€|
|---|---|---|---:|
|19.12|08:00–09:39|[Pendolino 42 · Tampere Railway Station → Helsinki Central Railway Station](<https://www.vr.fi/en>)|45.80|
|19.12|09:39–09:45|Пешком до Fazer Café Kluuvikatu · 576 м|—|
|19.12|09:45–09:51|Без программы · Fazer Café Kluuvikatu|—|
|19.12|09:51–10:36|[Питание · Fazer Café Kluuvikatu](<https://www.fazer.fi/fazer-cafe/kahvilat/karl-fazer-cafe/>)|17.60|
|19.12|10:36–10:44|Пешком до Architecture & Design Museum — Korkeavuorenkatu · 680 м|—|
|19.12|10:44–11:00|Без программы · Architecture & Design Museum — Korkeavuorenkatu|—|
|19.12|11:00–12:15|[Посещение · Architecture & Design Museum — Korkeavuorenkatu](<https://admuseo.fi/en/visit-us/>)|46.00|
|19.12|12:15–12:31|Пешком до Oodi Central Library · 1360 м|—|
|19.12|12:31–12:37|Без программы · Oodi Central Library|—|
|19.12|12:37–13:22|[Посещение · Oodi Central Library](<https://oodihelsinki.fi/en/arrival/>)|0.00|
|19.12|13:22–13:41|Пешком до Old Market Hall · 1570 м|—|
|19.12|13:41–13:47|Без программы · Old Market Hall|—|
|19.12|13:47–14:32|[Посещение · Old Market Hall](<https://vanhakauppahalli.fi/en/contact-information/>)|0.00|
|19.12|14:32–14:36|Пешком до Torikorttelit — historic outdoor blocks · 409 м|—|
|19.12|14:36–14:42|Без программы · Torikorttelit — historic outdoor blocks|—|
|19.12|14:42–15:27|[Посещение · Torikorttelit — historic outdoor blocks](<https://torikorttelit.fi/en/contact-information/>)|0.00|
|19.12|15:27–16:05|Пешком до Cafe Regatta · 3176 м|—|
|19.12|16:05–16:11|Без программы · Cafe Regatta|—|
|19.12|16:11–16:41|[Питание · Cafe Regatta](<https://www.caferegatta.fi/>)|13.30|
|19.12|16:41–17:13|Пешком до Radisson RED Helsinki · 2692 м|—|
|19.12|17:14–17:29|[Заселение · Radisson RED Helsinki](<https://www.booking.com/hotel/fi/radisson-red-helsinki.ru.html>) · VUORIKATU 24, Kluuvi|153.00|
|19.12|17:29–23:00|Время в доступном номере|—|
|19.12|23:00–07:00 (+1)|[Отдых · Radisson RED Helsinki](<https://www.booking.com/hotel/fi/radisson-red-helsinki.ru.html>)|—|
|20.12|07:00–09:33|Время в доступном номере|—|
|20.12|09:33–09:48|[Выселение · Radisson RED Helsinki](<https://www.booking.com/hotel/fi/radisson-red-helsinki.ru.html>)|—|
|20.12|09:48–09:54|Пешком до Fazer Café Kluuvikatu · 551 м|—|
|20.12|09:54–10:00|Без программы · Fazer Café Kluuvikatu|—|
|20.12|10:00–10:45|[Питание · Fazer Café Kluuvikatu](<https://www.fazer.fi/fazer-cafe/kahvilat/karl-fazer-cafe/>)|17.60|
|20.12|10:45–10:49|Пешком до Ateneum Art Museum · 418 м|—|
|20.12|10:49–10:55|Без программы · Ateneum Art Museum|—|
|20.12|10:55–12:25|[Посещение · Ateneum Art Museum](<https://ateneum.fi/en/opening-hours-and-tickets/>)|46.00|
|20.12|12:25–12:35|Пешком до Ekberg Café · 853 м|—|
|20.12|12:35–12:41|Без программы · Ekberg Café|—|
|20.12|12:41–13:26|[Питание · Ekberg Café](<https://www.ekberg.fi/en/cafe>)|37.80|
|20.12|13:26–13:40|Пешком до Helsinki City Museum · 1191 м|—|
|20.12|13:40–13:46|Без программы · Helsinki City Museum|—|
|20.12|13:46–15:01|[Посещение · Helsinki City Museum](<https://www.helsinginkaupunginmuseo.fi/en/museum/helsinki-city-museum/>)|0.00|
|20.12|15:01–16:02|Без программы · Helsinki City Museum|—|
|20.12|16:02–16:19|Пешком до Helsinki Kamppi Bus Station · 1476 м|—|
|20.12|16:19–16:25|Без программы · Helsinki Kamppi Bus Station|—|
|20.12|16:25–16:45|[Запас перед отправлением · Helsinki Kamppi Bus Station](<https://www.openstreetmap.org/node/256276576>)|—|
|20.12|16:45–19:30|[V130 · Helsinki Kamppi Bus Station → Tampere Bus Station](<https://www.onnibus.com/>)|19.80|

Пешком 19 декабря 125.9 мин, 20 декабря 53.3 мин.

## Simple MAS · 09

helsinki_smoke_01-flash-mas-09

### Вариант 1 · 401.00 €

ID plan-v1-1-6f067aaa72aa81be · Q2 0.667 · нижняя граница персонализации 0.906 · показатель ожидания L 284 мин.

|Дата|Время|Событие|€|
|---|---|---|---:|
|19.12|08:04–09:59|[Pendolino 140 · Tampere Railway Station → Helsinki Central Railway Station](<https://www.vr.fi/en>)|37.80|
|19.12|09:59–10:09|Пешком до Helsinki City Museum · 914 м|—|
|19.12|10:09–11:00|Без программы · Helsinki City Museum|—|
|19.12|11:00–12:15|[Посещение · Helsinki City Museum](<https://www.helsinginkaupunginmuseo.fi/en/museum/helsinki-city-museum/>)|0.00|
|19.12|12:15–12:21|Пешком до Fazer Café Kluuvikatu · 573 м|—|
|19.12|12:21–12:27|Без программы · Fazer Café Kluuvikatu|—|
|19.12|12:27–13:12|[Питание · Fazer Café Kluuvikatu](<https://www.fazer.fi/fazer-cafe/kahvilat/karl-fazer-cafe/>)|17.60|
|19.12|13:12–13:16|Пешком до Hotel F6 · 365 м|—|
|19.12|13:16–14:00|Без программы · Hotel F6|—|
|19.12|14:00–14:20|[Заселение · Hotel F6](<https://www.booking.com/hotel/fi/f6.ru.html>) · Fabianinkatu 6|224.00|
|19.12|14:20–21:00|Время в доступном номере|—|
|19.12|21:00–07:00 (+1)|[Отдых · Hotel F6](<https://www.booking.com/hotel/fi/f6.ru.html>)|—|
|20.12|07:00–09:26|Время в доступном номере|—|
|20.12|09:26–09:46|[Выселение · Hotel F6](<https://www.booking.com/hotel/fi/f6.ru.html>)|—|
|20.12|09:46–09:54|Пешком до Ateneum Art Museum · 739 м|—|
|20.12|09:54–10:00|Без программы · Ateneum Art Museum|—|
|20.12|10:00–11:30|[Посещение · Ateneum Art Museum](<https://ateneum.fi/en/opening-hours-and-tickets/>)|46.00|
|20.12|11:30–11:40|Пешком до Ekberg Café · 853 м|—|
|20.12|11:40–12:00|Без программы · Ekberg Café|—|
|20.12|12:00–12:45|[Питание · Ekberg Café](<https://www.ekberg.fi/en/cafe>)|37.80|
|20.12|12:45–17:24|Без программы · Ekberg Café|—|
|20.12|17:24–17:34|Пешком до Helsinki Central Railway Station · 900 м|—|
|20.12|17:34–17:40|Без программы · Helsinki Central Railway Station|—|
|20.12|17:40–18:00|[Запас перед отправлением · Helsinki Central Railway Station](<https://www.openstreetmap.org/node/315279616>)|—|
|20.12|18:00–19:53|[InterCity 89 · Helsinki Central Railway Station → Tampere Railway Station](<https://www.vr.fi/en>)|37.80|

Пешком 19 декабря 22.3 мин, 20 декабря 29.8 мин.

## Simple MAS · 11

helsinki_smoke_01-flash-mas-11

### Вариант 1 · 422.40 €

ID plan-v1-3-aaeea4b006cff272 · Q2 0.185 · нижняя граница персонализации 0.621 · показатель ожидания L 419 мин.

|Дата|Время|Событие|€|
|---|---|---|---:|
|19.12|08:04–09:59|[Pendolino 140 · Tampere Railway Station → Helsinki Central Railway Station](<https://www.vr.fi/en>)|37.80|
|19.12|09:59–10:09|Пешком до Torikorttelit — historic outdoor blocks · 846 м|—|
|19.12|10:10–10:55|[Посещение · Torikorttelit — historic outdoor blocks](<https://torikorttelit.fi/en/contact-information/>)|0.00|
|19.12|10:55–10:57|Пешком до Helsinki City Museum · 191 м|—|
|19.12|10:57–11:00|Без программы · Helsinki City Museum|—|
|19.12|11:00–12:15|[Посещение · Helsinki City Museum](<https://www.helsinginkaupunginmuseo.fi/en/museum/helsinki-city-museum/>)|0.00|
|19.12|12:15–12:21|Пешком до Fazer Café Kluuvikatu · 573 м|—|
|19.12|12:22–13:07|[Питание · Fazer Café Kluuvikatu](<https://www.fazer.fi/fazer-cafe/kahvilat/karl-fazer-cafe/>)|17.60|
|19.12|13:07–13:18|Пешком до Oodi Central Library · 994 м|—|
|19.12|13:19–14:04|[Посещение · Oodi Central Library](<https://oodihelsinki.fi/en/arrival/>)|0.00|
|19.12|14:04–14:05|Пешком до Oodi Food & Co — first floor · 137 м|—|
|19.12|14:06–14:51|[Питание · Oodi Food & Co — first floor](<https://www.compass-group.fi/en/ravintolat-ja-ruokalistat/food--co/kaupungit/helsinki/oodi/>)|26.00|
|19.12|14:51–15:02|Пешком до Putte’s Bar & Pizza · 969 м|—|
|19.12|15:03–16:03|[Питание · Putte’s Bar & Pizza](<https://puttes.fi/tag/helsinki/>)|33.80|
|19.12|16:03–16:27|Пешком до Citybox Helsinki · 2040 м|—|
|19.12|16:28–16:43|[Заселение · Citybox Helsinki](<https://www.booking.com/hotel/fi/citybox-helsinki.ru.html>) · Kolmas Linja 8 B, Kallio|122.00|
|19.12|16:43–02:43 (+1)|[Отдых · Citybox Helsinki](<https://www.booking.com/hotel/fi/citybox-helsinki.ru.html>)|—|
|20.12|02:43–03:01|Пешком до Cafe Engel · 1522 м|—|
|20.12|03:01–10:00|Без программы · Cafe Engel|—|
|20.12|10:00–10:45|[Питание · Cafe Engel](<https://www.cafeengel.fi/>)|35.60|
|20.12|10:45–11:03|Пешком до Citybox Helsinki · 1522 м|—|
|20.12|11:04–11:19|[Выселение · Citybox Helsinki](<https://www.booking.com/hotel/fi/citybox-helsinki.ru.html>)|—|
|20.12|11:19–11:46|Пешком до Architecture & Design Museum — Korkeavuorenkatu · 2255 м|—|
|20.12|11:47–13:02|[Посещение · Architecture & Design Museum — Korkeavuorenkatu](<https://admuseo.fi/en/visit-us/>)|46.00|
|20.12|13:02–13:10|Пешком до Ekberg Café · 717 м|—|
|20.12|13:11–13:56|[Питание · Ekberg Café](<https://www.ekberg.fi/en/cafe>)|37.80|
|20.12|13:56–14:09|Пешком до Old Market Hall · 1093 м|—|
|20.12|14:10–14:55|[Посещение · Old Market Hall](<https://vanhakauppahalli.fi/en/contact-information/>)|0.00|
|20.12|14:55–14:59|Пешком до Via Tribunali Centrum · 409 м|—|
|20.12|15:00–16:00|[Питание · Via Tribunali Centrum](<https://viatribunali.fi/en/centrum-helsinki/>)|33.80|
|20.12|16:00–16:12|Общественный транспорт до Helsinki Kamppi Bus Station · hsl_1005T|—|
|20.12|16:12–16:25|Без программы · Helsinki Kamppi Bus Station|—|
|20.12|16:25–16:45|[Запас перед отправлением · Helsinki Kamppi Bus Station](<https://www.openstreetmap.org/node/256276576>)|—|
|20.12|16:45–19:30|[V130 · Helsinki Kamppi Bus Station → Tampere Bus Station](<https://www.onnibus.com/>)|19.80|
|—|—|Городской билет hsl_abcde_single:1 · estimated_HSL_ABCDE|12.20|

Пешком 19 декабря 68.7 мин, 20 декабря 95.6 мин.

## Single Agent · 09

helsinki_smoke_01-flash-single_agent-09

### Вариант 1 · 503.40 €

ID plan-v1-1-2dabc119d471b5bb · Q2 0.667 · нижняя граница персонализации 0.532 · показатель ожидания L 92 мин.

|Дата|Время|Событие|€|
|---|---|---|---:|
|19.12|07:04–08:59|[InterCity 164 · Tampere Railway Station → Helsinki Central Railway Station](<https://www.vr.fi/en>)|43.80|
|19.12|08:59–09:05|Пешком до Fazer Café Kluuvikatu · 576 м|—|
|19.12|09:05–09:11|Без программы · Fazer Café Kluuvikatu|—|
|19.12|09:11–09:56|[Питание · Fazer Café Kluuvikatu](<https://www.fazer.fi/fazer-cafe/kahvilat/karl-fazer-cafe/>)|17.60|
|19.12|09:56–10:02|Пешком до Helsinki City Museum · 573 м|—|
|19.12|10:02–11:00|Без программы · Helsinki City Museum|—|
|19.12|11:00–12:15|[Посещение · Helsinki City Museum](<https://www.helsinginkaupunginmuseo.fi/en/museum/helsinki-city-museum/>)|0.00|
|19.12|12:15–12:32|Пешком до Oodi Food & Co — first floor · 1470 м|—|
|19.12|12:32–12:38|Без программы · Oodi Food & Co — first floor|—|
|19.12|12:38–13:08|[Питание · Oodi Food & Co — first floor](<https://www.compass-group.fi/en/ravintolat-ja-ruokalistat/food--co/kaupungit/helsinki/oodi/>)|26.00|
|19.12|13:08–13:17|Пешком до Ateneum Art Museum · 752 м|—|
|19.12|13:17–13:23|Без программы · Ateneum Art Museum|—|
|19.12|13:23–14:53|[Посещение · Ateneum Art Museum](<https://ateneum.fi/en/opening-hours-and-tickets/>)|46.00|
|19.12|14:53–14:58|Пешком до Radisson RED Helsinki · 462 м|—|
|19.12|14:58–15:00|Без программы · Radisson RED Helsinki|—|
|19.12|15:00–15:20|[Заселение · Radisson RED Helsinki](<https://www.booking.com/hotel/fi/radisson-red-helsinki.ru.html>) · VUORIKATU 24, Kluuvi|153.00|
|19.12|15:20–15:29|Пешком до Savotta · 789 м|—|
|19.12|15:29–15:35|Без программы · Savotta|—|
|19.12|15:35–16:50|[Питание · Savotta](<https://ravintolasavotta.fi/en/info/>)|59.80|
|19.12|16:50–16:59|Пешком до Radisson RED Helsinki · 787 м|—|
|19.12|16:59–22:00|Время в доступном номере|—|
|19.12|22:00–07:00 (+1)|[Отдых · Radisson RED Helsinki](<https://www.booking.com/hotel/fi/radisson-red-helsinki.ru.html>)|—|
|20.12|07:00–09:46|Время в доступном номере|—|
|20.12|09:46–09:54|Пешком до Cafe Engel · 701 м|—|
|20.12|09:54–10:00|Без программы · Cafe Engel|—|
|20.12|10:00–10:45|[Питание · Cafe Engel](<https://www.cafeengel.fi/>)|35.60|
|20.12|10:45–10:53|Пешком до Radisson RED Helsinki · 699 м|—|
|20.12|10:54–11:09|[Выселение · Radisson RED Helsinki](<https://www.booking.com/hotel/fi/radisson-red-helsinki.ru.html>)|—|
|20.12|11:09–11:19|Пешком до Amos Rex · 820 м|—|
|20.12|11:19–11:25|Без программы · Amos Rex|—|
|20.12|11:25–12:55|[Посещение · Amos Rex](<https://amosrex.fi/en/visit-us/>)|44.00|
|20.12|12:55–13:05|Пешком до Ekberg Café · 893 м|—|
|20.12|13:05–13:11|Без программы · Ekberg Café|—|
|20.12|13:11–13:56|[Питание · Ekberg Café](<https://www.ekberg.fi/en/cafe>)|37.80|
|20.12|13:56–15:23|Без программы · Ekberg Café|—|
|20.12|15:23–15:33|Пешком до Helsinki Central Railway Station · 900 м|—|
|20.12|15:33–15:39|Без программы · Helsinki Central Railway Station|—|
|20.12|15:39–15:59|[Запас перед отправлением · Helsinki Central Railway Station](<https://www.openstreetmap.org/node/315279616>)|—|
|20.12|15:59–17:53|[InterCity 147 → · Helsinki Central Railway Station → Tampere Railway Station](<https://www.vr.fi/en>)|39.80|

Пешком 19 декабря 64.7 мин, 20 декабря 48.3 мин.

## Single Agent · 10

helsinki_smoke_01-flash-single_agent-10

### Вариант 1 · 392.80 €

ID plan-v1-4-d50248adf8c0335f · Q2 0.667 · нижняя граница персонализации 0.643 · показатель ожидания L 167 мин.

|Дата|Время|Событие|€|
|---|---|---|---:|
|19.12|07:04–08:59|[InterCity 164 · Tampere Railway Station → Helsinki Central Railway Station](<https://www.vr.fi/en>)|43.80|
|19.12|08:59–09:05|Пешком до Fazer Café Kluuvikatu · 576 м|—|
|19.12|09:05–09:11|Без программы · Fazer Café Kluuvikatu|—|
|19.12|09:11–09:56|[Питание · Fazer Café Kluuvikatu](<https://www.fazer.fi/fazer-cafe/kahvilat/karl-fazer-cafe/>)|17.60|
|19.12|09:56–10:02|Пешком до Helsinki City Museum · 573 м|—|
|19.12|10:02–11:00|Без программы · Helsinki City Museum|—|
|19.12|11:00–12:15|[Посещение · Helsinki City Museum](<https://www.helsinginkaupunginmuseo.fi/en/museum/helsinki-city-museum/>)|0.00|
|19.12|12:15–12:17|Пешком до Torikorttelit — historic outdoor blocks · 191 м|—|
|19.12|12:17–12:23|Без программы · Torikorttelit — historic outdoor blocks|—|
|19.12|12:23–13:08|[Посещение · Torikorttelit — historic outdoor blocks](<https://torikorttelit.fi/en/contact-information/>)|0.00|
|19.12|13:08–13:19|Пешком до Architecture & Design Museum — Korkeavuorenkatu · 924 м|—|
|19.12|13:19–13:25|Без программы · Architecture & Design Museum — Korkeavuorenkatu|—|
|19.12|13:25–14:40|[Посещение · Architecture & Design Museum — Korkeavuorenkatu](<https://admuseo.fi/en/visit-us/>)|46.00|
|19.12|14:40–14:52|Пешком до Savotta · 1060 м|—|
|19.12|14:52–14:58|Без программы · Savotta|—|
|19.12|14:58–16:13|[Питание · Savotta](<https://ravintolasavotta.fi/en/info/>)|59.80|
|19.12|16:13–16:32|Пешком до Citybox Helsinki · 1609 м|—|
|19.12|16:33–16:48|[Заселение · Citybox Helsinki](<https://www.booking.com/hotel/fi/citybox-helsinki.ru.html>) · Kolmas Linja 8 B, Kallio|122.00|
|19.12|16:48–21:00|Время в доступном номере|—|
|19.12|21:00–07:00 (+1)|[Отдых · Citybox Helsinki](<https://www.booking.com/hotel/fi/citybox-helsinki.ru.html>)|—|
|20.12|07:00–08:27|Время в доступном номере|—|
|20.12|08:27–08:54|Пешком до Ekberg Café · 2330 м|—|
|20.12|08:54–09:00|Без программы · Ekberg Café|—|
|20.12|09:00–09:45|[Питание · Ekberg Café](<https://www.ekberg.fi/en/cafe>)|37.80|
|20.12|09:45–09:59|Пешком до Oodi Central Library · 1188 м|—|
|20.12|09:59–10:05|Без программы · Oodi Central Library|—|
|20.12|10:05–10:50|[Посещение · Oodi Central Library](<https://oodihelsinki.fi/en/arrival/>)|0.00|
|20.12|10:50–11:09|Пешком до Citybox Helsinki · 1608 м|—|
|20.12|11:09–11:24|Время в доступном номере|—|
|20.12|11:24–11:34|[Выселение · Citybox Helsinki](<https://www.booking.com/hotel/fi/citybox-helsinki.ru.html>)|—|
|20.12|11:34–11:54|Пешком до Oodi Food & Co — first floor · 1746 м|—|
|20.12|11:54–12:00|Без программы · Oodi Food & Co — first floor|—|
|20.12|12:00–12:45|[Питание · Oodi Food & Co — first floor](<https://www.compass-group.fi/en/ravintolat-ja-ruokalistat/food--co/kaupungit/helsinki/oodi/>)|26.00|
|20.12|12:45–15:27|Без программы · Oodi Food & Co — first floor|—|
|20.12|15:27–15:33|Пешком до Helsinki Central Railway Station · 555 м|—|
|20.12|15:33–15:39|Без программы · Helsinki Central Railway Station|—|
|20.12|15:39–15:59|[Запас перед отправлением · Helsinki Central Railway Station](<https://www.openstreetmap.org/node/315279616>)|—|
|20.12|15:59–17:53|[InterCity 147 → · Helsinki Central Railway Station → Tampere Railway Station](<https://www.vr.fi/en>)|39.80|

Пешком 19 декабря 58.9 мин, 20 декабря 88.7 мин.

## Single Agent · 11

helsinki_smoke_01-flash-single_agent-11

### Вариант 1 · 584.60 €

ID plan-v1-4-d361743dc897af11 · Q2 0.667 · нижняя граница персонализации 0.550 · показатель ожидания L 92 мин.

|Дата|Время|Событие|€|
|---|---|---|---:|
|19.12|05:45–07:35|[InterCity 162 · Tampere Railway Station → Helsinki Central Railway Station](<https://www.vr.fi/en>)|38.00|
|19.12|07:35–07:45|Пешком до Ekberg Café · 900 м|—|
|19.12|07:45–09:00|Без программы · Ekberg Café|—|
|19.12|09:00–09:45|[Питание · Ekberg Café](<https://www.ekberg.fi/en/cafe>)|37.80|
|19.12|09:45–09:59|Пешком до Helsinki City Museum · 1191 м|—|
|19.12|09:59–11:00|Без программы · Helsinki City Museum|—|
|19.12|11:00–12:30|[Посещение · Helsinki City Museum](<https://www.helsinginkaupunginmuseo.fi/en/museum/helsinki-city-museum/>)|0.00|
|19.12|12:30–12:36|Пешком до Fazer Café Kluuvikatu · 573 м|—|
|19.12|12:36–12:42|Без программы · Fazer Café Kluuvikatu|—|
|19.12|12:42–13:12|[Питание · Fazer Café Kluuvikatu](<https://www.fazer.fi/fazer-cafe/kahvilat/karl-fazer-cafe/>)|17.60|
|19.12|13:12–13:16|Пешком до Hotel F6 · 365 м|—|
|19.12|13:16–14:00|Без программы · Hotel F6|—|
|19.12|14:00–14:20|[Заселение · Hotel F6](<https://www.booking.com/hotel/fi/f6.ru.html>) · Fabianinkatu 6|224.00|
|19.12|14:20–14:33|Пешком до Kiasma Museum of Contemporary Art · 1087 м|—|
|19.12|14:33–14:39|Без программы · Kiasma Museum of Contemporary Art|—|
|19.12|14:39–16:09|[Посещение · Kiasma Museum of Contemporary Art](<https://kiasma.fi/en/visitor-information/>)|46.00|
|19.12|16:09–16:23|Пешком до Savotta · 1203 м|—|
|19.12|16:23–16:29|Без программы · Savotta|—|
|19.12|16:29–17:44|[Питание · Savotta](<https://ravintolasavotta.fi/en/info/>)|59.80|
|19.12|17:44–17:50|Пешком до Hotel F6 · 518 м|—|
|19.12|17:50–23:00|Время в доступном номере|—|
|19.12|23:00–07:00 (+1)|[Отдых · Hotel F6](<https://www.booking.com/hotel/fi/f6.ru.html>)|—|
|20.12|07:00–09:46|Время в доступном номере|—|
|20.12|09:46–09:54|Пешком до Ateneum Art Museum · 739 м|—|
|20.12|09:54–10:00|Без программы · Ateneum Art Museum|—|
|20.12|10:00–11:30|[Посещение · Ateneum Art Museum](<https://ateneum.fi/en/opening-hours-and-tickets/>)|46.00|
|20.12|11:30–11:38|Пешком до Hotel F6 · 739 м|—|
|20.12|11:39–11:54|[Выселение · Hotel F6](<https://www.booking.com/hotel/fi/f6.ru.html>)|—|
|20.12|11:54–11:59|Пешком до Cafe Engel · 430 м|—|
|20.12|11:59–12:05|Без программы · Cafe Engel|—|
|20.12|12:05–12:50|[Питание · Cafe Engel](<https://www.cafeengel.fi/>)|35.60|
|20.12|12:50–13:07|Пешком до HAM Helsinki Art Museum · 1492 м|—|
|20.12|13:07–13:13|Без программы · HAM Helsinki Art Museum|—|
|20.12|13:13–13:58|[Посещение · HAM Helsinki Art Museum](<https://www.hamhelsinki.fi/en/visitors/opening-hours/>)|40.00|
|20.12|13:58–15:24|Без программы · HAM Helsinki Art Museum|—|
|20.12|15:24–15:33|Пешком до Helsinki Central Railway Station · 788 м|—|
|20.12|15:33–15:39|Без программы · Helsinki Central Railway Station|—|
|20.12|15:39–15:59|[Запас перед отправлением · Helsinki Central Railway Station](<https://www.openstreetmap.org/node/315279616>)|—|
|20.12|15:59–17:53|[InterCity 147 → · Helsinki Central Railway Station → Tampere Railway Station](<https://www.vr.fi/en>)|39.80|

Пешком 19 декабря 70.3 мин, 20 декабря 50.1 мин.

## Fixed Workflow · 09

helsinki_smoke_01-flash-workflow-09

### Вариант 1 · 448.10 €

ID plan-v1-20-9e41422e3ce349c4 · Q2 0.667 · нижняя граница персонализации 0.786 · показатель ожидания L 386 мин.

|Дата|Время|Событие|€|
|---|---|---|---:|
|19.12|07:04–08:59|[InterCity 164 · Tampere Railway Station → Helsinki Central Railway Station](<https://www.vr.fi/en>)|43.80|
|19.12|08:59–09:09|Пешком до Helsinki City Museum · 914 м|—|
|19.12|09:09–11:00|Без программы · Helsinki City Museum|—|
|19.12|11:00–12:15|[Посещение · Helsinki City Museum](<https://www.helsinginkaupunginmuseo.fi/en/museum/helsinki-city-museum/>)|0.00|
|19.12|12:15–12:21|Пешком до Fazer Café Kluuvikatu · 573 м|—|
|19.12|12:21–12:27|Без программы · Fazer Café Kluuvikatu|—|
|19.12|12:27–13:12|[Питание · Fazer Café Kluuvikatu](<https://www.fazer.fi/fazer-cafe/kahvilat/karl-fazer-cafe/>)|17.60|
|19.12|13:12–13:16|Пешком до Hotel F6 · 365 м|—|
|19.12|13:16–14:00|Без программы · Hotel F6|—|
|19.12|14:00–14:15|[Заселение · Hotel F6](<https://www.booking.com/hotel/fi/f6.ru.html>) · Fabianinkatu 6|224.00|
|19.12|14:15–14:52|Пешком до Cafe Regatta · 3098 м|—|
|19.12|14:52–14:58|Без программы · Cafe Regatta|—|
|19.12|14:58–15:28|[Питание · Cafe Regatta](<https://www.caferegatta.fi/>)|13.30|
|19.12|15:28–16:05|Пешком до Hotel F6 · 3097 м|—|
|19.12|16:05–23:00|Время в доступном номере|—|
|19.12|23:00–07:00 (+1)|[Отдых · Hotel F6](<https://www.booking.com/hotel/fi/f6.ru.html>)|—|
|20.12|07:00–08:44|Время в доступном номере|—|
|20.12|08:44–08:54|Пешком до Ekberg Café · 836 м|—|
|20.12|08:54–09:00|Без программы · Ekberg Café|—|
|20.12|09:00–09:45|[Питание · Ekberg Café](<https://www.ekberg.fi/en/cafe>)|37.80|
|20.12|09:45–09:55|Пешком до Hotel F6 · 835 м|—|
|20.12|09:56–10:11|[Выселение · Hotel F6](<https://www.booking.com/hotel/fi/f6.ru.html>)|—|
|20.12|10:11–10:24|Пешком до Kiasma Museum of Contemporary Art · 1087 м|—|
|20.12|10:24–10:30|Без программы · Kiasma Museum of Contemporary Art|—|
|20.12|10:30–12:00|[Посещение · Kiasma Museum of Contemporary Art](<https://kiasma.fi/en/visitor-information/>)|46.00|
|20.12|12:00–12:12|Пешком до Ekberg Café · 993 м|—|
|20.12|12:12–12:18|Без программы · Ekberg Café|—|
|20.12|12:18–13:03|[Питание · Ekberg Café](<https://www.ekberg.fi/en/cafe>)|37.80|
|20.12|13:03–19:24|Без программы · Ekberg Café|—|
|20.12|19:24–19:34|Пешком до Helsinki Central Railway Station · 900 м|—|
|20.12|19:34–19:40|Без программы · Helsinki Central Railway Station|—|
|20.12|19:40–20:00|[Запас перед отправлением · Helsinki Central Railway Station](<https://www.openstreetmap.org/node/315279616>)|—|
|20.12|20:00–21:53|[InterCity 149 · Helsinki Central Railway Station → Tampere Railway Station](<https://www.vr.fi/en>)|27.80|

Пешком 19 декабря 96.8 мин, 20 декабря 56.6 мин.

### Вариант 2 · 467.60 €

ID plan-v1-24-1773adbac251871b · Q2 0.667 · нижняя граница персонализации 0.769 · показатель ожидания L 112 мин.

|Дата|Время|Событие|€|
|---|---|---|---:|
|19.12|08:04–09:59|[Pendolino 140 · Tampere Railway Station → Helsinki Central Railway Station](<https://www.vr.fi/en>)|37.80|
|19.12|09:59–10:09|Пешком до Helsinki City Museum · 914 м|—|
|19.12|10:09–11:00|Без программы · Helsinki City Museum|—|
|19.12|11:00–12:15|[Посещение · Helsinki City Museum](<https://www.helsinginkaupunginmuseo.fi/en/museum/helsinki-city-museum/>)|0.00|
|19.12|12:15–12:54|Пешком до Cafe Regatta · 3271 м|—|
|19.12|12:54–13:00|Без программы · Cafe Regatta|—|
|19.12|13:00–13:30|[Питание · Cafe Regatta](<https://www.caferegatta.fi/>)|13.30|
|19.12|13:30–14:07|Пешком до Hotel F6 · 3097 м|—|
|19.12|14:08–14:23|[Заселение · Hotel F6](<https://www.booking.com/hotel/fi/f6.ru.html>) · Fabianinkatu 6|224.00|
|19.12|14:23–14:28|Пешком до Cafe Engel · 430 м|—|
|19.12|14:28–14:34|Без программы · Cafe Engel|—|
|19.12|14:34–15:19|[Питание · Cafe Engel](<https://www.cafeengel.fi/>)|35.60|
|19.12|15:19–15:24|Пешком до Hotel F6 · 430 м|—|
|19.12|15:24–23:00|Время в доступном номере|—|
|19.12|23:00–07:00 (+1)|[Отдых · Hotel F6](<https://www.booking.com/hotel/fi/f6.ru.html>)|—|
|20.12|07:00–08:44|Время в доступном номере|—|
|20.12|08:44–08:54|Пешком до Ekberg Café · 836 м|—|
|20.12|08:54–09:00|Без программы · Ekberg Café|—|
|20.12|09:00–09:45|[Питание · Ekberg Café](<https://www.ekberg.fi/en/cafe>)|37.80|
|20.12|09:45–09:55|Пешком до Hotel F6 · 835 м|—|
|20.12|09:55–11:23|Время в доступном номере|—|
|20.12|11:23–11:38|[Выселение · Hotel F6](<https://www.booking.com/hotel/fi/f6.ru.html>)|—|
|20.12|11:38–11:54|Пешком до Oodi Food & Co — first floor · 1399 м|—|
|20.12|11:54–12:00|Без программы · Oodi Food & Co — first floor|—|
|20.12|12:00–12:30|[Питание · Oodi Food & Co — first floor](<https://www.compass-group.fi/en/ravintolat-ja-ruokalistat/food--co/kaupungit/helsinki/oodi/>)|26.00|
|20.12|12:30–12:50|Пешком до Sinebrychoff Art Museum — paid exhibitions · 1701 м|—|
|20.12|12:50–12:56|Без программы · Sinebrychoff Art Museum — paid exhibitions|—|
|20.12|12:56–14:11|[Посещение · Sinebrychoff Art Museum — paid exhibitions](<https://sinebrychoffintaidemuseo.fi/en/opening-hours-tickets-and-getting-here/>)|42.00|
|20.12|14:11–14:43|Пешком до Cafe Regatta · 2680 м|—|
|20.12|14:43–14:49|Без программы · Cafe Regatta|—|
|20.12|14:49–15:19|[Питание · Cafe Regatta](<https://www.caferegatta.fi/>)|13.30|
|20.12|15:19–17:06|Без программы · Cafe Regatta|—|
|20.12|17:06–17:34|Пешком до Helsinki Central Railway Station · 2383 м|—|
|20.12|17:34–17:40|Без программы · Helsinki Central Railway Station|—|
|20.12|17:40–18:00|[Запас перед отправлением · Helsinki Central Railway Station](<https://www.openstreetmap.org/node/315279616>)|—|
|20.12|18:00–19:53|[InterCity 89 · Helsinki Central Railway Station → Tampere Railway Station](<https://www.vr.fi/en>)|37.80|

Пешком 19 декабря 98.2 мин, 20 декабря 118.7 мин.

### Вариант 3 · 469.60 €

ID plan-v1-21-a1574578e3508ba8 · Q2 0.667 · нижняя граница персонализации 0.767 · показатель ожидания L 206 мин.

|Дата|Время|Событие|€|
|---|---|---|---:|
|19.12|08:04–09:59|[Pendolino 140 · Tampere Railway Station → Helsinki Central Railway Station](<https://www.vr.fi/en>)|37.80|
|19.12|09:59–10:09|Пешком до Helsinki City Museum · 914 м|—|
|19.12|10:09–11:00|Без программы · Helsinki City Museum|—|
|19.12|11:00–12:15|[Посещение · Helsinki City Museum](<https://www.helsinginkaupunginmuseo.fi/en/museum/helsinki-city-museum/>)|0.00|
|19.12|12:15–12:54|Пешком до Cafe Regatta · 3271 м|—|
|19.12|12:54–13:00|Без программы · Cafe Regatta|—|
|19.12|13:00–13:30|[Питание · Cafe Regatta](<https://www.caferegatta.fi/>)|13.30|
|19.12|13:30–14:07|Пешком до Hotel F6 · 3097 м|—|
|19.12|14:08–14:23|[Заселение · Hotel F6](<https://www.booking.com/hotel/fi/f6.ru.html>) · Fabianinkatu 6|224.00|
|19.12|14:23–14:28|Пешком до Cafe Engel · 430 м|—|
|19.12|14:28–14:34|Без программы · Cafe Engel|—|
|19.12|14:34–15:19|[Питание · Cafe Engel](<https://www.cafeengel.fi/>)|35.60|
|19.12|15:19–15:24|Пешком до Hotel F6 · 430 м|—|
|19.12|15:24–23:00|Время в доступном номере|—|
|19.12|23:00–07:00 (+1)|[Отдых · Hotel F6](<https://www.booking.com/hotel/fi/f6.ru.html>)|—|
|20.12|07:00–08:44|Время в доступном номере|—|
|20.12|08:44–08:54|Пешком до Ekberg Café · 836 м|—|
|20.12|08:54–09:00|Без программы · Ekberg Café|—|
|20.12|09:00–09:45|[Питание · Ekberg Café](<https://www.ekberg.fi/en/cafe>)|37.80|
|20.12|09:45–09:55|Пешком до Hotel F6 · 835 м|—|
|20.12|09:56–10:11|[Выселение · Hotel F6](<https://www.booking.com/hotel/fi/f6.ru.html>)|—|
|20.12|10:11–10:48|Пешком до Cafe Regatta · 3098 м|—|
|20.12|10:48–10:54|Без программы · Cafe Regatta|—|
|20.12|10:54–11:24|[Питание · Cafe Regatta](<https://www.caferegatta.fi/>)|13.30|
|20.12|11:24–11:49|Пешком до Amos Rex · 2074 м|—|
|20.12|11:49–11:55|Без программы · Amos Rex|—|
|20.12|11:55–13:25|[Посещение · Amos Rex](<https://amosrex.fi/en/visit-us/>)|44.00|
|20.12|13:25–13:31|Пешком до Oodi Food & Co — first floor · 530 м|—|
|20.12|13:31–13:37|Без программы · Oodi Food & Co — first floor|—|
|20.12|13:37–14:07|[Питание · Oodi Food & Co — first floor](<https://www.compass-group.fi/en/ravintolat-ja-ruokalistat/food--co/kaupungit/helsinki/oodi/>)|26.00|
|20.12|14:07–17:28|Без программы · Oodi Food & Co — first floor|—|
|20.12|17:28–17:34|Пешком до Helsinki Central Railway Station · 555 м|—|
|20.12|17:34–17:40|Без программы · Helsinki Central Railway Station|—|
|20.12|17:40–18:00|[Запас перед отправлением · Helsinki Central Railway Station](<https://www.openstreetmap.org/node/315279616>)|—|
|20.12|18:00–19:53|[InterCity 89 · Helsinki Central Railway Station → Tampere Railway Station](<https://www.vr.fi/en>)|37.80|

Пешком 19 декабря 98.2 мин, 20 декабря 95.8 мин.

### Вариант 4 · 503.90 €

ID plan-v1-19-d374027700486673 · Q2 0.667 · нижняя граница персонализации 0.734 · показатель ожидания L 298 мин.

|Дата|Время|Событие|€|
|---|---|---|---:|
|19.12|07:04–08:59|[InterCity 164 · Tampere Railway Station → Helsinki Central Railway Station](<https://www.vr.fi/en>)|43.80|
|19.12|08:59–09:09|Пешком до Helsinki City Museum · 914 м|—|
|19.12|09:09–11:00|Без программы · Helsinki City Museum|—|
|19.12|11:00–12:30|[Посещение · Helsinki City Museum](<https://www.helsinginkaupunginmuseo.fi/en/museum/helsinki-city-museum/>)|0.00|
|19.12|12:30–12:44|Пешком до Ekberg Café · 1191 м|—|
|19.12|12:44–12:50|Без программы · Ekberg Café|—|
|19.12|12:50–13:35|[Питание · Ekberg Café](<https://www.ekberg.fi/en/cafe>)|37.80|
|19.12|13:35–13:45|Пешком до Hotel F6 · 835 м|—|
|19.12|13:45–14:00|Без программы · Hotel F6|—|
|19.12|14:00–14:15|[Заселение · Hotel F6](<https://www.booking.com/hotel/fi/f6.ru.html>) · Fabianinkatu 6|224.00|
|19.12|14:15–14:20|Пешком до Cafe Engel · 430 м|—|
|19.12|14:20–14:26|Без программы · Cafe Engel|—|
|19.12|14:26–15:11|[Питание · Cafe Engel](<https://www.cafeengel.fi/>)|35.60|
|19.12|15:11–15:16|Пешком до Hotel F6 · 430 м|—|
|19.12|15:16–23:00|Время в доступном номере|—|
|19.12|23:00–07:00 (+1)|[Отдых · Hotel F6](<https://www.booking.com/hotel/fi/f6.ru.html>)|—|
|20.12|07:00–08:44|Время в доступном номере|—|
|20.12|08:44–08:54|Пешком до Ekberg Café · 836 м|—|
|20.12|08:54–09:00|Без программы · Ekberg Café|—|
|20.12|09:00–09:45|[Питание · Ekberg Café](<https://www.ekberg.fi/en/cafe>)|37.80|
|20.12|09:45–09:55|Пешком до Hotel F6 · 835 м|—|
|20.12|09:56–10:11|[Выселение · Hotel F6](<https://www.booking.com/hotel/fi/f6.ru.html>)|—|
|20.12|10:11–10:48|Пешком до Cafe Regatta · 3098 м|—|
|20.12|10:48–10:54|Без программы · Cafe Regatta|—|
|20.12|10:54–11:24|[Питание · Cafe Regatta](<https://www.caferegatta.fi/>)|13.30|
|20.12|11:24–11:54|Пешком до Ateneum Art Museum · 2551 м|—|
|20.12|11:54–12:00|Без программы · Ateneum Art Museum|—|
|20.12|12:00–13:30|[Посещение · Ateneum Art Museum](<https://ateneum.fi/en/opening-hours-and-tickets/>)|46.00|
|20.12|13:30–13:40|Пешком до Ekberg Café · 853 м|—|
|20.12|13:40–13:46|Без программы · Ekberg Café|—|
|20.12|13:46–14:31|[Питание · Ekberg Café](<https://www.ekberg.fi/en/cafe>)|37.80|
|20.12|14:31–19:24|Без программы · Ekberg Café|—|
|20.12|19:24–19:34|Пешком до Helsinki Central Railway Station · 900 м|—|
|20.12|19:34–19:40|Без программы · Helsinki Central Railway Station|—|
|20.12|19:40–20:00|[Запас перед отправлением · Helsinki Central Railway Station](<https://www.openstreetmap.org/node/315279616>)|—|
|20.12|20:00–21:53|[InterCity 149 · Helsinki Central Railway Station → Tampere Railway Station](<https://www.vr.fi/en>)|27.80|

Пешком 19 декабря 46.1 мин, 20 декабря 109.5 мин.

## Fixed Workflow · 11

helsinki_smoke_01-flash-workflow-11
