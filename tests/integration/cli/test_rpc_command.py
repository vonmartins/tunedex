import shutil
import subprocess
import sys
from pathlib import Path

from support.audio import CLIPS, picture_copy, tagged_copy
from support.images import png
from support.rpc import Client, start_process
from tunedex.model.paths import normalize_path


def test_started_by_an_app(tmp_path: Path) -> None:
    process, client = start_process(tmp_path / "h")
    hello = client.hello()
    assert process.stdin is not None
    process.stdin.close()

    assert process.wait(30) == 0
    assert hello["protocol"] == "1.12.0"
    assert client.next_message() is None


def test_nothing_created_by_reads_and_plans(tmp_path: Path) -> None:
    home = tmp_path / "new"
    music = tmp_path / "music"
    tagged_copy(music, "mp3", "a.mp3", title="A")
    process, client = start_process(home)
    client.hello()
    client.call("library.status")
    client.call("library.tracks")
    planned = client.call("plan.scan", {"folder": str(music)})
    assert process.stdin is not None
    process.stdin.close()

    assert process.wait(30) == 0
    assert planned["plan"]["tracks"]
    assert not home.exists()


def test_stray_prints_go_to_standard_error(tmp_path: Path) -> None:
    code = (
        "import sys\n"
        "from tunedex.rpc import methods, serve\n"
        "def noisy(reader, params):\n"
        "    print('stray output')\n"
        "    return {'revision': 0}\n"
        "methods.READS['library.revision'] = noisy\n"
        "sys.exit(serve(sys.argv[1]))\n"
    )
    process = subprocess.Popen(
        [sys.executable, "-c", code, str(tmp_path / "h")],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    assert process.stdin is not None and process.stdout is not None
    assert process.stderr is not None
    client = Client(process.stdin, process.stdout)
    client.hello()
    revision = client.call("library.revision")
    process.stdin.close()
    assert process.wait(30) == 0
    err = process.stderr.read()

    assert revision == {"revision": 0}
    assert client.next_message() is None
    assert b"stray output" in err


def test_end_to_end_apply(tmp_path: Path) -> None:
    home = tmp_path / "h"
    music = tmp_path / "music"
    tagged_copy(music, "mp3", "a.mp3", title="A")
    process, client = start_process(home)
    client.hello()
    planned = client.call("plan.scan", {"folder": str(music)})
    result = client.call("plan.apply", {"plan_id": planned["plan_id"], "confirm": True})
    page = client.call("library.tracks")
    assert process.stdin is not None
    process.stdin.close()

    assert process.wait(30) == 0
    assert result["status"] == "applied"
    assert [t["title"] for t in page["tracks"]] == ["A"]
    assert (home / "library.db").exists()


def test_end_to_end_session(tmp_path: Path) -> None:
    """The whole protocol against a real process, as an app uses it."""
    home = tmp_path / "home"
    music = tmp_path / "music"
    picture_copy(music, "mp3", [(3, png(8, 8))], name="covered.mp3")
    tagged_copy(music, "flac", "plain.flac", title="Plain [www.example.com]")
    big = tmp_path / "big"
    big.mkdir()
    for n in range(2000):
        shutil.copyfile(CLIPS / "silence.mp3", big / f"{n:04}.mp3")
    process, client = start_process(home)
    assert process.stdin is not None

    client.hello()
    planned = client.call("plan.scan", {"folder": str(music)})
    applied = client.call("plan.apply", {"plan_id": planned["plan_id"], "confirm": True})
    page = client.call("library.tracks", {"sort": {"field": "path"}, "limit": 1})
    cover = client.call("track.artwork", {"track": str(music / "covered.mp3")})
    fixed = client.call("plan.fix", {"only": ["remove_urls"]})
    client.call("plan.apply", {"plan_id": fixed["plan_id"], "confirm": True})
    tags = client.call("plan.write_tags", {})
    scan = client.send("plan.scan", {"folder": str(big)})
    client.notify("$/cancel", {"id": scan})
    cancelled = client.response(scan)
    still = client.call("library.revision")
    process.stdin.close()

    assert process.wait(60) == 0
    assert applied["status"] == "applied"
    assert (page["total"], len(page["tracks"])) == (2, 1)
    assert Path(cover["path"]).is_file()
    assert [t["path"] for t in tags["plan"]["tags"]] == [normalize_path(str(music / "plain.flac"))]
    # The cancel races with a fast scan: either it was cancelled, or it had finished.
    assert cancelled.get("error", {}).get("code", -32800) == -32800
    assert still["revision"] > 0
