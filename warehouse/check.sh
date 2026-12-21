#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
work=$(mktemp -d)
container=
cleanup() {
  if [[ -n "$container" ]]; then docker rm -f "$container" >/dev/null || true; fi
  rm -rf "$work"
}
trap cleanup EXIT
python_bin=${PYTHON:-python3}
if [[ -z "${PYTHON:-}" && -x .venv/bin/python ]]; then python_bin=.venv/bin/python; fi
"$python_bin" -m aegis.cli generate --out "$work/charges.ndjson"
if [[ "${1:-}" == --existing ]]; then
  shift
else
  CH_PASSWORD=$("$python_bin" -c 'import secrets; print(secrets.token_hex(24))')
  CH_USER=aegis
  export CH_USER CH_PASSWORD
  export CLICKHOUSE_USER="$CH_USER" CLICKHOUSE_PASSWORD="$CH_PASSWORD"
  container=$(docker run -d --rm --ulimit nofile=262144:262144 \
    -p 127.0.0.1::8123 -e CLICKHOUSE_USER -e CLICKHOUSE_PASSWORD \
    clickhouse/clickhouse-server:25.3.6.56)
  CH_PORT=$(docker port "$container" 8123/tcp | cut -d: -f2)
  export CH_PORT
  ready=false
  for _ in {1..60}; do
    if curl -fs --max-time 2 "http://127.0.0.1:$CH_PORT/ping" >/dev/null; then ready=true; break; fi
    sleep 1
  done
  if [[ "$ready" != true ]]; then echo "Timed out waiting for ClickHouse" >&2; exit 1; fi
fi
"$python_bin" warehouse/verify.py "$work/charges.ndjson" --test "$@"
