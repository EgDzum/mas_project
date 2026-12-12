# TASK_24. Полные контрольные путешествия

Все решения для продолжения подготовлены вручную для ScriptedClient. Время местное, Europe/Helsinki. Цены показаны за двоих в EUR, проживание начислено один раз при заселении. Прочерк означает отсутствие отдельного начисления. Все городские участки пешие. В таблицах указаны полные идентификаторы RouteStore. Промежутки между событиями свободны по формальной модели, доступ к помещению в эти промежутки не подтверждён.

## Восстановление · индекс 0

Итого 401.20 EUR. Ходьба 65.07 мин. Snapshot пройден. Строгая проверка не пройдена. В итоговой выдаче — да.

|Событие|Дата|Время|Мин|Тип|Название или путь|Ссылка|EUR|
|---|---|---|---:|---|---|---|---:|
|e01|19.12|03:50–06:33|163|transport|Night train 262 → Commuter train Z|`hel_transport_004`|27.80|
|e02|19.12|06:33–06:42|9|transfer|station_helsinki_central → hel_place_007|`route_45a316735b50b1d8ad686cfe3077c4c2cc3f94b7af4d25158538d082a6848061`|—|
|e03|19.12|11:00–12:00|60|visit|Villa Hakasalmi|`hel_place_007`|34.00|
|e04|19.12|12:00–12:16|16|transfer|hel_place_007 → hel_food_002|`route_986f1d9f2b0c336a4cd6d5e38dccc4634eb9c83dd87a9b24cb7256f1c43012ef`|—|
|e05|19.12|12:22–13:07|45|meal|Ekberg Café|`hel_food_002`|37.80|
|e06|19.12|13:07–13:17|10|transfer|hel_food_002 → hel_stay_loc_003|`route_22136cfba5f1ab1d0a9775e6fe7bb5e8c1ab7e85624bdc560b39fd7ef285718d`|—|
|e07|19.12|14:00–14:10|10|check_in|check in|`hel_stay_003`|224.00|
|e08|19.12|23:00–05:00 (+1)|360|rest|rest|`hel_stay_003`|—|
|e09|20.12|05:00–05:03|3|transfer|hel_stay_loc_003 → hel_place_016|`route_5fc4b8c60ccf1641970da291a12bf6d63273bb2447944b223a3691aa9d1a9593`|—|
|e10|20.12|10:00–10:45|45|visit|Old Market Hall|`hel_place_016`|0.00|
|e11|20.12|10:45–10:48|3|transfer|hel_place_016 → hel_stay_loc_003|`route_a278f7e67ae15207ca7aa224f79db43db47a23b13e904ecd3f5d2d5dc0479ee9`|—|
|e12|20.12|10:49–10:59|10|check_out|check out|`hel_stay_003`|—|
|e13|20.12|10:59–11:09|10|transfer|hel_stay_loc_003 → hel_food_002|`route_8995becb105f9bad63059533107aa53432e9277c974793ff511171188e460749`|—|
|e14|20.12|11:15–12:00|45|meal|Ekberg Café|`hel_food_002`|37.80|
|e15|20.12|12:00–12:10|10|transfer|hel_food_002 → station_helsinki_central|`route_4df9f5e2db49c0c639e3c9ef942e8f9a696e3abcfe94211272ea5f8c00118541`|—|
|e16|20.12|14:40–15:00|20|buffer|Departure buffer|`station_helsinki_central`|—|
|e17|20.12|15:00–16:53|113|transport|InterCity 151|`hel_transport_069`|39.80|

## TASK_22 · индекс 0

Итого 444.60 EUR. Ходьба 49.50 мин. Snapshot пройден. Строгая проверка не пройдена. В итоговой выдаче — нет.

|Событие|Дата|Время|Мин|Тип|Название или путь|Ссылка|EUR|
|---|---|---|---:|---|---|---|---:|
|e01|19.12|06:35–08:49|134|transport|Commuter train R|`hel_transport_008`|36.60|
|e02|19.12|08:49–08:59|10|transfer|station_helsinki_central → hel_food_002|`route_18558799871794d737d01f0b560a68c8fb09fccdb719b316b728bb8a61e520b6`|—|
|e03|19.12|09:05–09:50|45|meal|Ekberg Café|`hel_food_002`|37.80|
|e04|19.12|09:50–10:00|10|transfer|hel_food_002 → hel_place_001|`route_86c7bc8a6bb6b81ba46a64d1a0a6b90b38fd0867c000b9b93cae33d1cbe82274`|—|
|e05|19.12|10:06–11:36|90|visit|Ateneum Art Museum|`hel_place_001`|46.00|
|e06|19.12|11:36–11:44|8|transfer|hel_place_001 → hel_stay_loc_003|`route_4a2bf33e46b0f92c02fc64fb0456a1dca9a021dfe795963b20fd0a151df92849`|—|
|e07|19.12|14:00–14:10|10|check_in|check in|`hel_stay_003`|224.00|
|e08|19.12|23:00–05:00 (+1)|360|rest|rest|`hel_stay_003`|—|
|e09|20.12|09:40–09:50|10|check_out|check out|`hel_stay_003`|—|
|e10|20.12|09:50–09:54|4|transfer|hel_stay_loc_003 → hel_food_003|`route_5ddef810c5166c6d7dea43429a787ba21d2bf9069a62906ffecfd58fd9fe4a4b`|—|
|e11|20.12|10:00–10:45|45|meal|Fazer Café Kluuvikatu|`hel_food_003`|17.60|
|e12|20.12|10:45–10:56|11|transfer|hel_food_003 → hel_place_002|`route_f1f7d00a4a3aa21487d6c3cb36747ea6017db5d2944896ed4475bc817a3eb38b`|—|
|e13|20.12|11:02–12:32|90|visit|Kiasma Museum of Contemporary Art|`hel_place_002`|46.00|
|e14|20.12|12:32–12:36|4|transfer|hel_place_002 → station_helsinki_central|`route_82064ac2de3ed43a298dc30415f49a76928a8734ae3085818241751dd98eaefd`|—|
|e15|20.12|16:50–17:10|20|buffer|Departure buffer|`station_helsinki_central`|—|
|e16|20.12|17:10–19:25|135|transport|Commuter train R|`hel_transport_076`|36.60|

## TASK_22 · индекс 1

Итого 286.80 EUR. Ходьба 75.14 мин. Snapshot пройден. Строгая проверка не пройдена. В итоговой выдаче — нет.

|Событие|Дата|Время|Мин|Тип|Название или путь|Ссылка|EUR|
|---|---|---|---:|---|---|---|---:|
|e01|19.12|07:04–08:59|115|transport|InterCity 164|`hel_transport_009`|43.80|
|e02|19.12|08:59–09:08|9|transfer|station_helsinki_central → hel_food_004|`route_661e5908c7a30d750d8430a7944b64b5d5875fa3ab724a3ce27bc28b2a2d06c7`|—|
|e03|19.12|09:14–09:59|45|meal|Cafe Engel|`hel_food_004`|35.60|
|e04|19.12|09:59–10:00|1|transfer|hel_food_004 → hel_place_006|`route_b2565f2e9e5f6df75375555c21144b4f2d2901342d0dc37db8015c948d035aca`|—|
|e05|19.12|11:00–12:15|75|visit|Helsinki City Museum|`hel_place_006`|0.00|
|e06|19.12|12:15–12:34|19|transfer|hel_place_006 → hel_stay_loc_011|`route_df883dcd46332b13193f8356d11d0d964f647dde0981777e3092c33f470b2ace`|—|
|e07|19.12|15:00–15:10|10|check_in|check in|`hel_stay_133`|122.00|
|e08|19.12|23:00–05:00 (+1)|360|rest|rest|`hel_stay_133`|—|
|e09|20.12|09:25–09:35|10|check_out|check out|`hel_stay_133`|—|
|e10|20.12|09:35–09:54|19|transfer|hel_stay_loc_011 → hel_food_003|`route_c6b36db06dedeb023d2d769c225466596fa0eef6a4b49449f646906cea18341b`|—|
|e11|20.12|10:00–10:45|45|meal|Fazer Café Kluuvikatu|`hel_food_003`|17.60|
|e12|20.12|10:45–11:00|15|transfer|hel_food_003 → hel_place_007|`route_012a179d61dcd6754f3b6d8adfb7bf1863dbc0126154ca04d5211e86859553d0`|—|
|e13|20.12|11:06–12:06|60|visit|Villa Hakasalmi|`hel_place_007`|34.00|
|e14|20.12|12:06–12:15|9|transfer|hel_place_007 → station_helsinki_central|`route_061a39e5c0b89b9a4be9d5b067cb0a074ebdc3ecdae94c726b48a8e5d51656c3`|—|
|e15|20.12|18:40–19:00|20|buffer|Departure buffer|`station_helsinki_central`|—|
|e16|20.12|19:00–20:53|113|transport|InterCity 181|`hel_transport_080`|33.80|

## TASK_22 · индекс 2

Итого 450.60 EUR. Ходьба 60.39 мин. Snapshot пройден. Строгая проверка не пройдена. В итоговой выдаче — нет.

|Событие|Дата|Время|Мин|Тип|Название или путь|Ссылка|EUR|
|---|---|---|---:|---|---|---|---:|
|e01|19.12|06:35–08:49|134|transport|Commuter train R|`hel_transport_008`|36.60|
|e02|19.12|08:49–08:59|10|transfer|station_helsinki_central → hel_food_002|`route_18558799871794d737d01f0b560a68c8fb09fccdb719b316b728bb8a61e520b6`|—|
|e03|19.12|09:05–09:50|45|meal|Ekberg Café|`hel_food_002`|37.80|
|e04|19.12|09:50–10:06|16|transfer|hel_food_002 → hel_place_007|`route_f7fcba2f23de3254f58be37fc96ecf3761c42cd6c8a3e83d0c2c534cbe837623`|—|
|e05|19.12|11:00–12:00|60|visit|Villa Hakasalmi|`hel_place_007`|34.00|
|e06|19.12|12:00–12:17|17|transfer|hel_place_007 → hel_stay_loc_003|`route_233440f097a7df8d4be390f33d144411472855098acbfbf20ef7d9b8966fa5dc`|—|
|e07|19.12|14:00–14:10|10|check_in|check in|`hel_stay_003`|224.00|
|e08|19.12|23:00–05:00 (+1)|360|rest|rest|`hel_stay_003`|—|
|e09|20.12|09:39–09:49|10|check_out|check out|`hel_stay_003`|—|
|e10|20.12|09:49–09:54|5|transfer|hel_stay_loc_003 → hel_food_004|`route_7849332a68144632b650abed4dd5a6280d8d01de7e8285004d4c71106f84ecd1`|—|
|e11|20.12|10:00–10:45|45|meal|Cafe Engel|`hel_food_004`|35.60|
|e12|20.12|10:45–10:52|7|transfer|hel_food_004 → hel_place_001|`route_b6e58373b87e435ba2d370feccbfde03f59c1aed54ac3637ef020bc383acf4be`|—|
|e13|20.12|10:58–12:28|90|visit|Ateneum Art Museum|`hel_place_001`|46.00|
|e14|20.12|12:28–12:30|2|transfer|hel_place_001 → station_helsinki_central|`route_f540d6812bd4f58342b2de86114a0c384b3830ae7770bd5b95fa83bf5aaa6f5f`|—|
|e15|20.12|16:50–17:10|20|buffer|Departure buffer|`station_helsinki_central`|—|
|e16|20.12|17:10–19:25|135|transport|Commuter train R|`hel_transport_076`|36.60|

## TASK_22 · индекс 3

Итого 342.80 EUR. Ходьба 74.78 мин. Snapshot пройден. Строгая проверка не пройдена. В итоговой выдаче — нет.

|Событие|Дата|Время|Мин|Тип|Название или путь|Ссылка|EUR|
|---|---|---|---:|---|---|---|---:|
|e01|19.12|07:04–08:59|115|transport|InterCity 164|`hel_transport_009`|43.80|
|e02|19.12|08:59–09:05|6|transfer|station_helsinki_central → hel_food_003|`route_2efd921e70f51dc0b23b3a1e90ac3e994831007300e169a33d3c7c5121a00019`|—|
|e03|19.12|09:11–09:56|45|meal|Fazer Café Kluuvikatu|`hel_food_003`|17.60|
|e04|19.12|09:56–10:07|11|transfer|hel_food_003 → hel_place_002|`route_759fa03724eda8fb67c890f5e568451bbf8b2740fca9202312ce156d8a9047a2`|—|
|e05|19.12|10:13–11:43|90|visit|Kiasma Museum of Contemporary Art|`hel_place_002`|46.00|
|e06|19.12|11:43–12:04|21|transfer|hel_place_002 → hel_stay_loc_011|`route_53ac4e66544e6298f966362310c96d6ea4d993231758677e9b8e3df2b83d5112`|—|
|e07|19.12|15:00–15:10|10|check_in|check in|`hel_stay_133`|122.00|
|e08|19.12|23:00–05:00 (+1)|360|rest|rest|`hel_stay_133`|—|
|e09|20.12|09:26–09:36|10|check_out|check out|`hel_stay_133`|—|
|e10|20.12|09:36–09:54|18|transfer|hel_stay_loc_011 → hel_food_004|`route_2a113624560b001dd82a6d2db12f2f607f81937db10185ad8ea613e1f1927dee`|—|
|e11|20.12|10:00–10:45|45|meal|Cafe Engel|`hel_food_004`|35.60|
|e12|20.12|10:45–10:57|12|transfer|hel_food_004 → hel_place_003|`route_1ec553e38571769c6f4dec060ee84949540cf0c742cdbf68fc71de06bc24d426`|—|
|e13|20.12|11:03–12:33|90|visit|Amos Rex|`hel_place_003`|44.00|
|e14|20.12|12:33–12:37|4|transfer|hel_place_003 → station_helsinki_central|`route_144063df7acbd47f9fba257b91fa3d5ed609399c8a95304c721536e0ea9d4d29`|—|
|e15|20.12|18:40–19:00|20|buffer|Departure buffer|`station_helsinki_central`|—|
|e16|20.12|19:00–20:53|113|transport|InterCity 181|`hel_transport_080`|33.80|

## TASK_22 · индекс 4

Итого 416.60 EUR. Ходьба 40.36 мин. Snapshot пройден. Строгая проверка не пройдена. В итоговой выдаче — да.

|Событие|Дата|Время|Мин|Тип|Название или путь|Ссылка|EUR|
|---|---|---|---:|---|---|---|---:|
|e01|19.12|06:35–08:49|134|transport|Commuter train R|`hel_transport_008`|36.60|
|e02|19.12|08:49–08:58|9|transfer|station_helsinki_central → hel_food_004|`route_73274c55f4a56aa65425586f63ebf8034be67fbd250d1172d9040e1441d9e84e`|—|
|e03|19.12|09:04–09:49|45|meal|Cafe Engel|`hel_food_004`|35.60|
|e04|19.12|09:49–09:50|1|transfer|hel_food_004 → hel_place_006|`route_93dbc75dda375a861199596c91b6cc340826137b5d3ba3a5fae3eaca789b53e2`|—|
|e05|19.12|11:00–12:15|75|visit|Helsinki City Museum|`hel_place_006`|0.00|
|e06|19.12|12:15–12:21|6|transfer|hel_place_006 → hel_stay_loc_003|`route_d9431ce7f558aa82a5e118f22ee82ec727602c89a2f7b8a7dc273ef7e221a3dc`|—|
|e07|19.12|14:00–14:10|10|check_in|check in|`hel_stay_003`|224.00|
|e08|19.12|23:00–05:00 (+1)|360|rest|rest|`hel_stay_003`|—|
|e09|20.12|08:34–08:44|10|check_out|check out|`hel_stay_003`|—|
|e10|20.12|08:44–08:54|10|transfer|hel_stay_loc_003 → hel_food_002|`route_4c5f69c1d1c953b0d6e5c9f72c99ef148d25b4c657ac7a896deda95f88eec5e4`|—|
|e11|20.12|09:00–09:45|45|meal|Ekberg Café|`hel_food_002`|37.80|
|e12|20.12|09:45–09:55|10|transfer|hel_food_002 → hel_place_001|`route_da9e21bf9f7dff4a010f9d2210ee0d85a6782a54c1b1eb25d541a687f1d8652d`|—|
|e13|20.12|10:01–11:31|90|visit|Ateneum Art Museum|`hel_place_001`|46.00|
|e14|20.12|11:31–11:33|2|transfer|hel_place_001 → station_helsinki_central|`route_53c3adce8beb99bac85a3957e7e9dbf1f1cc35c031abff49fc9a249c4acf186b`|—|
|e15|20.12|16:50–17:10|20|buffer|Departure buffer|`station_helsinki_central`|—|
|e16|20.12|17:10–19:25|135|transport|Commuter train R|`hel_transport_076`|36.60|

## TASK_22 · индекс 5

Итого 345.00 EUR. Ходьба 70.82 мин. Snapshot пройден. Строгая проверка не пройдена. В итоговой выдаче — нет.

|Событие|Дата|Время|Мин|Тип|Название или путь|Ссылка|EUR|
|---|---|---|---:|---|---|---|---:|
|e01|19.12|07:04–08:59|115|transport|InterCity 164|`hel_transport_009`|43.80|
|e02|19.12|08:59–09:09|10|transfer|station_helsinki_central → hel_food_002|`route_bfe7fa38db2e8364893bb020326ea9469b352ea32fdc2313dc40162d5b896f6d`|—|
|e03|19.12|09:15–10:00|45|meal|Ekberg Café|`hel_food_002`|37.80|
|e04|19.12|10:00–10:10|10|transfer|hel_food_002 → hel_place_003|`route_2672623f6246b0d88bd82d79d708fb26e5081f6c48ff5fb09a5e8cfd39f58d6e`|—|
|e05|19.12|11:00–12:30|90|visit|Amos Rex|`hel_place_003`|44.00|
|e06|19.12|12:30–12:52|22|transfer|hel_place_003 → hel_stay_loc_011|`route_1e6adf7e0c267e82e5a008d9e10e6db835f94e6d8b175107679e4b43bef472a6`|—|
|e07|19.12|15:00–15:10|10|check_in|check in|`hel_stay_133`|122.00|
|e08|19.12|23:00–05:00 (+1)|360|rest|rest|`hel_stay_133`|—|
|e09|20.12|09:25–09:35|10|check_out|check out|`hel_stay_133`|—|
|e10|20.12|09:35–09:54|19|transfer|hel_stay_loc_011 → hel_food_003|`route_c6b36db06dedeb023d2d769c225466596fa0eef6a4b49449f646906cea18341b`|—|
|e11|20.12|10:00–10:45|45|meal|Fazer Café Kluuvikatu|`hel_food_003`|17.60|
|e12|20.12|10:45–10:49|4|transfer|hel_food_003 → hel_place_001|`route_f95638f58436af5584623cf745b5b9d8f1ac9efeb6e3f75130e201e5787a63d1`|—|
|e13|20.12|10:55–12:25|90|visit|Ateneum Art Museum|`hel_place_001`|46.00|
|e14|20.12|12:25–12:27|2|transfer|hel_place_001 → station_helsinki_central|`route_42f688177077208a8784faed7060967fd282e0b1fdfc92dfb5684f90ec4df718`|—|
|e15|20.12|18:40–19:00|20|buffer|Departure buffer|`station_helsinki_central`|—|
|e16|20.12|19:00–20:53|113|transport|InterCity 181|`hel_transport_080`|33.80|

## TASK_22 · индекс 6

Итого 442.40 EUR. Ходьба 43.45 мин. Snapshot пройден. Строгая проверка не пройдена. В итоговой выдаче — нет.

|Событие|Дата|Время|Мин|Тип|Название или путь|Ссылка|EUR|
|---|---|---|---:|---|---|---|---:|
|e01|19.12|06:35–08:49|134|transport|Commuter train R|`hel_transport_008`|36.60|
|e02|19.12|08:49–08:55|6|transfer|station_helsinki_central → hel_food_003|`route_f5224b417c612f06240a7ea381a3813e0250c96d2436dc5af2b5fae6d783b901`|—|
|e03|19.12|09:01–09:46|45|meal|Fazer Café Kluuvikatu|`hel_food_003`|17.60|
|e04|19.12|09:46–09:50|4|transfer|hel_food_003 → hel_place_001|`route_011a6d089650a04c56bc68ec6f55d593d6573e9530438d9d885987f447317a04`|—|
|e05|19.12|10:00–11:30|90|visit|Ateneum Art Museum|`hel_place_001`|46.00|
|e06|19.12|11:30–11:38|8|transfer|hel_place_001 → hel_stay_loc_003|`route_333d71dc3cee1928136a558b7766747e9a41eee51ced8276d405384e391c99da`|—|
|e07|19.12|14:00–14:10|10|check_in|check in|`hel_stay_003`|224.00|
|e08|19.12|23:00–05:00 (+1)|360|rest|rest|`hel_stay_003`|—|
|e09|20.12|09:39–09:49|10|check_out|check out|`hel_stay_003`|—|
|e10|20.12|09:49–09:54|5|transfer|hel_stay_loc_003 → hel_food_004|`route_7849332a68144632b650abed4dd5a6280d8d01de7e8285004d4c71106f84ecd1`|—|
|e11|20.12|10:00–10:45|45|meal|Cafe Engel|`hel_food_004`|35.60|
|e12|20.12|10:45–10:58|13|transfer|hel_food_004 → hel_place_002|`route_96d10585fba265d7103356308b54ce5327114f3d7f0eded35c73a23e5f222bde`|—|
|e13|20.12|11:04–12:34|90|visit|Kiasma Museum of Contemporary Art|`hel_place_002`|46.00|
|e14|20.12|12:34–12:38|4|transfer|hel_place_002 → station_helsinki_central|`route_a2251f8108b3f2b3504b68b7e3f7e46a129efeb46fd8f88dd0c289a5a7b28b74`|—|
|e15|20.12|16:50–17:10|20|buffer|Departure buffer|`station_helsinki_central`|—|
|e16|20.12|17:10–19:25|135|transport|Commuter train R|`hel_transport_076`|36.60|

## TASK_22 · индекс 7

Итого 307.00 EUR. Ходьба 90.67 мин. Snapshot пройден. Строгая проверка не пройдена. В итоговой выдаче — нет.

|Событие|Дата|Время|Мин|Тип|Название или путь|Ссылка|EUR|
|---|---|---|---:|---|---|---|---:|
|e01|19.12|07:04–08:59|115|transport|InterCity 164|`hel_transport_009`|43.80|
|e02|19.12|08:59–09:09|10|transfer|station_helsinki_central → hel_food_002|`route_bfe7fa38db2e8364893bb020326ea9469b352ea32fdc2313dc40162d5b896f6d`|—|
|e03|19.12|09:15–10:00|45|meal|Ekberg Café|`hel_food_002`|37.80|
|e04|19.12|10:00–10:14|14|transfer|hel_food_002 → hel_place_006|`route_628bf913bd37a9101c1618a23939f3008acd1b05fa699015d0b955a38424f49f`|—|
|e05|19.12|11:00–12:15|75|visit|Helsinki City Museum|`hel_place_006`|0.00|
|e06|19.12|12:15–12:34|19|transfer|hel_place_006 → hel_stay_loc_011|`route_df883dcd46332b13193f8356d11d0d964f647dde0981777e3092c33f470b2ace`|—|
|e07|19.12|15:00–15:10|10|check_in|check in|`hel_stay_133`|122.00|
|e08|19.12|23:00–05:00 (+1)|360|rest|rest|`hel_stay_133`|—|
|e09|20.12|09:26–09:36|10|check_out|check out|`hel_stay_133`|—|
|e10|20.12|09:36–09:54|18|transfer|hel_stay_loc_011 → hel_food_004|`route_2a113624560b001dd82a6d2db12f2f607f81937db10185ad8ea613e1f1927dee`|—|
|e11|20.12|10:00–10:45|45|meal|Cafe Engel|`hel_food_004`|35.60|
|e12|20.12|10:45–11:03|18|transfer|hel_food_004 → hel_place_007|`route_c1b11997845cead589f5313932ebeaa2774e01a7cbc654217290865da030f91d`|—|
|e13|20.12|11:09–12:09|60|visit|Villa Hakasalmi|`hel_place_007`|34.00|
|e14|20.12|12:09–12:18|9|transfer|hel_place_007 → station_helsinki_central|`route_f591d827f05cfbb443cb55deee1d16ccbb07de60af88656b200805ccd5b0bdce`|—|
|e15|20.12|18:40–19:00|20|buffer|Departure buffer|`station_helsinki_central`|—|
|e16|20.12|19:00–20:53|113|transport|InterCity 181|`hel_transport_080`|33.80|

## TASK_22 · индекс 8

Итого 430.40 EUR. Ходьба 57.12 мин. Snapshot пройден. Строгая проверка не пройдена. В итоговой выдаче — да.

|Событие|Дата|Время|Мин|Тип|Название или путь|Ссылка|EUR|
|---|---|---|---:|---|---|---|---:|
|e01|19.12|06:35–08:49|134|transport|Commuter train R|`hel_transport_008`|36.60|
|e02|19.12|08:49–08:58|9|transfer|station_helsinki_central → hel_food_004|`route_73274c55f4a56aa65425586f63ebf8034be67fbd250d1172d9040e1441d9e84e`|—|
|e03|19.12|09:04–09:49|45|meal|Cafe Engel|`hel_food_004`|35.60|
|e04|19.12|09:49–10:07|18|transfer|hel_food_004 → hel_place_007|`route_6aeb1f653140a85198eb27ab7c0bb8490693baf1b040d57651f986582ab1b5c7`|—|
|e05|19.12|11:00–12:00|60|visit|Villa Hakasalmi|`hel_place_007`|34.00|
|e06|19.12|12:00–12:17|17|transfer|hel_place_007 → hel_stay_loc_003|`route_233440f097a7df8d4be390f33d144411472855098acbfbf20ef7d9b8966fa5dc`|—|
|e07|19.12|14:00–14:10|10|check_in|check in|`hel_stay_003`|224.00|
|e08|19.12|23:00–05:00 (+1)|360|rest|rest|`hel_stay_003`|—|
|e09|20.12|09:40–09:50|10|check_out|check out|`hel_stay_003`|—|
|e10|20.12|09:50–09:54|4|transfer|hel_stay_loc_003 → hel_food_003|`route_5ddef810c5166c6d7dea43429a787ba21d2bf9069a62906ffecfd58fd9fe4a4b`|—|
|e11|20.12|10:00–10:45|45|meal|Fazer Café Kluuvikatu|`hel_food_003`|17.60|
|e12|20.12|10:45–10:49|4|transfer|hel_food_003 → hel_place_001|`route_f95638f58436af5584623cf745b5b9d8f1ac9efeb6e3f75130e201e5787a63d1`|—|
|e13|20.12|10:55–12:25|90|visit|Ateneum Art Museum|`hel_place_001`|46.00|
|e14|20.12|12:25–12:27|2|transfer|hel_place_001 → station_helsinki_central|`route_42f688177077208a8784faed7060967fd282e0b1fdfc92dfb5684f90ec4df718`|—|
|e15|20.12|16:50–17:10|20|buffer|Departure buffer|`station_helsinki_central`|—|
|e16|20.12|17:10–19:25|135|transport|Commuter train R|`hel_transport_076`|36.60|

## TASK_22 · индекс 9

Итого 363.00 EUR. Ходьба 86.85 мин. Snapshot пройден. Строгая проверка не пройдена. В итоговой выдаче — нет.

|Событие|Дата|Время|Мин|Тип|Название или путь|Ссылка|EUR|
|---|---|---|---:|---|---|---|---:|
|e01|19.12|07:04–08:59|115|transport|InterCity 164|`hel_transport_009`|43.80|
|e02|19.12|08:59–09:08|9|transfer|station_helsinki_central → hel_food_004|`route_661e5908c7a30d750d8430a7944b64b5d5875fa3ab724a3ce27bc28b2a2d06c7`|—|
|e03|19.12|09:14–09:59|45|meal|Cafe Engel|`hel_food_004`|35.60|
|e04|19.12|09:59–10:12|13|transfer|hel_food_004 → hel_place_002|`route_bef85404e86d23e75a95a113280f1f34645b9818648cfc2041231279b13242b0`|—|
|e05|19.12|10:18–11:48|90|visit|Kiasma Museum of Contemporary Art|`hel_place_002`|46.00|
|e06|19.12|11:48–12:09|21|transfer|hel_place_002 → hel_stay_loc_011|`route_daba68837d64620041ed14bf490d9664e9fcb9cb46eef7554dd5847fab970aea`|—|
|e07|19.12|15:00–15:10|10|check_in|check in|`hel_stay_133`|122.00|
|e08|19.12|23:00–05:00 (+1)|360|rest|rest|`hel_stay_133`|—|
|e09|20.12|08:17–08:27|10|check_out|check out|`hel_stay_133`|—|
|e10|20.12|08:27–08:54|27|transfer|hel_stay_loc_011 → hel_food_002|`route_22a5bce2b86cfc48208cea780cd061a0b66ccdcb72e38f6779e7ab1c49c50846`|—|
|e11|20.12|09:00–09:45|45|meal|Ekberg Café|`hel_food_002`|37.80|
|e12|20.12|09:45–09:55|10|transfer|hel_food_002 → hel_place_003|`route_cc65f8f01f3a7085516046d415cec51345472bc5a53d3239bee3fb62ec4807df`|—|
|e13|20.12|11:00–12:30|90|visit|Amos Rex|`hel_place_003`|44.00|
|e14|20.12|12:30–12:34|4|transfer|hel_place_003 → station_helsinki_central|`route_d455565e835da9d7ba648ef290927d5c9fa0332598f985203969c5eca543f6a3`|—|
|e15|20.12|18:40–19:00|20|buffer|Departure buffer|`station_helsinki_central`|—|
|e16|20.12|19:00–20:53|113|transport|InterCity 181|`hel_transport_080`|33.80|
