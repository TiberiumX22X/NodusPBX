PY ?= python3
VENV = .venv
BIN = $(VENV)/bin

.PHONY: keygen sign setup test lint check run dist dist-lite dist-full migrate web-install web-build web-test check-all e2e deploy-test asterisk-test

setup:
	$(PY) -m venv $(VENV)
	$(BIN)/pip install -q -e "server[dev]"

test:
	cd server && ../$(BIN)/python -m pytest -q

lint:
	$(BIN)/ruff check server scripts

check: lint test
	$(BIN)/python scripts/check_offline.py
	$(BIN)/python scripts/check_tips.py
	$(BIN)/python scripts/check_dups.py

web-install:
	cd web && npm ci

web-build:
	cd web && npm run build

web-test:
	cd web && npx vitest run

check-all: check web-test web-build

migrate:
	$(BIN)/alembic upgrade head

run:
	cd server && ../$(BIN)/uvicorn nodus.main:app --reload --port 8000

# Пакеты Python для установки без выхода в интернет (корпоративные сети с подменой сертификатов ломают pip)
wheels:
	rm -rf deploy/wheels && mkdir -p deploy/wheels
	$(BIN)/python -m pip download -q -d deploy/wheels setuptools wheel ./server
	-$(BIN)/python -m pip download -q -d deploy/wheels 'vosk>=0.3.45'  # распознавание речи, необязательно

# dist — для обновлений (без исходников Asterisk, ~22 МБ); dist-full — для первой установки без интернета
# (с deploy/asterisk-src, ~55 МБ)
dist:
	@mkdir -p dist
	@date -u +%Y%m%dT%H%M%SZ > BUILD
	tar --owner=0 --group=0 --mode='u+rwX,go+rX,go-w' --exclude='.env' --exclude='.env.*' --exclude='*.log' --exclude='*/updates' --exclude="$$(basename $$(pwd))/deploy/asterisk-src" --exclude='.git' --exclude='.venv' --exclude='node_modules' --exclude="$$(basename $$(pwd))/dist" --exclude='__pycache__' \
	    --exclude='tests_e2e/out' --exclude='.pytest_cache' --exclude='.ruff_cache' --exclude='*.egg-info' \
	    -czf dist/NodusPBX.tar.gz -C .. $$(basename $$(pwd))
	@echo "dist/NodusPBX.tar.gz"

# Лёгкий архив для обновления станции, где зависимости уже стоят: без больших бинарных пакетов
# (vosk, psycopg_binary, cryptography, sqlalchemy, pydantic_core). Не годится для чистой установки
# без интернета и для случая, когда в server/pyproject.toml изменились зависимости: тогда `make dist`.
dist-lite:
	@mkdir -p dist
	@date -u +%Y%m%dT%H%M%SZ > BUILD
	tar --owner=0 --group=0 --mode='u+rwX,go+rX,go-w' --exclude='.env' --exclude='.env.*' --exclude='*.log' --exclude='*/updates' --exclude="$$(basename $$(pwd))/deploy/asterisk-src" --exclude='.git' --exclude='.venv' --exclude='node_modules' --exclude="$$(basename $$(pwd))/dist" --exclude='__pycache__' \
	    --exclude='tests_e2e/out' --exclude='.pytest_cache' --exclude='.ruff_cache' --exclude='*.egg-info' \
	    --exclude='deploy/wheels/vosk-*' --exclude='deploy/wheels/psycopg_binary-*' --exclude='deploy/wheels/cryptography-*' \
	    --exclude='deploy/wheels/sqlalchemy-*' --exclude='deploy/wheels/pydantic_core-*' \
	    -czf dist/NodusPBX-lite.tar.gz -C .. $$(basename $$(pwd))
	@echo "dist/NodusPBX-lite.tar.gz"

dist-full:
	@mkdir -p dist
	@date -u +%Y%m%dT%H%M%SZ > BUILD
	tar --owner=0 --group=0 --mode='u+rwX,go+rX,go-w' --exclude='.env' --exclude='.env.*' --exclude='*.log' --exclude='*/updates' --exclude='.git' --exclude='.venv' --exclude='node_modules' --exclude="$$(basename $$(pwd))/dist" --exclude='__pycache__' \
	    --exclude='tests_e2e/out' --exclude='.pytest_cache' --exclude='.ruff_cache' --exclude='*.egg-info' \
	    -czf dist/NodusPBX-full.tar.gz -C .. $$(basename $$(pwd))
	@echo "dist/NodusPBX-full.tar.gz"

# Подпись обновления: make keygen KEYFILE=~/nodus-release.key (один раз; открытый ключ ляжет в deploy/release.pub),
# затем после make dist: make sign KEYFILE=~/nodus-release.key (рядом с архивом появится .sig)
keygen:
	$(BIN)/python -m nodus.release keygen $(KEYFILE) deploy/release.pub

sign:
	$(BIN)/python -m nodus.release sign $(KEYFILE) dist/NodusPBX.tar.gz dist/NodusPBX.tar.gz.sig

# Браузерный сценарий (нужны playwright и Chromium: pip install -e "server[e2e]"; сервер БД из NODUS_TEST_ADMIN_URL)
e2e: web-build
	$(BIN)/python tests_e2e/run_e2e.py

# Проверка install.sh и update.sh с откатом на этой машине (нужен root и PostgreSQL)
deploy-test:
	bash tests_e2e/test_deploy.sh

# Живая проверка на настоящем Asterisk (нужны asterisk, unixODBC, PostgreSQL; root)
asterisk-test:
	cd server && NODUS_LIVE=1 ../$(BIN)/python -m pytest -q -x tests/test_live_asterisk.py

# Живая проверка репликации двух узлов на настоящем PostgreSQL (root; кластеры ha_a и ha_b)
ha-test:
	cd server && NODUS_LIVE=1 ../$(BIN)/python -m pytest -q -x tests/test_live_ha.py
