import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPTS = sorted((Path(__file__).parents[1] / "extension").glob("*.test.js"))
NODE = shutil.which("node")


@pytest.mark.skipif(NODE is None, reason="requires Node.js")
@pytest.mark.parametrize("script", SCRIPTS, ids=lambda script: script.name)
def test_the_scripts_of_the_extension(script: Path):
    result = subprocess.run(  # noqa: S603
        [str(NODE), "--test", str(script)], capture_output=True, encoding="utf-8", check=False
    )

    assert result.returncode == 0, result.stdout + result.stderr
