# Четыре поездки из итоговой выдачи

Показательные случаи выбраны после анализа. Везде приведён первый вариант в публичном порядке. Суммы в евро на двоих учитывают политику snapshot. Время местное, отображение до секунды. Между событиями возможны незаполненные промежутки. Ссылка в названии ведёт на источник каталога, проверка доступности сегодня не проводилась. Короткий код пути — начало route_id из route_index.json соответствующего запуска.

## Fixed Workflow · успех с плохой ночью

**hel_test_13-workflow** · Hotel F6 · 376.90 € · ходьба 132.2 мин · U 0.7304 · Q 0.175 · L 529.7 мин.

| Декабрь | Интервал | Событие | ID или путь | Сумма, € |
|---|---|---|---|---:|

| 19 | 07:04:00–08:59:00 | [InterCity 164](https://www.vr.fi/en) | hel_transport_009 | 43.80 |
| 19 | 08:59:00–09:27:39 | Пешком · 28.7 мин ходьбы | route_08617e646d5f |  |
| 19 | 09:28:00–09:58:00 | [Cafe Regatta](https://www.caferegatta.fi/) | hel_food_001 | 13.30 |
| 19 | 09:58:00–10:07:21 | Пешком · 9.4 мин ходьбы | route_abc68220f671 |  |
| 19 | 11:00:00–11:45:00 | [Tram Museum](https://www.helsinginkaupunginmuseo.fi/en/museum/tram-museum/) | hel_place_008 | 0.00 |
| 19 | 11:45:00–12:18:14 | Пешком · 33.2 мин ходьбы | route_3e8a75fb2fd8 |  |
| 19 | 14:00:00–14:15:00 | Заселение · [Hotel F6](https://www.booking.com/hotel/fi/f6.ru.html) | hel_stay_003 | 224.00 |
| 19 | 16:30:00–00:00:00 (+1) | Отдых · [Hotel F6](https://www.booking.com/hotel/fi/f6.ru.html) | hel_stay_003 |  |
| 20 | 00:00:00–00:10:15 | Пешком · 10.3 мин ходьбы | route_5c863c7bdc45 |  |
| 20 | 09:00:00–09:45:00 | [Ekberg Café](https://www.ekberg.fi/en/cafe) | hel_food_002 | 37.80 |
| 20 | 09:45:00–09:55:15 | Пешком · 10.3 мин ходьбы | route_fd42b144bc6d |  |
| 20 | 11:28:00–11:43:00 | Выезд · [Hotel F6](https://www.booking.com/hotel/fi/f6.ru.html) | hel_stay_003 |  |
| 20 | 11:43:00–11:59:56 | Пешком · 16.9 мин ходьбы | route_d83ce3753fbd |  |
| 20 | 12:00:00–12:30:00 | [Oodi Food & Co — first floor](https://www.compass-group.fi/en/ravintolat-ja-ruokalistat/food--co/kaupungit/helsinki/oodi/) | hel_food_005 | 26.00 |
| 20 | 12:30:00–12:47:27 | Пешком · 17.5 мин ходьбы | route_8416507a05c6 |  |
| 20 | 12:48:00–14:03:00 | [Helsinki City Museum](https://www.helsinginkaupunginmuseo.fi/en/museum/helsinki-city-museum/) | hel_place_006 | 0.00 |
| 20 | 14:03:00–14:15:50 | multimodal hsl_1007 · 6.0 мин ходьбы | route_7bc090ace1b0 |  |
| 20 | 16:20:00–16:45:00 | Departure buffer | station_helsinki_kamppi |  |
| 20 | 16:45:00–19:30:00 | [V130](https://www.onnibus.com/) | hel_transport_118 | 19.80 |

Сумма строк каталога 364.70 €. Разница с расчётом за поездку 12.20 € приходится на городской транспорт. Питание оценочное. Номер учтён один раз.

## Single Agent · ответ о междугороднем транспорте

**hel_test_17-single_agent** · Citybox Helsinki · 401.20 € · ходьба 253.0 мин · U 0.7000 · Q 0.667 · L 199.2 мин.

| Декабрь | Интервал | Событие | ID или путь | Сумма, € |
|---|---|---|---|---:|

| 19 | 09:30:00–11:45:00 | [OB3](https://www.onnibus.com/) | hel_transport_099 | 27.00 |
| 19 | 11:45:00–12:08:40 | Пешком · 23.7 мин ходьбы | route_835c7f277724 |  |
| 19 | 12:14:00–13:29:00 | [Theatre Museum (Teatterimuseo)](https://teatterimuseo.fi/en/info/opening-hours/) | hel_place_022 | 32.00 |
| 19 | 13:29:00–13:54:07 | Пешком · 25.1 мин ходьбы | route_ad726aadf8b7 |  |
| 19 | 14:00:00–14:45:00 | [Ekberg Café](https://www.ekberg.fi/en/cafe) | hel_food_002 | 37.80 |
| 19 | 14:45:00–15:12:52 | Пешком · 27.9 мин ходьбы | route_cd7574c67928 |  |
| 19 | 15:13:00–15:33:00 | Заселение · [Citybox Helsinki](https://www.booking.com/hotel/fi/citybox-helsinki.ru.html) | hel_stay_133 | 122.00 |
| 19 | 15:33:00–16:02:39 | Пешком · 29.7 мин ходьбы | route_8c1927fe424d |  |
| 19 | 16:08:00–17:23:00 | [KuuKuu](https://kuukuu.fi/en/home/) | hel_food_009 | 40.00 |
| 19 | 17:23:00–17:52:39 | Пешком · 29.7 мин ходьбы | route_a53cacf75add |  |
| 19 | 22:00:00–07:00:00 (+1) | Отдых · [Citybox Helsinki](https://www.booking.com/hotel/fi/citybox-helsinki.ru.html) | hel_stay_133 |  |
| 20 | 09:36:00–09:54:10 | Пешком · 18.2 мин ходьбы | route_2a113624560b |  |
| 20 | 10:00:00–10:45:00 | [Cafe Engel](https://www.cafeengel.fi/) | hel_food_004 | 35.60 |
| 20 | 10:45:00–11:03:10 | Пешком · 18.2 мин ходьбы | route_ccc3bf699c36 |  |
| 20 | 11:04:00–11:19:00 | Выезд · [Citybox Helsinki](https://www.booking.com/hotel/fi/citybox-helsinki.ru.html) | hel_stay_133 |  |
| 20 | 11:19:00–11:51:31 | Пешком · 32.5 мин ходьбы | route_59eda5c9337b |  |
| 20 | 11:57:00–12:57:00 | [Sinebrychoff Art Museum — paid exhibitions](https://sinebrychoffintaidemuseo.fi/en/opening-hours-tickets-and-getting-here/) | hel_place_005 | 42.00 |
| 20 | 12:57:00–13:24:17 | Пешком · 27.3 мин ходьбы | route_5f9194630f53 |  |
| 20 | 13:30:00–14:30:00 | [Kolme Kruunua](https://www.kolmekruunua.fi/en) | hel_food_008 | 45.00 |
| 20 | 17:44:00–18:04:49 | Пешком · 20.8 мин ходьбы | route_e941fcd30438 |  |
| 20 | 18:10:00–18:35:00 | Departure buffer | station_helsinki_kamppi |  |
| 20 | 18:35:00–20:50:00 | [OB3](https://www.onnibus.com/) | hel_transport_120 | 19.80 |

Сумма строк каталога 401.20 €. Разница с расчётом за поездку 0.00 € приходится на городской транспорт. Питание оценочное. Номер учтён один раз.

## Simple MAS · корректировка ужина

**hel_test_02-mas** · Citybox Helsinki · 403.20 € · ходьба 161.9 мин · U 0.7990 · Q 0.667 · L 133.6 мин.

| Декабрь | Интервал | Событие | ID или путь | Сумма, € |
|---|---|---|---|---:|

| 19 | 07:00:00–09:40:00 | [V130](https://www.onnibus.com/) | hel_transport_097 | 21.80 |
| 19 | 09:40:00–09:50:12 | Пешком · 10.2 мин ходьбы | route_771668744762 |  |
| 19 | 10:00:00–10:45:00 | [Oodi Food & Co — first floor](https://www.compass-group.fi/en/ravintolat-ja-ruokalistat/food--co/kaupungit/helsinki/oodi/) | hel_food_005 | 26.00 |
| 19 | 10:45:00–10:49:41 | Пешком · 4.7 мин ходьбы | route_e329f9202279 |  |
| 19 | 10:55:00–12:25:00 | [Kiasma Museum of Contemporary Art](https://kiasma.fi/en/visitor-information/) | hel_place_002 | 46.00 |
| 19 | 12:25:00–12:46:25 | Пешком · 21.4 мин ходьбы | route_9d50baa28a78 |  |
| 19 | 15:00:00–15:20:00 | Заселение · [Citybox Helsinki](https://www.booking.com/hotel/fi/citybox-helsinki.ru.html) | hel_stay_133 | 122.00 |
| 19 | 15:20:00–15:39:12 | Пешком · 19.2 мин ходьбы | route_7a1c11a0d149 |  |
| 19 | 15:45:00–16:45:00 | [Savotta](https://ravintolasavotta.fi/en/info/) | hel_food_006 | 59.80 |
| 19 | 16:45:00–17:04:12 | Пешком · 19.2 мин ходьбы | route_7d7ab2b9f685 |  |
| 19 | 22:00:00–07:00:00 (+1) | Отдых · [Citybox Helsinki](https://www.booking.com/hotel/fi/citybox-helsinki.ru.html) | hel_stay_133 |  |
| 20 | 08:27:00–08:54:52 | Пешком · 27.9 мин ходьбы | route_22a5bce2b86c |  |
| 20 | 09:00:00–09:45:00 | [Ekberg Café](https://www.ekberg.fi/en/cafe) | hel_food_002 | 37.80 |
| 20 | 09:45:00–10:12:52 | Пешком · 27.9 мин ходьбы | route_5ed1d9043330 |  |
| 20 | 11:14:00–11:34:00 | Выезд · [Citybox Helsinki](https://www.booking.com/hotel/fi/citybox-helsinki.ru.html) | hel_stay_133 |  |
| 20 | 11:34:00–11:54:46 | Пешком · 20.8 мин ходьбы | route_66a6f22a3814 |  |
| 20 | 12:00:00–12:45:00 | [Oodi Food & Co — first floor](https://www.compass-group.fi/en/ravintolat-ja-ruokalistat/food--co/kaupungit/helsinki/oodi/) | hel_food_005 | 26.00 |
| 20 | 12:45:00–12:51:21 | Пешком · 6.4 мин ходьбы | route_fbb13ae28c8d |  |
| 20 | 12:57:00–14:27:00 | [Amos Rex](https://amosrex.fi/en/visit-us/) | hel_place_003 | 44.00 |
| 20 | 16:05:00–16:09:15 | Пешком · 4.3 мин ходьбы | route_10a449509a52 |  |
| 20 | 16:15:00–16:45:00 | Departure buffer | station_helsinki_kamppi |  |
| 20 | 16:45:00–19:30:00 | [V130](https://www.onnibus.com/) | hel_transport_118 | 19.80 |

Сумма строк каталога 403.20 €. Разница с расчётом за поездку 0.00 € приходится на городской транспорт. Питание оценочное. Номер учтён один раз.

## Blackboard MAS · отмена или короткая прогулка

**hel_test_08-blackboard** · Citybox Helsinki · 327.00 € · ходьба 207.5 мин · U 0.8422 · Q 0.667 · L 96.5 мин.

| Декабрь | Интервал | Событие | ID или путь | Сумма, € |
|---|---|---|---|---:|

| 19 | 08:30:00–11:15:00 | [V130](https://www.onnibus.com/) | hel_transport_098 | 23.80 |
| 19 | 11:15:00–11:30:52 | Пешком · 15.9 мин ходьбы | route_14739962735b |  |
| 19 | 11:36:00–12:21:00 | [Market Square — Kauppatori](https://helsingintorit.fi/en/market-squares/) | hel_place_032 | 0.00 |
| 19 | 12:21:00–12:25:37 | Пешком · 4.6 мин ходьбы | route_1a34b082ec0d |  |
| 19 | 12:31:00–13:16:00 | [Fazer Café Kluuvikatu](https://www.fazer.fi/fazer-cafe/kahvilat/karl-fazer-cafe/) | hel_food_003 | 17.60 |
| 19 | 13:16:00–13:35:10 | Пешком · 19.2 мин ходьбы | route_bda1c32782fd |  |
| 19 | 15:00:00–15:20:00 | Заселение · [Citybox Helsinki](https://www.booking.com/hotel/fi/citybox-helsinki.ru.html) | hel_stay_133 | 122.00 |
| 19 | 15:20:00–15:49:32 | multimodal hsl_1003 · 6.8 мин ходьбы | route_7b5850740210 |  |
| 19 | 15:55:00–16:40:00 | [Kaivopuisto Park](https://www.myhelsinki.fi/places/kaivopuisto-park/) | hel_place_028 | 0.00 |
| 19 | 16:40:00–17:24:24 | Пешком · 44.4 мин ходьбы | route_48c33a9c9268 |  |
| 19 | 17:30:00–18:30:00 | [Hietaranta Beach — outdoor shore](https://www.hel.fi/en/culture-and-leisure/outdoor-activities-parks-and-nature-destinations/public-beaches/helsinkis-public-beaches/hietaranta-beach) | hel_place_031 | 0.00 |
| 19 | 18:30:00–19:10:06 | Пешком · 40.1 мин ходьбы | route_814d177d4b17 |  |
| 19 | 19:16:00–20:01:00 | [Allas Café & Terrace](https://www.allasrestaurants.fi/info/) | hel_food_026 | 50.00 |
| 19 | 20:01:00–20:24:44 | Пешком · 23.7 мин ходьбы | route_eb911aab3fc6 |  |
| 19 | 23:00:00–07:00:00 (+1) | Отдых · [Citybox Helsinki](https://www.booking.com/hotel/fi/citybox-helsinki.ru.html) | hel_stay_133 |  |
| 20 | 09:11:00–09:31:00 | Выезд · [Citybox Helsinki](https://www.booking.com/hotel/fi/citybox-helsinki.ru.html) | hel_stay_133 |  |
| 20 | 09:31:00–09:54:41 | Пешком · 23.7 мин ходьбы | route_d52bd3271fba |  |
| 20 | 10:00:00–10:45:00 | Scandinavia Cafe | hel_food_030 | 40.00 |
| 20 | 10:45:00–10:51:25 | Пешком · 6.4 мин ходьбы | route_f7965c9954ef |  |
| 20 | 11:00:00–12:15:00 | [Helsinki City Museum](https://www.helsinginkaupunginmuseo.fi/en/museum/helsinki-city-museum/) | hel_place_006 | 0.00 |
| 20 | 12:15:00–12:29:12 | Пешком · 14.2 мин ходьбы | route_3c8dc5b48404 |  |
| 20 | 12:35:00–13:20:00 | [Ekberg Café](https://www.ekberg.fi/en/cafe) | hel_food_002 | 37.80 |
| 20 | 14:51:00–14:59:28 | Пешком · 8.5 мин ходьбы | route_a5f026b51b2f |  |
| 20 | 15:05:00–15:25:00 | Departure buffer | station_helsinki_kamppi |  |
| 20 | 15:25:00–17:40:00 | [OB3](https://www.onnibus.com/) | hel_transport_116 | 23.60 |

Сумма строк каталога 314.80 €. Разница с расчётом за поездку 12.20 € приходится на городской транспорт. Питание оценочное. Номер учтён один раз.
