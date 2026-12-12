"""Download and validate the Helsinki inputs for the local Valhalla build."""

import argparse
import csv
import hashlib
import io
import json
import shutil
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.request import urlopen
from uuid import uuid4
from zipfile import BadZipFile, ZipFile


LOCAL = Path(__file__).resolve().parent / ".local"
OSM_URL = "https://download.geofabrik.de/europe/finland/finland-261210.osm.pbf"
BOUNDARY_URL = "https://download.geofabrik.de/europe/finland/finland.geojson"
GTFS_URL = "https://infopalvelut.storage.hsldev.com/gtfs/hsl.zip"
VALHALLA = "3.9.3"
IMAGE = (
    f"ghcr.io/valhalla/valhalla-scripted:{VALHALLA}"
    "@sha256:d438516425e785442562852d2f38d048478b6895bb15850491b81332f85bc4be"
)
# Valhalla 3.9.3 requires a calendar.txt entry for each imported service ID.
REQUIRED = {"agency.txt", "stops.txt", "routes.txt", "trips.txt", "stop_times.txt", "feed_info.txt", "calendar.txt"}
WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
IMPORT_DAYS = 14


def download(url, path, *, refresh=False):
    if path.is_file() and not refresh:
        return path
    print(f"Downloading {url}", flush=True)
    with staging(path.parent) as temporary:
        partial = temporary / path.name
        with urlopen(url, timeout=120) as response, partial.open("wb") as output:
            shutil.copyfileobj(response, output, length=1024 * 1024)
        partial.replace(path)
    return path


@contextmanager
def staging(parent):
    directory = parent / f".partial-{uuid4().hex}"
    directory.mkdir()
    try:
        yield directory
    finally:
        shutil.rmtree(directory)


def digest(path, algorithm="sha256"):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, algorithm).hexdigest()


def provenance(path, url):
    return {
        "url": url,
        "path": path.relative_to(LOCAL).as_posix(),
        "downloaded_at_utc": datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat(),
        "bytes": path.stat().st_size,
        "sha256": digest(path),
    }


@contextmanager
def csv_input(archive, name):
    with archive.open(name) as raw, io.TextIOWrapper(raw, encoding="utf-8-sig", newline="") as stream:
        yield stream


def rows(archive, name):
    if name in archive.namelist():
        with csv_input(archive, name) as stream:
            yield from csv.DictReader(stream)


def gtfs_date(value):
    return datetime.strptime(value, "%Y%m%d").date()


def schedule(archive):
    (info,) = rows(archive, "feed_info.txt")
    start = gtfs_date(info["feed_start_date"])
    end = gtfs_date(info["feed_end_date"])
    if end < start:
        raise ValueError("Invalid HSL feed_info date range")
    import_end = min(end, start + timedelta(days=IMPORT_DAYS - 1))
    calendar = list(rows(archive, "calendar.txt"))
    exceptions = list(rows(archive, "calendar_dates.txt"))
    days = {start + timedelta(days=i): set() for i in range((end - start).days + 1)}
    for row in calendar:
        first, last = gtfs_date(row["start_date"]), gtfs_date(row["end_date"])
        for day, services in days.items():
            if first <= day <= last and row[WEEKDAYS[day.weekday()]] == "1":
                services.add(row["service_id"])
    for row in exceptions:
        day = gtfs_date(row["date"])
        if day in days:
            if row["exception_type"] == "1":
                days[day].add(row["service_id"])
            elif row["exception_type"] == "2":
                days[day].discard(row["service_id"])
            else:
                raise ValueError(f"Invalid HSL calendar exception: {row}")
    services_with_trips = {row["service_id"] for row in rows(archive, "trips.txt")}
    active = {day: services & services_with_trips for day, services in days.items()}
    active = {day: services for day, services in active.items() if services}
    imported = {day: services for day, services in active.items() if day <= import_end}
    if not imported or max(imported) < date.today():
        raise ValueError("The import window has expired. Run again with --refresh-gtfs.")
    return {
        "feed_version": info.get("feed_version"),
        "valid_from": start.isoformat(),
        "valid_through": end.isoformat(),
        "first_active_date": min(active).isoformat(),
        "last_active_date": max(active).isoformat(),
        "imported_service_dates": [day.isoformat() for day in imported],
    }, imported


def inside_ring(lon, lat, ring):
    inside = False
    for (x1, y1), (x2, y2) in zip(ring, ring[1:]):
        if (y1 > lat) != (y2 > lat) and lon < x1 + (x2 - x1) * (lat - y1) / (y2 - y1):
            inside = not inside
    return inside


def check_coverage(archive, boundary):
    geometry = json.loads(boundary.read_text(encoding="utf-8"))
    polygons = {"Polygon": [geometry["coordinates"]], "MultiPolygon": geometry["coordinates"]}[geometry["type"]]
    points = []
    outside = []
    for row in rows(archive, "stops.txt"):
        lon, lat = float(row["stop_lon"]), float(row["stop_lat"])
        if not (-180 <= lon <= 180 and -90 <= lat <= 90):
            raise ValueError(f"Invalid coordinates for HSL stop {row['stop_id']}")
        points.append((lon, lat))
        if not any(inside_ring(lon, lat, outer) and not any(inside_ring(lon, lat, hole) for hole in holes)
                   for outer, *holes in polygons):
            outside.append(row["stop_id"])
    if outside or not points:
        raise ValueError(f"OSM polygon misses {len(outside)} of {len(points)} HSL locations: {outside[:10]}")
    lons, lats = zip(*points)
    return {"stop_count": len(points), "stop_bbox": [min(lons), min(lats), max(lons), max(lats)]}


def copy_rows(archive, output, name, key, values):
    with csv_input(archive, name) as source, (output / name).open("w", encoding="utf-8", newline="") as target:
        reader = csv.reader(source)
        header = next(reader)
        column = header.index(key)
        writer = csv.writer(target)
        writer.writerow(header)
        trip_column = header.index("trip_id")
        trip_ids = set()
        for row in reader:
            if row[column] in values:
                writer.writerow(row)
                if name == "trips.txt":
                    trip_ids.add(row[trip_column])
        return trip_ids


def write_feed(archive, output, imported):
    output.mkdir()
    names = set(archive.namelist())
    for name in {"agency.txt", "stops.txt", "routes.txt", "shapes.txt", "transfers.txt"} & names:
        with archive.open(name) as source, (output / name).open("wb") as target:
            shutil.copyfileobj(source, target)
    service_ids = set().union(*imported.values())
    trips = copy_rows(archive, output, "trips.txt", "service_id", service_ids)
    copy_rows(archive, output, "stop_times.txt", "trip_id", trips)
    if "frequencies.txt" in names:
        copy_rows(archive, output, "frequencies.txt", "trip_id", trips)
    # Keep one calendar entry per service and restrict its range to the import window.
    first, last = min(imported), max(imported)
    with (output / "calendar.txt").open("w", encoding="utf-8", newline="") as target:
        writer = csv.DictWriter(target, fieldnames=("service_id", *WEEKDAYS, "start_date", "end_date"))
        writer.writeheader()
        calendar = {row["service_id"]: row for row in rows(archive, "calendar.txt")}
        for service in sorted(service_ids):
            row = calendar.get(service, {"service_id": service, **dict.fromkeys(WEEKDAYS, "0")})
            start = max(first, gtfs_date(row["start_date"])) if service in calendar else first
            end = min(last, gtfs_date(row["end_date"])) if service in calendar else last
            if end < start:
                row.update(dict.fromkeys(WEEKDAYS, "0"))
                start, end = first, last
            row.update(start_date=start.strftime("%Y%m%d"), end_date=end.strftime("%Y%m%d"))
            writer.writerow(row)
    with (output / "calendar_dates.txt").open("w", encoding="utf-8", newline="") as target:
        writer = csv.DictWriter(target, fieldnames=("service_id", "date", "exception_type"))
        writer.writeheader()
        writer.writerows(row for row in rows(archive, "calendar_dates.txt")
                         if row["service_id"] in service_ids and first <= gtfs_date(row["date"]) <= last)
    with (output / "feed_info.txt").open("w", encoding="utf-8", newline="") as target:
        (info,) = rows(archive, "feed_info.txt")
        info.update(feed_start_date=min(imported).strftime("%Y%m%d"), feed_end_date=max(imported).strftime("%Y%m%d"))
        writer = csv.DictWriter(target, fieldnames=info)
        writer.writeheader()
        writer.writerow(info)
    return len(trips)


def prepare(refresh):
    downloads = LOCAL / "downloads"
    downloads.mkdir(parents=True, exist_ok=True)
    # Fetch and process HSL first so a long OSM download can be retried independently.
    boundary = download(BOUNDARY_URL, downloads / "finland.geojson")
    archive_path = download(GTFS_URL, downloads / "hsl.zip", refresh=refresh)
    gtfs = provenance(archive_path, GTFS_URL)
    feeds_path = LOCAL / "feeds" / (gtfs["sha256"] + "-" + digest(Path(__file__)))
    feeds_path.parent.mkdir(exist_ok=True)
    with ZipFile(archive_path) as archive:
        if len(archive.namelist()) != len(set(archive.namelist())):
            raise ValueError("Duplicate GTFS ZIP members")
        names = set(archive.namelist())
        missing = REQUIRED - names
        if missing:
            raise ValueError(f"Missing required GTFS tables: {sorted(missing)}")
        if damaged := archive.testzip():
            raise ValueError(f"Invalid GTFS CRC: {damaged}")
        schedule_info, imported = schedule(archive)
        gtfs.update(schedule_info, **check_coverage(archive, boundary))
        if not feeds_path.exists():
            print(f"Preparing GTFS for {min(imported)} through {max(imported)}", flush=True)
            with staging(feeds_path.parent) as temporary:
                staged = temporary / "feeds"
                staged.mkdir()
                write_feed(archive, staged / "hsl", imported)
                staged.rename(feeds_path)
    gtfs["feeds_path"] = feeds_path.relative_to(LOCAL).as_posix()

    md5_path = download(OSM_URL + ".md5", downloads / "finland.md5")
    osm_path = download(OSM_URL, downloads / "finland.osm.pbf")
    md5 = md5_path.read_text(encoding="ascii").split()[0]
    if digest(osm_path, "md5") != md5.lower():
        raise ValueError(f"Geofabrik MD5 mismatch. Remove {osm_path} and rerun.")
    osm = provenance(osm_path, OSM_URL)
    osm.update(published_md5=md5, checksum_url=OSM_URL + ".md5", boundary=provenance(boundary, BOUNDARY_URL))
    manifest = {"valhalla": {"image": IMAGE, "version": VALHALLA}, "osm": osm, "gtfs": gtfs}
    with staging(LOCAL) as temporary:
        result = temporary / "manifest.json"
        result.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        result.replace(LOCAL / "manifest.json")
    print(f"Validated inputs in {LOCAL / 'manifest.json'}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--refresh-gtfs", action="store_true", help="Download the current official HSL archive")
    args = parser.parse_args()
    try:
        prepare(args.refresh_gtfs)
    except (OSError, ValueError, BadZipFile, KeyError) as error:
        parser.exit(1, f"Input preparation failed: {error}\n")
