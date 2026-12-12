# Локальная Valhalla для Хельсинки

Пилот использует статическое расписание HSL и дорожную сеть OpenStreetMap. API доступен на `http://127.0.0.1:8002`. Для запуска нужны Python 3.11+, Docker Desktop с Linux containers и WSL2, несколько гигабайт свободного места для исходных данных, тайлов и промежуточных файлов, а также HTTPS-доступ к GitHub Container Registry, Geofabrik и HSL.

[Отчёт о проверке](../../docs/routing_smoke_report.md) содержит версии, исходные данные и результаты запуска.

## Запуск из корня репозитория в PowerShell

```powershell
docker desktop start
wsl --list --verbose
docker version
docker compose version
$RoutingCompose = 'infrastructure/valhalla/compose.yaml'
python -B infrastructure/valhalla/prepare_data.py
if ($LASTEXITCODE -ne 0) { throw 'Input preparation failed' }
docker compose -f $RoutingCompose config --quiet
docker compose -f $RoutingCompose pull
docker compose -f $RoutingCompose up -d --wait --wait-timeout 3600
if ($LASTEXITCODE -ne 0) { docker compose -f $RoutingCompose logs --tail 100; throw 'Valhalla failed to start' }
python -B scripts/smoke_valhalla.py
```

Первая сборка на проверенной машине заняла около 32 минут. Для наблюдения в отдельном окне PowerShell используйте `docker compose -f infrastructure/valhalla/compose.yaml logs -f valhalla`. `Ctrl+C` останавливает просмотр. Если процесс завершился с ошибкой, `docker compose -f $RoutingCompose ps -a` покажет код выхода, а логи сохранят причину.

`prepare_data.py` повторно использует кэшированные загрузки. Манифест `infrastructure/valhalla/.local/manifest.json` содержит метаданные источников, даты, SHA-256, диапазон расписания HSL и даты импорта. Проверка OSM сравнивает файл с опубликованным MD5. Проверка GTFS читает ZIP CRC, обязательные таблицы, календарь и координаты остановок относительно полигона Geofabrik. При несовпадении MD5 можно удалить указанный в диагностике PBF и повторить подготовку.

## Данные и конфигурация

- Образ `ghcr.io/valhalla/valhalla-scripted:3.9.3` закреплён по digest в Compose. [Пакет Valhalla](https://github.com/valhalla/valhalla/pkgs/container/valhalla-scripted)
- OSM — экстракт Финляндии `finland-261210.osm.pbf`, снимок данных участников OpenStreetMap. Полигон используется для проверки покрытия всей сети HSL, включая пригороды. Сохраните скачанный PBF и MD5 для воспроизведения после окончания хранения датированного файла у провайдера. [Файлы Geofabrik](https://download.geofabrik.de/europe/finland.html) · [Лицензия OSM](https://www.openstreetmap.org/copyright)
- Статический GTFS — `https://infopalvelut.storage.hsldev.com/gtfs/hsl.zip`, обновляется HSL ежедневно. Архив сохраняется целиком, а в граф импортируются рейсы первых 14 календарных дней расписания с учётом исключений. Это ограничивает объём `stop_times.txt` в памяти сборщика. [HSL Open Data](https://www.hsl.fi/en/hsl/open-data)
- Compose использует официальный образ с собственным коротким `entrypoint`. Он передаёт `mjolnir.transit_feeds_dir` с подпапкой `hsl`, строит административную и часовую базы, затем вызывает `valhalla_ingest_transit`, `valhalla_convert_transit`, `valhalla_build_tiles` и `valhalla_build_extract`. При первой сборке `valhalla_build_timezones` загружает границы часовых поясов версии `2026f` из GitHub Releases. `BUILD_THREADS=2` задаёт параллелизм сборки. Сервис запускается после проверки наличия дорожных и транспортных тайлов. [Конфигурация Docker для Valhalla 3.9.3](https://github.com/valhalla/valhalla/blob/3.9.3/docker/scripts/configure_valhalla.sh) · [Сборка базы часовых поясов](https://github.com/valhalla/valhalla/blob/3.9.3/scripts/valhalla_build_timezones)
- Compose монтирует `.local` в `/inputs` для чтения и том графов в `/graphs` для записи. Путь к фиду берётся из манифеста. В стандартном `entrypoint` официального образа за импорт отвечают `build_transit=True` и монтирование фидов в `/gtfs_feeds`. [Документация Docker-образа](https://github.com/valhalla/valhalla/blob/3.9.3/docker/README.md)

## Обновление расписания

```powershell
python -B infrastructure/valhalla/prepare_data.py --refresh-gtfs
if ($LASTEXITCODE -ne 0) { throw 'GTFS refresh failed' }
docker compose -f $RoutingCompose restart valhalla
docker compose -f $RoutingCompose up -d --wait --wait-timeout 3600
python -B scripts/smoke_valhalla.py
```

Граф хранится в именованном томе `mas-valhalla-helsinki_graphs` и выбирается по контрольным суммам данных, образу и сценарию сборки. Старые графы остаются доступны в томе. На обычном перезапуске ищите строку `Reusing graph` в логах. `docker compose -f $RoutingCompose down` останавливает сервис и сохраняет том.

## Проверки HTTP и повторного запуска

```powershell
$Before = 'infrastructure/valhalla/.local/smoke-before-restart.json'
$After = 'infrastructure/valhalla/.local/smoke-after-restart.json'
python -B scripts/smoke_valhalla.py --report $Before
if ($LASTEXITCODE -ne 0) { throw 'Initial HTTP checks failed' }
docker compose -f $RoutingCompose restart valhalla
docker compose -f $RoutingCompose up -d --wait --wait-timeout 3600
docker compose -f $RoutingCompose logs --tail 30 valhalla
python -B scripts/smoke_valhalla.py --report $After
if ($LASTEXITCODE -ne 0) { throw 'HTTP checks after restart failed' }
$FirstStatus = (Get-Content $Before -Raw | ConvertFrom-Json).tests | Where-Object name -eq 'status'
$SecondStatus = (Get-Content $After -Raw | ConvertFrom-Json).tests | Where-Object name -eq 'status'
if ($FirstStatus.response.tileset_last_modified -ne $SecondStatus.response.tileset_last_modified) {
    throw 'Tileset timestamp changed after restart'
}
```

Отчёт содержит полные запросы и ответы. Маршрут `multimodal` отправляется с `date_time.type=1` и ближайшей будущей рабочей датой из импортированного календаря. Для воспроизведения можно передать `--date YYYY-MM-DD`, если этот день входит в импортированный календарь. Проверка пересадки требует две разные линии с согласованным временем остановок. Матрицы проверяются для `pedestrian` и `auto` через `/sources_to_targets`. [Маршруты](https://valhalla.github.io/valhalla/api/route/api-reference/) · [Матрицы](https://valhalla.github.io/valhalla/api/matrix/) · [Статус](https://valhalla.github.io/valhalla/api/status/)
