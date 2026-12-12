#!/bin/bash
set -euo pipefail

manifest=/inputs/manifest.json
version=$(valhalla_service --version)
expected=$(jq -er '.valhalla.version' "$manifest")
if [[ "$version" != *"$expected"* ]]; then
    echo "Expected Valhalla $expected, found $version" >&2
    exit 1
fi

osm="/inputs/$(jq -er '.osm.path' "$manifest")"
feeds="/inputs/$(jq -er '.gtfs.feeds_path' "$manifest")"
test -s "$osm"
test -s "$feeds/hsl/stops.txt"

# Include data hashes and build logic in the cache key. Download timestamps do not affect it.
key=$({ jq -c '[.valhalla.image, .osm.sha256, .gtfs.feeds_path]' "$manifest"; sha256sum "$0"; } | sha256sum | cut -d ' ' -f 1)
root="/graphs/$key"
config="$root/valhalla.json"
exec 9>/graphs/build.lock
flock 9
if [[ -f "$root/ready" && -s "$root/tiles.tar" && -s "$config" ]]; then
    echo "Reusing graph $key (built $(cat "$root/ready"))"
else
    # Clear only an incomplete build for the current hash.
    rm -rf -- "$root"
    mkdir -p "$root/tiles" "$root/transit"
    cd "$root"
    echo "Building graph $key with $version"
    valhalla_build_config \
        --mjolnir-tile-dir "$root/tiles" \
        --mjolnir-tile-extract "$root/tiles.tar" \
        --mjolnir-admin "$root/admin.sqlite" \
        --mjolnir-timezone "$root/timezones.sqlite" \
        --mjolnir-transit-dir "$root/transit" \
        --mjolnir-transit-feeds-dir "$feeds" \
        --mjolnir-concurrency "$BUILD_THREADS" \
        | jq '.service_limits.status.allow_verbose = true' > "$config"

    valhalla_build_admins -c "$config" "$osm"
    valhalla_build_timezones > "$root/timezones.sqlite"
    test -s "$root/admin.sqlite"
    test -s "$root/timezones.sqlite"
    valhalla_ingest_transit -c "$config"
    if [[ -z $(find "$root/transit" -name '*.pbf' -size +0c -print -quit) ]]; then
        echo 'GTFS ingest produced no protobuf tiles' >&2
        exit 1
    fi
    valhalla_convert_transit -c "$config"
    valhalla_build_tiles -c "$config" "$osm"
    for level in 2 3; do
        if [[ ! -d "$root/tiles/$level" || -z $(find "$root/tiles/$level" -name '*.gph' -size +0c -print -quit) ]]; then
            echo "No completed level $level graph tiles" >&2
            exit 1
        fi
    done
    valhalla_build_extract -c "$config" -v
    test -s "$root/tiles.tar"
    date -u +%FT%TZ > "$root/ready.tmp"
    mv "$root/ready.tmp" "$root/ready"
    echo "Built road and transit graph $key"
fi
exec 9>&-
exec valhalla_service "$config" 2
