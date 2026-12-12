# Геокодирование каталога Хельсинки

Проверено 11 декабря 2026 года. Координаты, ссылки на источники и дата проверки заполнены для **96 из 96 записей**. Каталог включает 94 точки в Хельсинки и 2 в Тампере. У всех 96 точек есть привязка к пешеходному графу и проверенный пеший маршрут. Для двух музеев Суоменлинны Valhalla построила маршруты с рейсом HSL на обе даты пилота.

- [Excel](../data/editable/locations_catalog_helsinki.xlsx)
- [Эквивалентный JSON](../data/editable/locations_catalog_helsinki.json)

## Источники и критерии выбора

| Источник координат | Точек | Что использовалось |
| --- | ---: | --- |
| Локальный экстракт OpenStreetMap | 88 | Узлы входов, пешеходных подходов или именованных объектов |
| Адресный реестр Хельсинки | 7 | Точка точного адреса из слоя `Helsinki_osoitteet_rakennukset` |
| Helsinki Service Map | 1 | Именованный павильон Kahvisiskot на Hakaniementori |

OSM-экстракт Geofabrik `finland-261210.osm.pbf`, SHA-256 `0005ff57c1b99545f6044f74f9a7d41e0772d5aa9a29ee81bfbac420dbd0da69`. Поиск выполнялся в локальном экстракте. Название и адрес сверялись с городом, именованными объектами, контурами зданий и пешеходными подходами. Результаты для филиалов дополнительно сверялись со страницами операторов. Запросы к Nominatim не выполнялись. [Geofabrik Finland](https://download.geofabrik.de/europe/finland.html) · [OSM и лицензия](https://www.openstreetmap.org/copyright) · [Описание городского адресного реестра](https://avoindata.suomi.fi/data/en_GB/dataset/helsingin-osoiteluettelo) · [Запись Kahvisiskot](https://palvelukartta.hel.fi/fi/unit/53104)

Все семь сохранённых ссылок WFS проверены отдельными HTTP-запросами. Каждая вернула ровно одну запись с координатами из каталога. Сохранены исходные координаты источников в WGS 84. Валидатор использовал проекции на граф только для диагностики.

### Адреса терминалов

| ID | Заполненный адрес | Подтверждение |
| --- | --- | --- |
| `station_helsinki_central` | Kaivokatu 1, 00100 Helsinki | [VR Helsinki](https://www.vr.fi/en/railway-stations-and-routes/helsinki) |
| `station_helsinki_kamppi` | Urho Kekkosen katu 1, 00100 Helsinki | [Matkahuolto](https://www.matkahuolto.fi/passengers/kamppi-bus-terminal) |
| `station_tampere_bus` | Hatanpään valtatie 5–7, Tampere | [Visit Tampere](https://visittampere.fi/en/info/transportation-and-getting-around-in-tampere/) |
| `station_tampere_rail` | Rautatienkatu 25, 33100 Tampere | [VR Tampere](https://www.vr.fi/en/railway-stations-and-routes/tampere) |

## Проверки Valhalla

Запросы выполнены к локальной Valhalla 3.9.3 на `http://127.0.0.1:8002`, `tileset_last_modified=1796991847`. `/status` подтвердил дорожные и транспортные тайлы. Для каждой точки вызван `/locate` с `costing=pedestrian`, затем `/route` с `costing=pedestrian`. На маршрутах проверены успешный статус, положительные длина и длительность, а также отсутствие паромного участка. [Документация Valhalla Locate](https://valhalla.github.io/valhalla/api/locate/api-reference/) · [Документация Valhalla Route](https://valhalla.github.io/valhalla/api/route/api-reference/)

В Хельсинки отправной точкой служил вход центрального вокзала. Маршрут до самого вокзала начат у Senaatintori (`60.1692, 24.9525`). До музеев Суоменлинны ходьба проверялась от главной пристани на острове (`60.1486, 24.9825`). Терминалы Тампере проверены пешеходными маршрутами между ними в обе стороны. Полные маршруты из города до музеев Суоменлинны проверены отдельно.

Для Itis (`hel_food_022`) и жилья у Itäkeskus (`hel_stay_loc_002`) первоначальный запрос `pedestrian` выбрал паромное ребро OSM. Повторные запросы с `pedestrian.use_ferry=0` и `pedestrian.exclude_ferries=true` дали сухопутные маршруты 10 602 м и 10 042 м соответственно. В таблицу внесены результаты повторных запросов.

### Острова и паромы

До обоих музеев Суоменлинны `/route` с `costing=multimodal` стартовал у Kauppatori (`60.1672, 24.9556`) в 12:45 по Хельсинки. Проверено наличие транспортного манёвра `ferry` с ID `hsl_1019`, временем посадки и высадки и без признака `assumed_schedule`. Обе даты входят в импортированный период HSL GTFS 10–23 декабря 2026 года. [Сведения HSL об открытых данных](https://www.hsl.fi/en/hsl/open-data) · [Как добраться до Суоменлинны](https://suomenlinna.fi/en/explore/arriving/)

| Объект | Дата | Посадка → высадка (EET) | Весь маршрут | Длительность |
| --- | --- | --- | ---: | ---: |
| Suomenlinna Museum | 19.12.2026 | 13:00 → 13:15 | 3 149 м | 2 211,802 с |
| Suomenlinna Museum | 20.12.2026 | 13:00 → 13:15 | 3 149 м | 2 211,802 с |
| Ehrensvärd Museum | 19.12.2026 | 13:00 → 13:15 | 3 372 м | 2 370,234 с |
| Ehrensvärd Museum | 20.12.2026 | 13:00 → 13:15 | 3 372 м | 2 370,234 с |

На обе даты в 12:00 отдельно проверены `multimodal` от центрального вокзала до Korkeasaari Zoo и Didrichsen Art Museum на Kuusisaari. Все четыре запроса построили маршруты с общественным транспортом по суше. Вход в зоопарк также достижим пешком через мосты. Оператор зоопарка сообщает об отсутствии регулярного парома. [Как добраться до Korkeasaari](https://korkeasaari.fi/en/visit-us/arriving-to-the-zoo/) · [FAQ Korkeasaari](https://korkeasaari.fi/en/visit-us/info/faq/)

## Точки с ограниченной точностью

Не осталось записей с неопределённым местоположением на уровне здания, адреса или подхода. У некоторых объектов открытые источники подтверждают только точку доступа к зданию или территории. Проверка графа оценивает маршрут до такой точки. Часы работы, зимние закрытия и безбарьерность входа отдельно не проверялись.

- `hel_place_008`, `hel_place_009`, `hel_place_023`, `hel_place_024` и `hel_food_018` используют городские адресные точки Tram Museum, Burgher’s House, Reitz, Kamppi Chapel и Café Carusel. Для Reitz дверь подъезда B отдельно не подтверждена. У Carusel самое большое смещение до ребра графа, 25,0 м.
- `hel_stay_loc_001` и `hel_stay_loc_002` используют адресные точки жилых комплексов. Для первого объекта `Trumpettitie 6` взят из исходного каталога и подтверждён как адрес городским реестром. Публичный листинг не подтвердил привязку названия жилья к этому номеру дома независимо. Для второго подтверждён адрес `Kauppakartanonkuja 3 A 2`, дверь подъезда A отдельно не установлена. [Листинг первого объекта](https://www.booking.com/hotel/fi/cozy-studio-near-the-city.fi.html) · [Адрес второго объекта](https://www.helsinkishotels.com/en/near-itakeskus-station-388078/)
- `hel_place_037` доводит до подхода к Visitor Centre у башни стадиона. `hel_place_039` использует именованную точку Ehrensvärd Museum. У `hel_food_038` городская точка обозначает павильон, привязка к графу составляет 19,5 м. [Visitor Centre и башня](https://www.stadion.fi/en/visit-stadium/visit-tower) · [Ehrensvärd Museum на карте города](https://palvelukartta.hel.fi/fi/unit/21303) · [Kahvisiskot на карте города](https://palvelukartta.hel.fi/fi/unit/53104)
- Для общих входов сохранены отдельные ID объектов. `hel_place_011`, `hel_place_021` и `hel_place_022` используют вход G в Kaapelitehdas. `hel_place_016`, `hel_food_028` и `hel_food_030` используют один вход в Old Market Hall. `hel_place_017` и `hel_food_012` используют вход по Sofiankatu 4. Для точек внутри торговых центров и автовокзала Kamppi проверен подход к указанной точке, без детальной навигации по этажам. У `hel_food_024` выбран именованный филиал Tripla на втором уровне. [Входы Kaapelitehdas](https://www.kaapelitehdas.fi/en/how-to-get-here/) · [Friends & Brgrs в Tripla](https://malloftripla.fi/en/stores-services/cafes-and-restaurants/friends-brgrs/-/65) · [Кафе Kamppi](https://www.kamppihelsinki.fi/en/cafes-and-restaurants)
- Для `hel_food_031` и `hel_food_032` выбраны отдельные филиалы Green Hippo по Sandelsinkatu 2 и Fleminginkatu 10. У Krog Roba `hel_food_036` оператор указывает Pieni Roobertinkatu 3, а OSM использует номер 1 для точки в том же комплексе 1–3. Использован связанный с рестораном вход, исходный адрес сохранён. [Green Hippo Kallio](https://www.greenhippocafe.rocks/en/locations/kallio) · [Городская карта Green Hippo](https://palvelukartta.hel.fi/en/unit/69039) · [Оператор Krog Roba](https://www.strawberryhotels.com/restaurant/finland/helsinki/krog-roba/)

## Ссылочная целостность

| Каталог | Ссылок | Уникальных целей | Отсутствующих или с расхождением имени, города или заданного адреса |
| --- | ---: | ---: | ---: |
| `places_catalog_helsinki.xlsx` | 40 | 40 | 0 |
| `foods_catalog_helsinki.xlsx` | 40 | 40 | 0 |
| `stays_catalog_helsinki.xlsx` | 146 | 12 | 0 |
| `transport_catalog_helsinki.xlsx` | 244 | 4 | 0 |

У Excel и JSON совпадают все 96 записей и их порядок. Исходные ID, названия, типы и города сохранены, добавлены только четыре отсутствовавших адреса терминалов. SHA-256 четырёх связанных книг до и после совпали. Оба формата успешно загружены существующим `src.routing.LocationCatalog` и разрешают одинаковые данные по всем ID.

## Проверка каждой точки

Расстояние `/locate` — смещение до ребра графа. Последние две колонки — длина и время сухопутного маршрута из `/route`.

| ID | Объект | Выбранная точка | Источник | `/locate`, м | Пешком, м | Пешком, с |
| --- | --- | --- | --- | ---: | ---: | ---: |
| `hel_place_001` | Ateneum Art Museum | Главный вход Ateneum с Kaivokatu 2. | [OSM](https://www.openstreetmap.org/node/317540571) | 0,1 | 196 | 146,058 |
| `hel_place_002` | Kiasma Museum of Contemporary Art | Главный вход здания Kiasma, Mannerheiminaukio 2. | [OSM](https://www.openstreetmap.org/node/317704675) | 0,0 | 352 | 249,470 |
| `hel_place_003` | Amos Rex | Главный вход Amos Rex in Lasipalatsi, Mannerheimintie 22–24. | [OSM](https://www.openstreetmap.org/node/264899605) | 9,7 | 360 | 270,601 |
| `hel_place_004` | HAM Helsinki Art Museum | Публичный вход здания Tennispalatsi к HAM, Eteläinen Rautatiekatu 8. | [OSM](https://www.openstreetmap.org/node/319828377) | 0,1 | 787 | 561,235 |
| `hel_place_005` | Sinebrychoff Art Museum — paid exhibitions | Вход музея на Bulevardi 40, помеченный как дополнительный в OSM. | [OSM](https://www.openstreetmap.org/node/7646215193) | 3,4 | 1 275 | 922,000 |
| `hel_place_006` | Helsinki City Museum | Публичный главный вход городского музея на Aleksanterinkatu 16–18. | [OSM](https://www.openstreetmap.org/node/7648639708) | 3,3 | 914 | 653,176 |
| `hel_place_007` | Villa Hakasalmi | Главный вход виллы по Mannerheimintie 13 B. | [OSM](https://www.openstreetmap.org/node/5548116314) | 0,0 | 791 | 560,352 |
| `hel_place_008` | Tram Museum | Городская адресная точка здания Ratikkamuseo, Töölönkatu 51 A, отдельная дверь не подтверждена. | [WFS Хельсинки](https://kartta.hel.fi/ws/geoserver/avoindata/wfs?service=WFS&version=2.0.0&request=GetFeature&typeNames=avoindata%3AHelsinki_osoitteet_rakennukset&srsName=EPSG%3A4326&outputFormat=application%2Fjson&CQL_FILTER=ratu%3D3244+AND+osoitenumero%3D%2751a%27) | 18,0 | 2 072 | 1477,925 |
| `hel_place_009` | Burgher’s House Museum | Адресная точка Kristianinkatu 12 у деревянного здания музея, соседние частные ворота исключены. | [WFS Хельсинки](https://kartta.hel.fi/ws/geoserver/avoindata/wfs?service=WFS&version=2.0.0&request=GetFeature&typeNames=avoindata%3AHelsinki_osoitteet_rakennukset&srsName=EPSG%3A4326&outputFormat=application%2Fjson&CQL_FILTER=ratu%3D181+AND+osoitenumero%3D%2712%27) | 7,9 | 1 196 | 896,256 |
| `hel_place_010` | Natural History Museum (LUOMUS) | Главный гостевой вход музея LUOMUS с Pohjoinen Rautatiekatu. | [OSM](https://www.openstreetmap.org/node/312056583) | 0,0 | 807 | 613,646 |
| `hel_place_011` | Finnish Museum of Photography — Cable Factory | Общий публичный вход G к трём музеям Kaapelitehdas со стороны Kaapeliaukio. | [OSM](https://www.openstreetmap.org/node/2071893035) | 0,1 | 2 485 | 1807,118 |
| `hel_place_012` | Tamminiemi | Подход к главным воротам Tamminiemi на Seurasaarentie, у именного указателя. | [OSM](https://www.openstreetmap.org/node/10919361610) | 3,5 | 4 440 | 3155,117 |
| `hel_place_013` | Helsinki Winter Garden | Публичная дверь здания Talvipuutarha, Hammarskjöldintie 1 A. | [OSM](https://www.openstreetmap.org/node/5356912580) | 0,0 | 2 215 | 1606,529 |
| `hel_place_014` | Oodi Central Library | Один из главных публичных входов библиотеки Oodi. | [OSM](https://www.openstreetmap.org/node/6113853714) | 0,1 | 417 | 297,058 |
| `hel_place_015` | SEA LIFE Helsinki | Именная точка аквариума по Tivolitie 10, совпадает с адресом объекта. | [OSM](https://www.openstreetmap.org/node/12094051901) | 9,7 | 2 584 | 1838,008 |
| `hel_place_016` | Old Market Hall | Главный публичный вход в Vanha Kauppahalli. | [OSM](https://www.openstreetmap.org/node/5923664784) | 0,1 | 1 207 | 881,000 |
| `hel_place_017` | Torikorttelit — historic outdoor blocks | Подход к Torikorttelit на Sofiankatu 4. Для квартала выбрана точка со стороны адреса каталога. | [OSM](https://www.openstreetmap.org/node/7648336766) | 0,1 | 846 | 603,176 |
| `hel_place_018` | Suomenlinna Museum | Главный вход здания Suomenlinna-museo по адресу C 74. | [OSM](https://www.openstreetmap.org/node/1871784685) | 7,7 | 562 | 397,096 |
| `hel_place_019` | Architecture & Design Museum — Korkeavuorenkatu | Главный вход музея на Korkeavuorenkatu 23. | [OSM](https://www.openstreetmap.org/node/1005473434) | 0,1 | 1 033 | 753,176 |
| `hel_place_020` | Didrichsen Art Museum | Главный вход музея Didrichsen на Kuusilahdenkuja 1. | [OSM](https://www.openstreetmap.org/node/11758325449) | 0,6 | 6 737 | 4795,529 |
| `hel_place_021` | Hotel and Restaurant Museum | Общий публичный вход G к трём музеям Kaapelitehdas со стороны Kaapeliaukio. | [OSM](https://www.openstreetmap.org/node/2071893035) | 0,1 | 2 485 | 1807,118 |
| `hel_place_022` | Theatre Museum (Teatterimuseo) | Общий публичный вход G к трём музеям Kaapelitehdas со стороны Kaapeliaukio. | [OSM](https://www.openstreetmap.org/node/2071893035) | 0,1 | 2 485 | 1807,118 |
| `hel_place_023` | The Reitz Collection | Городская адресная точка Apollonkatu 23 для Reitz. Дверь подъезда B отдельно не подтверждена. | [WFS Хельсинки](https://kartta.hel.fi/ws/geoserver/avoindata/wfs?service=WFS&version=2.0.0&request=GetFeature&typeNames=avoindata%3AHelsinki_osoitteet_rakennukset&srsName=EPSG%3A4326&outputFormat=application%2Fjson&CQL_FILTER=ratu%3D3009+AND+osoitenumero%3D%2723%27) | 11,3 | 1 421 | 1053,058 |
| `hel_place_024` | Kamppi Chapel | Адресная точка самой часовни Kamppi на Simonkatu 7. | [WFS Хельсинки](https://kartta.hel.fi/ws/geoserver/avoindata/wfs?service=WFS&version=2.0.0&request=GetFeature&typeNames=avoindata%3AHelsinki_osoitteet_rakennukset&srsName=EPSG%3A4326&outputFormat=application%2Fjson&CQL_FILTER=ratu%3D57950+AND+osoitenumero%3D%277%27) | 4,0 | 406 | 291,889 |
| `hel_place_025` | National Library of Finland | Вход здания Национальной библиотеки по Unioninkatu 36. | [OSM](https://www.openstreetmap.org/node/376011807) | 0,1 | 665 | 474,411 |
| `hel_place_026` | Helsinki Observatory | Главный вход обсерватории на Kopernikuksentie 1. | [OSM](https://www.openstreetmap.org/node/6122960307) | 0,1 | 1 460 | 1085,588 |
| `hel_place_027` | Esplanade Park | Западный пешеходный вход в Esplanade Park со стороны Korkeavuorenkatu. | [OSM](https://www.openstreetmap.org/node/11434504013) | 0,1 | 587 | 427,352 |
| `hel_place_028` | Kaivopuisto Park | Пешеходный вход в Kaivopuisto со стороны Puistokatu. | [OSM](https://www.openstreetmap.org/node/258222983) | 0,1 | 1 996 | 1444,647 |
| `hel_place_029` | Töölönlahdenpuisto Park | Пешеходная дорожка у южного входа в Töölönlahdenpuisto. | [OSM](https://www.openstreetmap.org/node/6061855796) | 0,1 | 688 | 489,335 |
| `hel_place_030` | Kaisaniemi Botanic Garden — greenhouses | Публичные ворота сада с Kaisaniemenranta на пути к оранжереям. | [OSM](https://www.openstreetmap.org/node/1371624200) | 0,1 | 887 | 627,117 |
| `hel_place_031` | Hietaranta Beach — outdoor shore | Гостевой вход береговой инфраструктуры Hietaranta у Hiekkarannantie 11. | [OSM](https://www.openstreetmap.org/node/1881589617) | 0,9 | 2 228 | 1608,705 |
| `hel_place_032` | Market Square — Kauppatori | Пешеходный подход к Kauppatori со стороны Esplanadi. | [OSM](https://www.openstreetmap.org/node/1376293730) | 5,9 | 961 | 685,898 |
| `hel_place_033` | Helsinki Christmas Market 2026 — Tuomaan Markkinat | Подход к рождественскому рынку на Senaatintori со стороны Aleksanterinkatu. | [OSM](https://www.openstreetmap.org/node/600210159) | 2,1 | 790 | 563,239 |
| `hel_place_034` | Teurastamo Christmas Market 2026 | Публичная пешеходная дорожка во дворе Teurastamo у Kellohalli. | [OSM](https://www.openstreetmap.org/node/2062770383) | 0,1 | 3 187 | 2269,281 |
| `hel_place_035` | Korkeasaari Zoo | Главный действующий круглый год вход зоопарка на Mischan ja Maschan aukio 1. | [OSM](https://www.openstreetmap.org/node/12657121883) | 0,1 | 3 063 | 2183,117 |
| `hel_place_036` | SkyWheel Helsinki | Вход у посадочной площадки SkyWheel на Katajanokanlaituri. | [OSM](https://www.openstreetmap.org/node/5608030962) | 2,2 | 1 397 | 995,770 |
| `hel_place_037` | Olympic Stadium Tower | Пешеходный подход к Visitor Centre у основания башни, дверь отдельно не размечена. | [OSM](https://www.openstreetmap.org/node/3332728787) | 0,0 | 2 148 | 1529,235 |
| `hel_place_038` | Museum of Technology (Tekniikan museo) | Вход здания музейного комплекса Tekniikan museo со стороны Viikintie. | [OSM](https://www.openstreetmap.org/node/6201620268) | 4,4 | 6 261 | 4444,663 |
| `hel_place_039` | Ehrensvärd Museum | Именная точка Ehrensvärd Museum по адресу Suomenlinna B 40, отдельная дверь не подтверждена. | [OSM](https://www.openstreetmap.org/node/1816026938) | 7,7 | 785 | 555,528 |
| `hel_place_040` | TAHTO Sports Museum | Именная точка музея TAHTO по адресу Paavo Nurmen tie 1. | [OSM](https://www.openstreetmap.org/node/4777841321) | 10,9 | 2 267 | 1612,235 |
| `hel_food_001` | Cafe Regatta | Пешеходный подход к зданию Cafe Regatta на берегу, участок Merikannontie 8. | [OSM](https://www.openstreetmap.org/node/1389659732) | 0,1 | 2 384 | 1719,823 |
| `hel_food_002` | Ekberg Café | Публичная дверь здания Ekberg по точному адресу Bulevardi 9. | [OSM](https://www.openstreetmap.org/node/7628890678) | 0,0 | 900 | 647,294 |
| `hel_food_003` | Fazer Café Kluuvikatu | Именная точка Karl Fazer Café по Kluuvikatu 3. | [OSM](https://www.openstreetmap.org/node/606996912) | 11,4 | 576 | 411,995 |
| `hel_food_004` | Cafe Engel | Публичный главный вход здания Café Engel по Aleksanterinkatu 26. | [OSM](https://www.openstreetmap.org/node/7648435455) | 2,6 | 764 | 545,294 |
| `hel_food_005` | Oodi Food & Co — first floor | Общий публичный вход Oodi на стороне ресторана первого этажа. | [OSM](https://www.openstreetmap.org/node/6579852493) | 0,1 | 555 | 394,470 |
| `hel_food_006` | Savotta | Публичная дверь у Savotta по Aleksanterinkatu 22. | [OSM](https://www.openstreetmap.org/node/7646044191) | 0,0 | 851 | 607,705 |
| `hel_food_007` | Sea Horse | Вход у Sea Horse по Kapteeninkatu 11. | [OSM](https://www.openstreetmap.org/node/7674138307) | 0,1 | 1 483 | 1078,529 |
| `hel_food_008` | Kolme Kruunua | Публичная дверь у Kolme Kruunua по Liisankatu 5. | [OSM](https://www.openstreetmap.org/node/8831326836) | 1,9 | 1 191 | 866,706 |
| `hel_food_009` | KuuKuu | Коммерческая дверь на фасаде у именной точки KuuKuu на Museokatu 17. | [OSM](https://www.openstreetmap.org/node/2021371718) | 1,7 | 1 199 | 859,723 |
| `hel_food_010` | Kuu | Коммерческая дверь на фасаде у именной точки ресторана Kuu. | [OSM](https://www.openstreetmap.org/node/12993873844) | 3,0 | 1 570 | 1118,235 |
| `hel_food_011` | Putte’s Bar & Pizza | Пешеходный вход в здание по Kalevankatu 6, совпадает с адресом Putte’s. | [OSM](https://www.openstreetmap.org/node/316421632) | 0,0 | 557 | 411,882 |
| `hel_food_012` | Via Tribunali Centrum | Публичный вход Sofiankatu 4 рядом с именной точкой Via Tribunali Centrum. | [OSM](https://www.openstreetmap.org/node/7648336766) | 0,1 | 846 | 603,176 |
| `hel_food_013` | Via Tribunali Munkkiniemi | Именная точка Via Tribunali Munkkiniemi по Huopalahdentie 19, ветка на Sofiankatu исключена. | [OSM](https://www.openstreetmap.org/node/10033594944) | 6,3 | 5 176 | 3693,256 |
| `hel_food_014` | Levant Bulevardi | Пешеходная дверь у именной точки Levant на Bulevardi 15. | [OSM](https://www.openstreetmap.org/node/7631662999) | 0,1 | 1 012 | 729,352 |
| `hel_food_015` | Yes Yes Yes | Именная точка Yes Yes Yes по Iso Roobertinkatu 1. | [OSM](https://www.openstreetmap.org/node/5212533136) | 4,2 | 844 | 613,764 |
| `hel_food_016` | Green Hippo Punavuori | Именная точка Green Hippo Punavuori по Punavuorenkatu 2. | [OSM](https://www.openstreetmap.org/node/5706110999) | 16,7 | 1 259 | 912,171 |
| `hel_food_017` | Löyly | Главный вход здания Löyly по Hernesaarenranta 4. | [OSM](https://www.openstreetmap.org/node/12110412094) | 3,1 | 2 648 | 1901,176 |
| `hel_food_018` | Cafe Carusel | Муниципальная точка адреса Carusel на Merisatamanranta 10 рядом с именованным зданием. | [WFS Хельсинки](https://kartta.hel.fi/ws/geoserver/avoindata/wfs?service=WFS&version=2.0.0&request=GetFeature&typeNames=avoindata%3AHelsinki_osoitteet_rakennukset&srsName=EPSG%3A4326&outputFormat=application%2Fjson&CQL_FILTER=ratu%3D1209+AND+osoitenumero%3D%2710%27) | 25,0 | 2 181 | 1580,920 |
| `hel_food_019` | Kirsikka | Вход Hakaniemi Market Hall рядом с Kirsikka, ресторан находится внутри. | [OSM](https://www.openstreetmap.org/node/624437496) | 0,0 | 1 432 | 1020,529 |
| `hel_food_020` | Fafa’s Kamppi | Публичный вход Kamppi к Fafa’s, ресторан уровня E внутри ТЦ. | [OSM](https://www.openstreetmap.org/node/256267071) | 4,0 | 543 | 389,999 |
| `hel_food_021` | Friends & Brgrs Mikonkatu | Именная точка конкретной ветки Friends & Brgrs по Mikonkatu 8. | [OSM](https://www.openstreetmap.org/node/1369465671) | 7,8 | 300 | 220,130 |
| `hel_food_022` | Friends & Brgrs Itis | Публичный вход A в Itis к подтверждённому филиалу. Адрес OSM здания Itäkatu 1–7, адрес филиала Turunlinnantie 8. | [OSM](https://www.openstreetmap.org/node/673191951) | 4,0 | 10 602 | 7573,110 |
| `hel_food_023` | Friends & Brgrs Lauttis | Главный вход Lauttis к филиалу по Lauttasaarentie 28. | [OSM](https://www.openstreetmap.org/node/4418310984) | 0,1 | 3 815 | 2720,940 |
| `hel_food_024` | Friends & Brgrs Mall of Tripla | Именная точка филиала Mall of Tripla. Точный внешний вход к ресторану верхнего уровня не выделен. | [OSM](https://www.openstreetmap.org/node/10579223878) | 3,7 | 3 810 | 2709,468 |
| `hel_food_025` | Friends & Brgrs Kaari | Ближайший главный вход Kaari к именному филиалу по Kantelettarentie 1. | [OSM](https://www.openstreetmap.org/node/2483767431) | 2,2 | 9 104 | 6470,353 |
| `hel_food_026` | Allas Café & Terrace | Публичная дверь комплекса Allas по Katajanokanlaituri 2 A. | [OSM](https://www.openstreetmap.org/node/7002681284) | 0,0 | 1 308 | 933,000 |
| `hel_food_027` | Cafe Tin Tin Tango | Именная точка Café Tin Tin Tango по Töölöntorinkatu 7. | [OSM](https://www.openstreetmap.org/node/1387103393) | 4,6 | 1 541 | 1095,913 |
| `hel_food_028` | Story Old Market Hall | Общий гостевой вход Old Market Hall для кафе Story внутри. | [OSM](https://www.openstreetmap.org/node/5923664784) | 0,1 | 1 207 | 881,000 |
| `hel_food_029` | Kahvila Rakastan | Пешеходная дорожка рядом с отдельным зданием Kahvila Rakastan в комплексе Villa Hakasalmi. | [OSM](https://www.openstreetmap.org/node/297281926) | 3,8 | 811 | 574,470 |
| `hel_food_030` | Scandinavia Cafe | Общий гостевой вход Old Market Hall для Scandinavia Cafe внутри. Адрес кафе Eteläranta 1. | [OSM](https://www.openstreetmap.org/node/5923664784) | 0,1 | 1 207 | 881,000 |
| `hel_food_031` | Green Hippo Töölö | Именная точка Green Hippo Töölö по Sandelsinkatu 2. | [OSM](https://www.openstreetmap.org/node/1660789797) | 5,5 | 1 590 | 1131,448 |
| `hel_food_032` | Green Hippo Kallio | Именная точка Green Hippo Kallio по Fleminginkatu 10. | [OSM](https://www.openstreetmap.org/node/8852655398) | 5,5 | 2 100 | 1514,353 |
| `hel_food_033` | Harju 8 | Именная точка Harju 8 по Harjutori 8. | [OSM](https://www.openstreetmap.org/node/4605384998) | 8,2 | 2 349 | 1691,117 |
| `hel_food_034` | Cafe Marocco | Именная точка Café Marocco по Museokatu 7. | [OSM](https://www.openstreetmap.org/node/1382693032) | 5,2 | 1 016 | 728,490 |
| `hel_food_035` | IPI Kulmakuppila | Публичная дверь по точному адресу IPI Kulmakuppila, Porthaninkatu 13. | [OSM](https://www.openstreetmap.org/node/8860330151) | 1,4 | 1 876 | 1351,941 |
| `hel_food_036` | Krog Roba | Публичная дверь у Krog Roba в комплексе Lilla Roberts по Pieni Roobertinkatu 1–3. Оператор указывает 3. | [OSM](https://www.openstreetmap.org/node/7668875284) | 0,1 | 1 000 | 733,588 |
| `hel_food_037` | Fazer Café Bulevardi | Вход заведения по Bulevardi 7 рядом с именованной точкой Fazer Café. | [OSM](https://www.openstreetmap.org/node/7628890671) | 0,0 | 868 | 623,705 |
| `hel_food_038` | Kahvisiskot | Координата именованного павильона Kahvisiskot в городской карте услуг. | [Service Map](https://palvelukartta.hel.fi/fi/unit/53104) | 19,5 | 1 259 | 898,098 |
| `hel_food_039` | Zucchini Vegetarian Cafe | Именная точка Zucchini по Fabianinkatu 4, подтверждённая туристическим порталом города. | [OSM](https://www.openstreetmap.org/node/4692013476) | 4,6 | 921 | 672,117 |
| `hel_food_040` | Ravintola Bruket | Именная точка Bruket по Kaikukatu 3 B. | [OSM](https://www.openstreetmap.org/node/6660555490) | 11,2 | 2 013 | 1438,990 |
| `hel_stay_loc_001` | Cozy Studio Near The City | Официальная адресная точка жилого комплекса Trumpettitie 6 из каталога, дверь квартиры не установлена. | [WFS Хельсинки](https://kartta.hel.fi/ws/geoserver/avoindata/wfs?service=WFS&version=2.0.0&request=GetFeature&typeNames=avoindata%3AHelsinki_osoitteet_rakennukset&srsName=EPSG%3A4326&outputFormat=application%2Fjson&CQL_FILTER=ratu%3D12119+AND+osoitenumero%3D%276%27) | 6,7 | 9 518 | 6747,223 |
| `hel_stay_loc_002` | Cozy Room Near Itäkeskus Metro | Официальная адресная точка Kauppakartanonkuja 3, отдельная дверь подъезда A не установлена. | [WFS Хельсинки](https://kartta.hel.fi/ws/geoserver/avoindata/wfs?service=WFS&version=2.0.0&request=GetFeature&typeNames=avoindata%3AHelsinki_osoitteet_rakennukset&srsName=EPSG%3A4326&outputFormat=application%2Fjson&CQL_FILTER=ratu%3D27470+AND+osoitenumero%3D%273%27) | 0,9 | 10 042 | 7166,471 |
| `hel_stay_loc_003` | Hotel F6 | Именная точка Hotel F6 по Fabianinkatu 6. | [OSM](https://www.openstreetmap.org/node/7250288595) | 5,0 | 898 | 655,882 |
| `hel_stay_loc_004` | Lapland Hotels Bulevardi | Главный вход Lapland Hotels Bulevardi по Bulevardi 28. | [OSM](https://www.openstreetmap.org/node/7629116279) | 0,0 | 1 078 | 777,941 |
| `hel_stay_loc_005` | Original Sokos Hotel Tripla Helsinki | Главный вход здания Sokos Hotel Tripla у Fredikanterassi 1 B. | [OSM](https://www.openstreetmap.org/node/9439882268) | 0,1 | 3 806 | 2700,589 |
| `hel_stay_loc_006` | The Folks Hotel Konepaja | Именная точка The Folks Hotel на территории Aleksis Kiven katu 21–23. | [OSM](https://www.openstreetmap.org/node/8040605624) | 10,6 | 2 892 | 2060,724 |
| `hel_stay_loc_007` | Hotel AX | Главный вход Hotel AX по Välimerenkatu 18. | [OSM](https://www.openstreetmap.org/node/10244334593) | 3,1 | 2 304 | 1667,058 |
| `hel_stay_loc_008` | Radisson RED Helsinki | Главный вход здания Radisson RED по Vuorikatu 24. | [OSM](https://www.openstreetmap.org/node/11343001101) | 2,9 | 562 | 406,905 |
| `hel_stay_loc_009` | NH Collection Helsinki Grand Hansa | Главный вход Grand Hansa у именной точки отеля по Mannerheimintie 5. | [OSM](https://www.openstreetmap.org/node/320023491) | 3,8 | 245 | 178,941 |
| `hel_stay_loc_010` | Solo Sokos Hotel Pier 4 | Главный общий вход здания Katajanokan Laituri к отелю Pier 4. | [OSM](https://www.openstreetmap.org/node/10858044698) | 0,0 | 1 544 | 1098,882 |
| `hel_stay_loc_011` | Citybox Helsinki | Главный вход у именной точки Citybox по Kolmas linja 8 B. | [OSM](https://www.openstreetmap.org/node/12430148918) | 1,8 | 1 625 | 1170,271 |
| `hel_stay_loc_012` | Hotel Jollasranta Helsinki | Именная точка Hotel Jollasranta по Jollaksentie 89. Подъезд проверяется до точки отеля. | [OSM](https://www.openstreetmap.org/node/13340903258) | 14,4 | 9 716 | 6899,769 |
| `station_helsinki_central` | Helsinki Central Railway Station | Главный пассажирский вход центрального вокзала с Kaivokatu. | [OSM](https://www.openstreetmap.org/node/315279616) | 0,1 | 788 | 561,879 |
| `station_helsinki_kamppi` | Helsinki Kamppi Bus Station | Вход комплекса Kamppi вблизи узла автобусов дальнего следования. | [OSM](https://www.openstreetmap.org/node/256276576) | 0,1 | 622 | 444,764 |
| `station_tampere_bus` | Tampere Bus Station | Главный пассажирский вход автовокзала Тампере с Hatanpään valtatie. | [OSM](https://www.openstreetmap.org/node/9388886585) | 1,8 | 711 | 503,882 |
| `station_tampere_rail` | Tampere Railway Station | Главный пассажирский вход железнодорожного вокзала со стороны Rautatienkatu. | [OSM](https://www.openstreetmap.org/node/3645139806) | 0,0 | 711 | 503,882 |
