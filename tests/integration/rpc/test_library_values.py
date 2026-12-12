"""library.values (specs/rpc-server)."""

from pathlib import Path

import pytest

from support.rpc import Client
from tunedex.model.track import Track
from tunedex.store import Store


@pytest.fixture
def genres(home: Path) -> None:
    home.mkdir(exist_ok=True)
    with Store.open(home / "library.db") as store:
        for n, genre in enumerate(["Techno"] * 3 + ["House"] * 2 + ["Disco"]):
            store.add_track(Track(path_origin=f"/music/{n}.mp3", genre=genre))


@pytest.mark.usefixtures("genres")
def test_values_over_rpc(client: Client) -> None:
    result = client.call("library.values", {"field": "genre", "limit": 2})

    assert {k: result[k] for k in ("field", "values", "total", "empty")} == {
        "field": "genre",
        "values": [{"value": "Techno", "count": 3}, {"value": "House", "count": 2}],
        "total": 3,
        "empty": 0,
    }


def test_unknown_field(client: Client) -> None:
    error = client.error("library.values", {"field": "mood"})

    assert error["data"]["code"] == "invalid_argument"
