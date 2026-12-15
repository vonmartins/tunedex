import json
import threading
from pathlib import Path

import pytest

from support.audio import tagged_copy
from support.rpc import Client, ThreadServer, check
from tunedex.rpc import PROTOCOL_VERSION, methods, schema
from tunedex.rpc.server import method_names


def test_one_message_per_line_with_non_ascii_text(client: Client, tmp_path: Path) -> None:
    request = {
        "jsonrpc": "2.0",
        "id": "ñ-1",
        "method": "library.tracks",
        "params": {"where": ["title~Ñandú"]},
    }
    client.send_raw(json.dumps(request, ensure_ascii=False).encode("utf-8") + b"\n")

    answer = client.response("ñ-1")

    assert answer["result"]["tracks"] == []


def test_not_json_is_a_parse_error_and_serving_goes_on(served: ThreadServer) -> None:
    client = served.client
    client.send_raw(b"{not json\n")

    answer = client.response(None)
    hello = client.hello()

    assert answer["error"]["code"] == -32700
    assert hello["protocol"] == PROTOCOL_VERSION


@pytest.mark.parametrize(
    "line",
    [b"[1, 2]\n", b'{"id": 3, "method": "library.status"}\n', b'{"jsonrpc": "2.0", "id": 3}\n'],
)
def test_invalid_request(served: ThreadServer, line: bytes) -> None:
    served.client.send_raw(line)

    message = served.client.next_message()

    assert message is not None
    assert message["error"]["code"] == -32600


def test_input_closed_ends_the_server_with_code_0(served: ThreadServer) -> None:
    served.client.hello()

    assert served.close() == 0
    assert served.client.next_message() is None


def test_matching_version(served: ThreadServer, home: Path) -> None:
    hello = served.client.call("rpc.hello", {"protocol": "1"})

    assert hello["protocol"] == PROTOCOL_VERSION == "1.12.0"
    assert hello["tunedex"]
    assert hello["home"] == str(home)
    assert hello["library_exists"] is False
    assert hello["methods"] == method_names()
    assert hello["notifications"] == ["$/progress", "$/cancel"]


def test_unsupported_version(served: ThreadServer) -> None:
    error = served.client.error("rpc.hello", {"protocol": "2"})

    assert error["code"] == -32003
    assert "speaks protocol 1" in error["message"]


def test_no_handshake(served: ThreadServer) -> None:
    error = served.client.error("library.status")

    assert error["code"] == -32002
    assert "rpc.hello" in error["message"]


def test_method_not_found(client: Client) -> None:
    assert client.error("library.everything")["code"] == -32601


def test_schema_of_a_method(client: Client) -> None:
    found = client.call("rpc.schema", {"method": "library.tracks"})

    assert found["params"] == schema.params_schema("library.tracks")
    assert found["result"] == schema.result_schema("library.tracks")
    assert found["defs"]["$id"].endswith("/defs.json")


def test_schema_of_a_notification_and_of_nothing(client: Client) -> None:
    assert "result" not in client.call("rpc.schema", {"method": "$/progress"})
    assert client.error("rpc.schema", {"method": "nope"})["code"] == -32602


@pytest.mark.parametrize(
    ("params", "named"),
    [
        ({"limit": "ten"}, "params.limit"),
        ({"limit": 0}, "params.limit"),
        ({"limit": 5001}, "params.limit"),
        ({"offset": -1}, "params.offset"),
        ({"sort": {"descending": True}}, "params.sort.field"),
        ({"colour": 1}, "params.colour"),
    ],
)
def test_invalid_params(client: Client, params: dict[str, object], named: str) -> None:
    error = client.error("library.tracks", params)

    assert error["code"] == -32602
    assert named in error["message"]


def test_params_must_be_an_object(client: Client) -> None:
    assert client.error("library.tracks", [1])["code"] == -32602


def test_expected_failure_carries_the_cli_code(client: Client, tmp_path: Path) -> None:
    error = client.error("plan.scan", {"folder": str(tmp_path / "nowhere")})

    assert error["code"] == -32001
    assert error["data"]["code"] == "not_found"
    check(error["data"], schema.load("defs.json")["$defs"]["error_data"])


def test_unknown_where_field_is_an_invalid_rule(client: Client) -> None:
    error = client.error("library.tracks", {"where": ["colour=red"]})

    assert error["data"]["code"] == "invalid_rule"


def test_internal_error_keeps_serving(
    served: ThreadServer, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]
) -> None:
    def broken(reader: methods.Reader, params: methods.Params) -> None:
        raise RuntimeError("boom")

    monkeypatch.setitem(methods.READS, "library.status", broken)
    client = served.client
    client.hello()

    error = client.error("library.status")
    revision = client.call("library.revision")

    assert error["code"] == -32603
    assert "boom" in error["message"]
    assert "Traceback" in capfd.readouterr().err
    assert revision == {"revision": 0}


def test_browse_during_a_scan(home: Path, tmp_path: Path) -> None:
    started, release = threading.Event(), threading.Event()

    def hold(method: str) -> None:
        started.set()
        release.wait(30)

    music = tmp_path / "music"
    tagged_copy(music, "mp3", "a.mp3", title="A")
    server = ThreadServer(home, before_work=hold)
    try:
        client = server.client
        client.hello()
        scan = client.send("plan.scan", {"folder": str(music)})
        assert started.wait(30)

        tracks = client.call("library.tracks")
        release.set()
        planned = client.response(scan)

        assert tracks["total"] == 0
        assert planned["result"]["plan"]["tracks"][0]["change"] == "added"
    finally:
        release.set()
        server.close()


def test_queued_plans_run_in_order(home: Path, tmp_path: Path) -> None:
    order: list[str] = []
    release = threading.Event()

    def hold(method: str) -> None:
        order.append(method)
        release.wait(30)

    (tmp_path / "music").mkdir()
    server = ThreadServer(home, before_work=hold)
    try:
        client = server.client
        client.hello()
        first = client.send("plan.scan", {"folder": str(tmp_path / "music")})
        second = client.send("plan.write_tags", {})
        release.set()
        answered: list[object] = []
        while len(answered) < 2:
            message = client.next_message()
            assert message is not None
            if "id" in message:
                answered.append(message["id"])

        assert answered == [first, second]
        assert order == ["plan.scan", "plan.write_tags"]
    finally:
        release.set()
        server.close()
