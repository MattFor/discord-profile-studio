import tomllib
from pathlib import Path

ROOT = Path(__file__).parents[2]


# Hatch reads a name without a slash as "in any folder", which took files out of private/
def test_the_source_package_names_its_files_from_the_top():
    if not (project := ROOT / "pyproject.toml").is_file():
        return

    build = tomllib.loads(project.read_text(encoding="utf-8"))["tool"]["hatch"]["build"]
    names = build["targets"]["sdist"]["include"]

    assert names
    assert all(name.startswith("/") for name in names)
    assert not any("private" in name for name in names)
