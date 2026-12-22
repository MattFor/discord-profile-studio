import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parents[1] / "extension" / "describe.test.js"
NODE = shutil.which("node")


@pytest.mark.skipif(NODE is None, reason="requires Node.js")
def test_the_extension_describes_what_plays():
    result = subprocess.run(  # noqa: S603
        [str(NODE), "--test", str(SCRIPT)], capture_output=True, encoding="utf-8", check=False
    )

    assert result.returncode == 0, result.stdout + result.stderr
