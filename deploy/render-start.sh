#!/usr/bin/env bash
set -euo pipefail
python manage.py check --deploy --fail-level ERROR
python manage.py check_portal --install-rooms
control=()
if gunicorn --help | grep -- "--no-control-socket" >/dev/null; then
    control=(--no-control-socket)
fi
exec gunicorn "${control[@]}" config.wsgi:application --bind "0.0.0.0:${PORT:-10000}" \
    --worker-class gthread --workers 1 --threads 6 --backlog 96 \
    --timeout 45 --graceful-timeout 20 --keep-alive 3 --worker-connections 100 \
    --limit-request-line 4094 --limit-request-fields 80 --limit-request-field_size 8190
