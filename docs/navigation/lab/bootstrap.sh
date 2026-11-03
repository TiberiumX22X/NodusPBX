#!/bin/bash
set -euo pipefail
mkdir -p /lab/project
tar -xzpf /lab/work/original-project.tar.gz --strip-components=1 -C /lab/project
chmod 755 /lab /lab/project
cd /lab/project
python3 --version
pg_ctlcluster 17 main start
runuser -u postgres -- psql -v ON_ERROR_STOP=1 -c "CREATE ROLE nodus_test LOGIN SUPERUSER PASSWORD 'nodus_test'"
python3 -m venv /lab/venv
/lab/venv/bin/pip install -q -e 'server[dev,e2e]'
/lab/venv/bin/pip download -q --dest deploy/wheels setuptools wheel ./server 'vosk>=0.3.45'
mkdir -p /etc/asterisk
touch /etc/asterisk/pjsip_bans.conf
/lab/venv/bin/pip check
