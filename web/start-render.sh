#!/usr/bin/env bash
set -euo pipefail

.venv/bin/python web/manage.py migrate --noinput
if [ "${KHDV_LOAD_DEMO:-0}" = 1 ]; then
  .venv/bin/python web/manage.py load_demo --students 60 --skip-existing
fi

exec .venv/bin/gunicorn --chdir web config.wsgi:application \
  --bind "0.0.0.0:${PORT:-10000}" --workers 1 --threads 2 --timeout 120
