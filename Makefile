.PHONY: install lint format typecheck test build extension icons clean

install:
	pip install -e ".[dev]"
	pre-commit install

lint:
	ruff check .

format:
	ruff format .

typecheck:
	basedpyright

test:
	pytest

build:
	python -m build

extension:
	mkdir -p dist
	rm -f dist/discord-profile-studio.xpi
	cd extension && python -m zipfile -c ../dist/discord-profile-studio.xpi *

# Needs cairosvg, which is not in the dev extra
icons:
	python tools/icons.py

clean:
	rm -rf build dist .pytest_cache .ruff_cache htmlcov .coverage
