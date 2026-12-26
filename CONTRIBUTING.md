# Contributing

## Setup

```bash
python -m venv .venv
source .venv/bin/activate
make install
```

## Before a pull request

```bash
make lint
make typecheck
make test
```

To see the window as on a new computer, run `dps gui --first-launch`. It opens beside a running studio, with the default
size and the quick guide, and saves no layout. The favourites and the settings are the real ones.

## Conventions

- Ruff handles both linting and formatting; basedpyright runs in `recommended` mode.
