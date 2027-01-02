.DEFAULT_GOAL := help
-include .env
export

HOST ?= 127.0.0.1
PORT ?= 8000

.PHONY: help install check-env run prod secret backup optimize purge test clean

help: ## Показати список команд
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  make %-9s %s\n", $$1, $$2}'

install: ## Встановити залежності
	uv sync

check-env:
	@test -n "$$ADMIN_PASSWORD" -a -n "$$SECRET_KEY" || { echo "Задайте ADMIN_PASSWORD і SECRET_KEY (змінні середовища або файл .env)"; exit 1; }

run: check-env ## Запуск для розробки з автоперезапуском
	uv run uvicorn app.main:app --reload --host $(HOST) --port $(PORT)

prod: check-env ## Запуск без автоперезапуску
	uv run uvicorn app.main:app --host $(HOST) --port $(PORT) --proxy-headers --forwarded-allow-ips=127.0.0.1

secret: ## Згенерувати SECRET_KEY
	@uv run python -c "import secrets; print(secrets.token_hex(32))"

backup: ## Зробити копію бази в backups/
	@mkdir -p backups
	@uv run python -c "import sqlite3, datetime as d; s = sqlite3.connect('sushi.db'); t = sqlite3.connect('backups/sushi-' + d.datetime.now().strftime('%Y%m%d-%H%M%S') + '.db'); s.backup(t); t.close(); s.close()"
	@echo "Копію збережено в backups/"

optimize: ## Стиснути вже завантажені фото (спершу make backup)
	uv run python -m scripts.optimize_photos

purge: ## Знеособити замовлення, старші за RETENTION_YEARS (ARGS=--dry-run лише показує)
	uv run python -m scripts.purge_orders $(ARGS)

test: ## Запустити тести (на тимчасовій базі, не чіпає sushi.db)
	uv run pytest -q

clean: ## Прибрати кеш Python
	find . -name __pycache__ -not -path './.venv/*' -prune -exec rm -rf {} +
