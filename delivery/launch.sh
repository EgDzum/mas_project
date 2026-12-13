#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
mode=${1:-check}
export HEL_SESSION_KEY=offline
case "$mode" in
  stop) docker compose down; exit ;;
  check|start) ;;
  *) echo "Use check, start or stop" >&2; exit 2 ;;
esac
docker compose version
for archive in submission-v1.0.0.zip valhalla-hel-3.9.3.zip; do
  test -s "${HEL_PACKAGES:-.}/$archive" || { echo "Missing $archive" >&2; exit 1; }
done
docker compose build studio
docker compose run --rm -T prepare
docker compose up -d --wait valhalla
if [[ "$mode" == check ]]; then
  docker compose run --rm -T --no-deps studio python /entry.py check
  docker compose run --rm -T --no-deps studio python -m unittest tests.integration_routing.LiveRoutingTests.test_pilot_routes
  docker compose run --rm -T --no-deps studio python research_ui/test_engine.py
else
  key=${OPENROUTER_API_KEY:-}
  if [[ -z "$key" ]]; then
    read -r -s -p "OpenRouter API key: " key; echo
  fi
  [[ -n "$key" ]] || exit 1
  export HEL_SESSION_KEY="$key"
fi
docker compose up --no-build --no-deps --force-recreate -d --wait studio
echo "Helsinki Studio ($mode): http://127.0.0.1:${HEL_PORT:-8501}"
