"""Keep tests separate from player data. Real file checks require explicit opt-in."""
from pathlib import Path
import os
import tempfile
import pytest


_test_home = tempfile.TemporaryDirectory(prefix="cw-source-tests-", ignore_cleanup_errors=True)
os.environ.update(LOCALAPPDATA=_test_home.name, APPDATA=_test_home.name, KINGDOM_LOG_DIR=_test_home.name)


@pytest.fixture(scope="session")
def installed_game_image():
    base = os.environ.get("CROWNWATCH_GAME_DIR")
    if not base:
        pytest.skip("Set CROWNWATCH_GAME_DIR for read-only Steam file checks")
    path = Path(base) / "GameAssembly.dll"
    if not path.is_file():
        pytest.fail("CROWNWATCH_GAME_DIR must contain GameAssembly.dll")
    return path
