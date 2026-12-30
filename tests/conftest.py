import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))


@pytest.fixture
def place(tmp_path):
    project, store = tmp_path / "paper", tmp_path / "store"
    project.mkdir()
    store.mkdir()
    return project, store
