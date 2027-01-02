#!/usr/bin/env bash
set -euo pipefail
python -m pip install --disable-pip-version-check -r requirements.txt
# Static collection needs neither network database access nor migrations.
python manage.py collectstatic --noinput --verbosity 0
