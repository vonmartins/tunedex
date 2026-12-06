import hashlib
import shutil
from pathlib import Path
from typing import Any

import pytest

from support.audio import CLIPS, tagged_copy
from support.rpc import Client, ThreadServer
from tunedex.model.unmapped import JSONValue
from tunedex.rpc import server as rpc_server


def many(folder: Path, count: int) -> Path:
    folder.mkdir(parents=True)
    for n in range(count):
        shutil.copyfile(CLIPS / "silence.mp3", folder / f"{n:04}.mp3")
    return folder


def cancel_at(monkeypatch: pytest.MonkeyPatch, stage: str, done: int) -> None:
    """Cancel a request from inside it, when it reports ``done`` for ``stage``."""
    report = rpc_server._Progress.report  # pyright: ignore[reportPrivateUsage]

    def cancelling(self: Any, at: str, count: int, total: int | None, **extra: Any) -> None:
        if at == stage and count >= done:
            self._job.token.cancel()
        report(self, at, count, total, **extra)

    monkeypatch.setattr(rpc_server._Progress, "report", cancelling)  # pyright: ignore[reportPrivateUsage]


def test_progress_of_a_scan(client: Client, tmp_path: Path) -> None:
    folder = many(tmp_path / "music", 1000)

    request = client.send("plan.scan", {"folder": str(folder)})
    client.response(request)

    reports = [n["params"] for n in client.notifications]
    assert reports
    assert all(r["id"] == request and r["stage"] == "files" for r in reports)
    assert reports[-1]["done"] == 1000
    assert reports[-1]["folder"] == str(folder)


def test_progress_is_throttled(
    client: Client, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(rpc_server, "PROGRESS_INTERVAL_S", 3600.0)
    folder = many(tmp_path / "music", 1000)

    client.response(client.send("plan.scan", {"folder": str(folder)}))

    # The first report, then only the last one, kept and sent before the response.
    assert [n["params"]["done"] for n in client.notifications] == [250, 1000]


def test_cancelled_scan_plan(
    served: ThreadServer, client: Client, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cancel_at(monkeypatch, "files", 250)
    folder = many(tmp_path / "music", 600)

    request = client.send("plan.scan", {"folder": str(folder)})
    answer = client.response(request)

    assert answer["error"]["code"] == -32800
    assert len(served.server._plans) == 0  # pyright: ignore[reportPrivateUsage]


def test_cancel_through_the_protocol(home: Path, tmp_path: Path) -> None:
    import threading

    started, release = threading.Event(), threading.Event()

    def hold(method: str) -> None:
        started.set()
        release.wait(30)

    folder = many(tmp_path / "music", 10)
    server = ThreadServer(home, before_work=hold)
    try:
        client = server.client
        client.hello()
        request = client.send("plan.scan", {"folder": str(folder)})
        assert started.wait(30)
        client.notify("$/cancel", {"id": 9999})  # not running: nothing happens
        client.notify("$/cancel", {"id": request})
        client.call("library.revision")  # the cancel was read
        release.set()

        assert client.response(request)["error"]["code"] == -32800
    finally:
        release.set()
        server.close()


def digests(folder: Path) -> dict[str, str]:
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(folder.iterdir())}


def test_cancelled_tag_write_restores_the_files(
    client: Client, tmp_path: Path, home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "music"
    for n in range(5):
        tagged_copy(folder, "mp3", f"{n}.mp3", title=f"Song {n} [www.example.com]")
    scan = client.call("plan.scan", {"folder": str(folder)})
    client.call("plan.apply", {"plan_id": scan["plan_id"], "confirm": True})
    fix = client.call("plan.fix", {"only": ["remove_urls"]})
    client.call("plan.apply", {"plan_id": fix["plan_id"], "confirm": True})
    before = digests(folder)
    tags = client.call("plan.write_tags", {})
    cancel_at(monkeypatch, "files_written", 2)

    answer = client.response(
        client.send("plan.apply", {"plan_id": tags["plan_id"], "confirm": True})
    )

    assert answer["error"]["code"] == -32800
    assert digests(folder) == before
    assert any((home / "snapshots").rglob("*")), "the snapshot of the tags exists"


def test_cancelled_enrich_plan(home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from support.enrich import FakeClock, FakeFpcalc, catalogue
    from tunedex.enrich.cache import Cache
    from tunedex.enrich.service import Services
    from tunedex.model.track import Track
    from tunedex.store import Store

    home.mkdir()
    with Store.open(home / "library.db") as store:
        for n in range(3):
            file = tmp_path / f"{n}.mp3"
            file.write_bytes(b"audio")
            store.add_track(Track(path_origin=str(file), title=f"t{n}"))

    def services(cache: Cache) -> Services:
        clock = FakeClock()
        return Services.create(
            cache,
            transport=catalogue({}),
            clock=clock,
            sleep=clock.sleep,
            run=FakeFpcalc({}),
            which=lambda _name: "/usr/bin/fpcalc",
        )

    cancel_at(monkeypatch, "tracks", 1)
    server = ThreadServer(home, services=services)
    try:
        server.client.hello()
        answer = server.client.response(server.client.send("plan.enrich", {}))
    finally:
        server.close()

    assert answer["error"]["code"] == -32800


def test_first_report_is_sent_on_a_machine_just_started(monkeypatch: pytest.MonkeyPatch) -> None:
    sent: list[dict[str, JSONValue]] = []
    monkeypatch.setattr(rpc_server.time, "monotonic", lambda: 0.01)
    progress = rpc_server._Progress(sent.append, rpc_server._Job(1, "plan.scan", {}))  # pyright: ignore[reportPrivateUsage]

    progress.report("files", 1, None)

    assert len(sent) == 1
