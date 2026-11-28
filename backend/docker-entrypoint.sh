#!/bin/sh
# api: run migrations + base seed, then serve. worker: wait for schema, then run the background worker.
set -e
case "$1" in
  api)
    alembic upgrade head
    python -m app.seed
    exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers --forwarded-allow-ips="${FORWARDED_ALLOW_IPS:-*}" --workers "${API_WORKERS:-2}"
    ;;
  worker)
    until alembic current 2>/dev/null | grep -q "(head)"; do echo "waiting for migrations"; sleep 3; done
    exec python -m app.worker
    ;;
  *)
    exec "$@"
    ;;
esac
