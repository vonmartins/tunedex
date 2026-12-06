"""A test client for ``tunedex rpc``: a server in a thread, or a real process, over pipes.

Every message the server sends is checked against the protocol's JSON Schemas.
"""

import json
import os
import queue
import subprocess
import sys
import threading
from collections.abc import Callable
from pathlib import Path
from typing import IO, Any

from jsonschema import Draft202012Validator
from referencing import Registry, Resource

from tunedex.home import Home
from tunedex.rpc import Server, schema

Message = dict[str, Any]


def registry() -> Registry:
    resources = []
    for name in schema.files():
        document = schema.load(name)
        resources.append((document["$id"], Resource.from_contents(document)))
    return Registry().with_resources(resources)


_REGISTRY = registry()


def check(document: Any, schema_document: dict[str, Any]) -> None:
    """Raise ``jsonschema.ValidationError`` when ``document`` does not match."""
    Draft202012Validator(schema_document, registry=_REGISTRY).validate(document)


class Client:
    """Sends requests and gathers responses and notifications from a server's output."""

    def __init__(self, to_server: IO[bytes], from_server: IO[bytes]) -> None:
        self._to = to_server
        self._messages: queue.Queue[Message | None] = queue.Queue()
        self.notifications: list[Message] = []
        self.sent: dict[Any, str] = {}
        self._next = 0
        self._reader = threading.Thread(target=self._read, args=(from_server,), daemon=True)
        self._reader.start()
        self._pending: dict[Any, Message] = {}

    def _read(self, stream: IO[bytes]) -> None:
        for line in stream:
            self._messages.put(json.loads(line.decode("utf-8")))
        self._messages.put(None)

    def send_raw(self, data: bytes) -> None:
        self._to.write(data)
        self._to.flush()

    def send(self, method: str, params: Any = None, *, request_id: Any = None) -> Any:
        """Send a request; its id."""
        if request_id is None:
            self._next += 1
            request_id = self._next
        message: Message = {"jsonrpc": "2.0", "id": request_id, "method": method}
        if params is not None:
            message["params"] = params
        self.sent[request_id] = method
        self.send_raw(json.dumps(message).encode() + b"\n")
        return request_id

    def notify(self, method: str, params: Any) -> None:
        message = {"jsonrpc": "2.0", "method": method, "params": params}
        self.send_raw(json.dumps(message).encode() + b"\n")

    def next_message(self, timeout: float = 30) -> Message | None:
        message = self._messages.get(timeout=timeout)
        if message is None:
            return None
        if "id" not in message:
            check(message["params"], schema.params_schema(message["method"]))
            self.notifications.append(message)
        elif "result" in message and message["id"] in self.sent:
            check(message["result"], schema.result_schema(self.sent[message["id"]]))
        return message

    def response(self, request_id: Any, timeout: float = 30) -> Message:
        """The response to ``request_id``, keeping others for later."""
        while request_id not in self._pending:
            message = self.next_message(timeout)
            if message is None:
                raise EOFError("the server closed its output")
            if "id" in message:
                self._pending[message["id"]] = message
        return self._pending.pop(request_id)

    def call(self, method: str, params: Any = None) -> Any:
        """The result of a request; ``AssertionError`` with the error when it failed."""
        answer = self.response(self.send(method, params))
        assert "result" in answer, answer["error"]
        return answer["result"]

    def error(self, method: str, params: Any = None) -> Message:
        answer = self.response(self.send(method, params))
        assert "error" in answer, answer["result"]
        return answer["error"]

    def hello(self) -> Any:
        return self.call("rpc.hello", {"protocol": "1"})


class ThreadServer:
    """A server on ``home`` in a thread of this process, with a client connected to it."""

    def __init__(self, home: Path, **options: Any) -> None:
        in_read, in_write = os.pipe()
        out_read, out_write = os.pipe()
        self._server_in = os.fdopen(in_read, "rb")
        self._server_out = os.fdopen(out_write, "wb")
        self.server = Server(Home(home), self._server_in, self._server_out, **options)
        self.exit_code: int | None = None
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        self._client_in = os.fdopen(in_write, "wb")
        self.client = Client(self._client_in, os.fdopen(out_read, "rb"))

    def _run(self) -> None:
        try:
            self.exit_code = self.server.run()
        finally:
            self._server_out.close()

    def close(self, timeout: float = 30) -> int | None:
        if not self._client_in.closed:
            self._client_in.close()
        self._thread.join(timeout)
        return self.exit_code


def start_process(home: Path, *extra: str) -> tuple[subprocess.Popen[bytes], Client]:
    """``tunedex --home HOME rpc`` as a real process, with a client on its pipes."""
    process = subprocess.Popen(
        [sys.executable, "-m", "tunedex", "--home", str(home), "rpc", *extra],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    assert process.stdin is not None and process.stdout is not None
    return process, Client(process.stdin, process.stdout)


Hook = Callable[[str], None]
