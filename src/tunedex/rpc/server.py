"""The server: one JSON message per line on standard input and output.

The main thread reads messages and answers read methods at once, from a read-only view
of the library. A worker thread runs plan and apply requests one at a time, in the order
they came. Standard output carries only protocol messages; anything else goes to
standard error.
"""

import contextlib
import json
import math
import queue
import sys
import threading
import time
import traceback
from collections.abc import Callable, Generator
from dataclasses import dataclass, field
from importlib.metadata import version
from pathlib import Path
from typing import IO, Any, TypeVar, cast

from tunedex.enrich.cache import Cache
from tunedex.enrich.service import Services
from tunedex.errors import EXPECTED_ERRORS
from tunedex.home import Home
from tunedex.model.unmapped import JSONValue
from tunedex.rpc import methods, schema
from tunedex.rpc.cancel import Cancelled, Token
from tunedex.rpc.plans import PlanRegistry
from tunedex.rpc.protocol import (
    CANCELLED,
    HANDSHAKE_REQUIRED,
    INTERNAL_ERROR,
    INVALID_PARAMS,
    INVALID_REQUEST,
    METHOD_NOT_FOUND,
    PARSE_ERROR,
    PROTOCOL_VERSION,
    UNSUPPORTED_PROTOCOL,
    RpcError,
    error_response,
    expected_failure,
    notification,
    response,
)

C = TypeVar("C")

PROGRESS_INTERVAL_S = 0.1
"""At most ten progress notifications per second for one request."""

PROTOCOL_METHODS = ("rpc.hello", "rpc.schema")
NOTIFICATIONS = ("$/progress", "$/cancel")


def method_names() -> list[str]:
    """Every method the server offers here, in a stable order."""
    return [name for name in all_method_names() if methods.offered(name)]


def all_method_names() -> list[str]:
    """Every method of the protocol, including those whose dependencies are missing here."""
    return [*PROTOCOL_METHODS, *methods.READS, *methods.WORK]


@dataclass
class _Job:
    request_id: JSONValue
    method: str
    params: dict[str, Any]
    token: Token = field(default_factory=Token)


class _Progress:
    """``$/progress`` for one request, at most every ``PROGRESS_INTERVAL_S``.

    A report dropped for being too soon is kept, and sent by :meth:`flush` before the
    response, so the client always sees the last count.
    """

    def __init__(self, send: Callable[[dict[str, JSONValue]], None], job: _Job) -> None:
        self._send = send
        self._job = job
        self._last = -math.inf  # time.monotonic() may be small on a machine just started
        self._pending: dict[str, JSONValue] | None = None

    def report(self, stage: str, done: int, total: int | None, **extra: JSONValue) -> None:
        self._job.token.check()
        params: dict[str, JSONValue] = {"id": self._job.request_id, "stage": stage, "done": done}
        if total is not None:
            params["total"] = total
        params.update(extra)
        now = time.monotonic()
        if now - self._last >= PROGRESS_INTERVAL_S:
            self._last = now
            self._pending = None
            self._send(notification("$/progress", params))
        else:
            self._pending = params

    def flush(self) -> None:
        if self._pending is not None:
            self._send(notification("$/progress", self._pending))
            self._pending = None


class Server:
    """Serves the library of ``home`` on ``reader`` and ``writer``, binary streams.

    ``services`` makes the network services of enrich from its cache; tests replace it.
    ``before_work`` is called on the worker thread before each plan or apply request.
    """

    def __init__(
        self,
        home: Home,
        reader: IO[bytes],
        writer: IO[bytes],
        *,
        services: Callable[[Cache], Services] = Services.create,
        before_work: Callable[[str], None] | None = None,
    ) -> None:
        self.home = home
        self._in = reader
        self._out = writer
        self._services = services
        self._before_work = before_work
        self._lock = threading.Lock()
        self._jobs: queue.Queue[_Job | None] = queue.Queue()
        self._running: _Job | None = None
        self._closing = False
        self._greeted = False
        self._plans = PlanRegistry()
        self._reader = methods.Reader(home)

    # Running

    def run(self) -> int:
        """Serve until the input closes; the exit code."""
        if self.home.exists:
            # Bring an older library to the current schema, so it can be read read-only.
            with self.home.engine():
                pass
        worker = threading.Thread(target=self._work, name="tunedex-rpc-worker", daemon=True)
        worker.start()
        try:
            for line in self._in:
                self._handle(line)
        finally:
            self._closing = True
            with self._lock:
                if self._running is not None:
                    self._running.token.cancel()
            self._jobs.put(None)
            worker.join()
            self._reader.close()
        return 0

    def _send(self, message: dict[str, JSONValue]) -> None:
        data = json.dumps(message, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        with self._lock:
            try:
                self._out.write(data + b"\n")
                self._out.flush()
            except (BrokenPipeError, ValueError):  # the client went away
                pass

    # Messages

    def _handle(self, line: bytes) -> None:
        if not line.strip():
            return
        try:
            message = json.loads(line.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            self._send(error_response(None, RpcError(PARSE_ERROR, f"not JSON: {error}")))
            return
        if not isinstance(message, dict):
            self._send(error_response(None, RpcError(INVALID_REQUEST, "expected a JSON object")))
            return
        message = cast("dict[str, Any]", message)
        request_id = message.get("id")
        is_request = "id" in message
        if is_request and (
            isinstance(request_id, bool) or not isinstance(request_id, str | int | None)
        ):
            request_id = None
        method = message.get("method")
        if message.get("jsonrpc") != "2.0" or not isinstance(method, str):
            error = RpcError(INVALID_REQUEST, 'expected "jsonrpc": "2.0" and a "method"')
            self._send(error_response(request_id, error))
            return
        params = message.get("params", {})
        if not is_request:
            self._notified(method, params)
            return
        try:
            self._request(request_id, method, params)
        except RpcError as error:
            self._send(error_response(request_id, error))

    def _notified(self, method: str, params: Any) -> None:
        """A notification from the client: only ``$/cancel`` means something."""
        if method != "$/cancel" or not isinstance(params, dict):
            return
        target = cast("dict[str, Any]", params).get("id")
        with self._lock:
            if self._running is not None and self._running.request_id == target:
                self._running.token.cancel()

    def _request(self, request_id: JSONValue, method: str, params: Any) -> None:
        if method == "rpc.hello":
            self._send(response(request_id, self._hello(params)))
            return
        if not self._greeted:
            raise RpcError(HANDSHAKE_REQUIRED, "call rpc.hello first")
        if method == "rpc.schema":
            self._send(response(request_id, self._schema(params)))
        elif method in methods.READS:
            checked = self._checked(method, params)
            with self._reader.locked():
                answer = self._guarded(methods.READS[method], self._reader, checked)
            self._send(response(request_id, answer))
        elif method in methods.WORK and methods.offered(method):
            self._jobs.put(_Job(request_id, method, self._checked(method, params)))
        else:
            raise RpcError(METHOD_NOT_FOUND, f"no method {method}")

    def _checked(self, method: str, params: Any) -> dict[str, Any]:
        found = schema.problems(params, schema.params_schema(method))
        if found:
            raise RpcError(INVALID_PARAMS, "; ".join(found), {"problems": list(found)})
        return cast("dict[str, Any]", params)

    def _hello(self, params: Any) -> JSONValue:
        checked = self._checked("rpc.hello", params)
        wanted: str = checked["protocol"]
        major = PROTOCOL_VERSION.split(".")[0]
        if wanted.split(".")[0] != major:
            raise RpcError(
                UNSUPPORTED_PROTOCOL,
                f"this server speaks protocol {major}, not {wanted}",
                {"protocol": PROTOCOL_VERSION},
            )
        self._greeted = True
        return {
            "protocol": PROTOCOL_VERSION,
            "tunedex": version("tunedex"),
            "home": str(self.home.path),
            "library_exists": self.home.exists,
            "methods": cast("list[JSONValue]", method_names()),
            "notifications": list(NOTIFICATIONS),
        }

    def _schema(self, params: Any) -> JSONValue:
        name: str = self._checked("rpc.schema", params)["method"]
        if name in NOTIFICATIONS:
            return {"params": schema.params_schema(name), "defs": schema.load(schema.DEFS)}
        if name not in all_method_names():
            raise RpcError(INVALID_PARAMS, f"params.method: no method {name}")
        return {
            "params": schema.params_schema(name),
            "result": schema.result_schema(name),
            "defs": schema.load(schema.DEFS),
        }

    def _guarded(
        self, run: Callable[[C, dict[str, Any]], JSONValue], context: C, params: dict[str, Any]
    ) -> JSONValue:
        """``run``'s result, with tunedex's errors turned into protocol errors."""
        try:
            return run(context, params)
        except RpcError:
            raise
        except EXPECTED_ERRORS as error:
            raise expected_failure(error) from error
        except ValueError as error:  # paging values a schema cannot check
            raise RpcError(INVALID_PARAMS, str(error)) from error
        except Exception as error:
            traceback.print_exc(file=sys.stderr)
            raise RpcError(INTERNAL_ERROR, f"internal error: {error}") from error

    # The worker

    def _work(self) -> None:
        while (job := self._jobs.get()) is not None:
            if self._closing:
                continue
            with self._lock:
                self._running = job
            try:
                self._run_job(job)
            finally:
                with self._lock:
                    self._running = None

    def _run_job(self, job: _Job) -> None:
        progress = _Progress(self._send, job)
        work = methods.Work(
            home=self.home,
            plans=self._plans,
            services=self._services,
            folder_progress=lambda folder, seen: progress.report(
                "files", seen, None, folder=str(folder)
            ),
            steps=lambda done, total: progress.report("tracks", done, total),
            written=lambda done, total: progress.report("files_written", done, total),
            reads_paused=self._reader.paused,
            find_track=self._reader.track,
        )
        try:
            if self._before_work is not None:
                self._before_work(job.method)
            job.token.check()
            result = self._guarded(methods.WORK[job.method], work, job.params)
        except RpcError as error:
            progress.flush()
            self._send(error_response(job.request_id, error))
            return
        except Cancelled:
            self._send(error_response(job.request_id, RpcError(CANCELLED, "cancelled")))
            return
        progress.flush()
        self._send(response(job.request_id, result))


@contextlib.contextmanager
def _protected_stdout() -> Generator[IO[bytes]]:
    """The real standard output for the protocol; ``print`` goes to standard error meanwhile."""
    real = sys.stdout
    sys.stdout = sys.stderr
    try:
        yield real.buffer
    finally:
        sys.stdout = real


def serve(home: str | Path) -> int:
    """Serve the library of ``home`` on standard input and output until input closes."""
    with _protected_stdout() as out:
        return Server(Home(Path(home)), sys.stdin.buffer, out).run()
