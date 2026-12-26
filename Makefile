.PHONY: install lint format typecheck test build extension languages fonts icons site clean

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
	python tools/extension.py

# https://dps.mattfor.com from site and docs, into dist/site. Needs uv
site:
	python tools/site.py

# After a change of a text in the window, or of a file in site/languages
languages:
	python tools/languages.py

# From the free fonts they are built of. The ones for site/languages/fonts are not in git
fonts:
	uv run tools/fonts.py

# Needs cairosvg, which is not in the dev extra
icons:
	python tools/icons.py

clean:
	rm -rf build dist .pytest_cache .ruff_cache htmlcov .coverage
