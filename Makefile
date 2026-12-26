.PHONY: install lint format typecheck test build extension clean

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
	cd extension && zip -qr ../dist/discord-profile-studio.xpi .

clean:
	rm -rf build dist .pytest_cache .ruff_cache htmlcov .coverage
