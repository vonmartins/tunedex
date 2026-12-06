from collections.abc import Iterator
from pathlib import Path

import pytest

from support.rpc import Client, ThreadServer


@pytest.fixture
def home(tmp_path: Path) -> Path:
    return tmp_path / "home"


@pytest.fixture
def served(home: Path) -> Iterator[ThreadServer]:
    server = ThreadServer(home)
    yield server
    server.close()


@pytest.fixture
def client(served: ThreadServer) -> Client:
    served.client.hello()
    return served.client
