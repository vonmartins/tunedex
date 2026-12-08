from collections.abc import Iterator
from pathlib import Path

import pytest

from tunedex.store import Store
from tunedex.waveform import available

# Waveform tests need the optional tunedex[waveforms] group.
collect_ignore_glob = [] if available() else ["*/waveform/*", "support/waveform.py"]


@pytest.fixture
def store(tmp_path: Path) -> Iterator[Store]:
    with Store.open(tmp_path / "library.db") as opened:
        yield opened
