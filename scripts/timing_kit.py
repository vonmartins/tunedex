"""Timing calibration kit: how far each DJ app shifts beats, per file format.

Usage:
    python scripts/timing_kit.py build OUT_DIR [--lead-in silence|music]
    python scripts/timing_kit.py measure KIT_DIR [--mixxx DB] [--rekordbox XML]
                                                 [--traktor NML] [--serato]

``build`` writes synthetic tracks with a kick every 500 ms (120 BPM) whose first
attack is exactly at 1.000 s, encoded every way that matters for MP3 timing:
headers of each case (no Xing/Info, LAME tag, ffmpeg tag), variants that differ
only in header bytes, 48 kHz, and lossless or AAC containers. It needs ``lame``
and ``ffmpeg``. ``manifest.json`` records what each file is.

The user then analyzes the folder in each DJ app, and ``measure`` reads where
each app put the first beat. The truth is known (1.000 s), so the result is the
app's absolute shift for each file, with no app taken as the reference. Each
app's analyzer also has a small bias of its own, which the WAV row shows; the
column relative to it is the shift the decoder adds.
"""

import argparse
import base64
import hashlib
import json
import math
import shutil
import sqlite3
import struct
import subprocess
import sys
import tempfile
import urllib.parse
import wave
import xml.etree.ElementTree as ET
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

BPM = 120.0
PERIOD_S = 60 / BPM
FIRST_BEAT_S = 1.0
LENGTH_S = 60.0
# A first beat further than this from the truth means the analyzer missed (a wrong
# tempo or phase), not that the decoder shifted the audio.
MAX_SHIFT_S = 0.1


# ---------------------------------------------------------------------------
# Signal


def kick(sample_rate: int) -> list[float]:
    """One kick: a click for a sharp attack plus a decaying 150 -> 45 Hz sweep.

    Sample 0 is the attack: the first sample that is not silent.
    """
    samples: list[float] = []
    phase = 0.0
    for n in range(int(0.25 * sample_rate)):
        t = n / sample_rate
        freq = 45 + 105 * math.exp(-t / 0.03)
        phase += 2 * math.pi * freq / sample_rate
        body = math.sin(phase) * math.exp(-t / 0.12)
        click = math.sin(2 * math.pi * 3000 * t + math.pi / 2) * math.exp(-t / 0.002)
        samples.append(0.7 * body + 0.3 * click)
    return samples


LEAD_INS = ("silence", "music")
NOISE_LEVEL = 0.003  # about -50 dBFS: a quiet bed, as in a real master


def reference_frames(sample_rate: int, lead_in: str = "silence") -> bytes:
    """16-bit stereo PCM with a kick on every beat of a grid through FIRST_BEAT_S.

    With ``silence`` the file is digital silence until the first kick at
    FIRST_BEAT_S. With ``music`` it starts like a real track: kicks on the same grid
    from t=0 on, over a quiet noise bed that never lets a frame be silent.
    """
    if lead_in not in LEAD_INS:
        raise ValueError(f"unknown lead-in {lead_in!r}")
    total = int(LENGTH_S * sample_rate)
    signal = [0.0] * total
    if lead_in == "music":
        seed = 12345  # a fixed LCG, so every build is identical
        for n in range(total):
            seed = (seed * 1103515245 + 12345) & 0x7FFFFFFF
            signal[n] = NOISE_LEVEL * (seed / 0x3FFFFFFF - 1)
    one = kick(sample_rate)
    step = PERIOD_S * sample_rate
    k = 0
    if lead_in == "music":
        k = -math.floor(FIRST_BEAT_S / PERIOD_S)
    beat = round(FIRST_BEAT_S * sample_rate)
    while (start := beat + round(k * step)) < total:
        for i, value in enumerate(one[: total - start]):
            signal[start + i] += value
        k += 1
    out = bytearray()
    for value in signal:
        sample = max(-32767, min(32767, round(value * 0.8 * 32767)))
        out += struct.pack("<hh", sample, sample)
    return bytes(out)


def write_wav(path: Path, sample_rate: int, lead_in: str = "silence") -> None:
    with wave.open(str(path), "wb") as file:
        file.setnchannels(2)
        file.setsampwidth(2)
        file.setframerate(sample_rate)
        file.writeframes(reference_frames(sample_rate, lead_in))


# ---------------------------------------------------------------------------
# MP3 headers


def crc16(data: bytes) -> int:
    """CRC-16/ARC, the checksum of the LAME tag."""
    crc = 0
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = (crc >> 1) ^ 0xA001 if crc & 1 else crc >> 1
    return crc


_BITRATES = {
    True: [0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320],
    False: [0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160],
}
_RATES = {3: [44100, 48000, 32000], 2: [22050, 24000, 16000], 0: [11025, 12000, 8000]}


@dataclass(frozen=True)
class Frame:
    """The first MPEG audio frame of a file and its Xing/Info tag, if any."""

    offset: int  # byte offset of the frame in the file
    size: int
    tag: str  # "Xing", "Info", "VBRI" or "none"
    lame_offset: int | None  # offset of the LAME extension within the frame
    encoder: str | None
    crc_ok: bool | None

    @property
    def case(self) -> str:
        """The timing case: A (no tag), B (tag of another encoder), D (LAME tag), or grey."""
        if self.tag == "none":
            return "A"
        if self.tag == "VBRI":
            return "grey"
        encoder = self.encoder or ""
        if self.crc_ok and encoder.startswith("LAME"):
            return "D"
        if self.crc_ok and encoder[:4] in ("Lavc", "Lavf"):
            return "B"
        return "grey"


def _frame_header(data: bytes) -> tuple[int, int] | None:
    """Size and side-info length of a Layer III frame header, or None."""
    if len(data) < 4 or data[0] != 0xFF or (data[1] & 0xE0) != 0xE0:
        return None
    version, layer = (data[1] >> 3) & 3, (data[1] >> 1) & 3
    bitrate_index, rate_index = data[2] >> 4, (data[2] >> 2) & 3
    if version == 1 or layer != 1 or bitrate_index in (0, 15) or rate_index == 3:
        return None
    mpeg1 = version == 3
    rate = _RATES[version][rate_index]
    bitrate = _BITRATES[mpeg1][bitrate_index] * 1000
    size = (144 if mpeg1 else 72) * bitrate // rate + ((data[2] >> 1) & 1)
    mono = (data[3] >> 6) == 3
    side = (17 if mono else 32) if mpeg1 else (9 if mono else 17)
    return size, side


def first_frame(data: bytes) -> Frame:
    """Find the first frame after any ID3v2 tag and read its Xing/Info tag."""
    offset = 0
    while data[offset : offset + 3] == b"ID3":
        size_bytes = data[offset + 6 : offset + 10]
        size = 0
        for byte in size_bytes:
            size = (size << 7) | byte
        offset += size + 10 + (10 if data[offset + 5] & 0x10 else 0)
    while offset < len(data) - 4:
        header = _frame_header(data[offset : offset + 4])
        if header and _frame_header(data[offset + header[0] : offset + header[0] + 4]):
            break
        offset += 1
    else:
        raise ValueError("no MPEG audio frame found")
    size, side = header
    frame = data[offset : offset + size]
    start = 4 + side
    tag = frame[start : start + 4]
    if tag in (b"Xing", b"Info"):
        (flags,) = struct.unpack(">I", frame[start + 4 : start + 8])
        lame = start + 8 + sum(n for bit, n in ((1, 4), (2, 4), (4, 100), (8, 4)) if flags & bit)
        encoder = frame[lame : lame + 9].decode("latin1").rstrip("\0 ") or None
        crc_ok = None
        if len(frame) >= lame + 36:
            (stored,) = struct.unpack(">H", frame[lame + 34 : lame + 36])
            crc_ok = crc16(frame[: lame + 34]) == stored
        return Frame(offset, size, tag.decode(), lame, encoder, crc_ok)
    kind = "VBRI" if frame[36:40] == b"VBRI" else "none"
    return Frame(offset, size, kind, None, None, None)


def _with_crc(data: bytearray, frame: Frame) -> None:
    if frame.lame_offset is None:
        raise ValueError("no LAME tag to checksum")
    at = frame.offset + frame.lame_offset + 34
    struct.pack_into(">H", data, at, crc16(bytes(data[frame.offset : at])))


def header_variants(data: bytes) -> dict[str, bytes]:
    """Copies of a LAME-tagged MP3 that differ from it only in header bytes.

    The audio frames are untouched, so any difference between these files in an
    app comes from how the app reads the header.
    """
    frame = first_frame(data)
    if frame.lame_offset is None or not (frame.encoder or "").startswith("LAME"):
        raise ValueError("the source needs a LAME tag")
    lame = frame.offset + frame.lame_offset
    variants: dict[str, bytes] = {}

    for suffix, encoder in (("ffmpeg-string", b"Lavc62.11"), ("lame3-string", b"LAME3.100")):
        other = bytearray(data)
        other[lame : lame + 9] = encoder
        _with_crc(other, frame)
        variants[suffix] = bytes(other)

    bad = bytearray(data)
    at = lame + 34
    bad[at : at + 2] = bytes(b ^ 0xFF for b in bad[at : at + 2])
    variants["bad-crc"] = bytes(bad)

    bare = bytearray(data)
    bare[lame : lame + 36] = bytes(36)
    variants["no-lame-extension"] = bytes(bare)

    variants["no-info-frame"] = data[: frame.offset] + data[frame.offset + frame.size :]
    return variants


# ---------------------------------------------------------------------------
# Build


@dataclass(frozen=True)
class Encoding:
    name: str
    rate: int
    note: str
    command: Callable[[Path, Path], list[str]] | None  # (source wav, output) -> argv


def _ffmpeg(*options: str) -> Callable[[Path, Path], list[str]]:
    def command(source: Path, out: Path) -> list[str]:
        base = ["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-i", str(source)]
        return [*base, *options, str(out)]

    return command


def _lame(*options: str) -> Callable[[Path, Path], list[str]]:
    def command(source: Path, out: Path) -> list[str]:
        return ["lame", "--silent", *options, str(source), str(out)]

    return command


ENCODINGS = [
    Encoding("wav-44k.wav", 44100, "PCM, the analyzer's own bias", None),
    Encoding("aiff-44k.aiff", 44100, "PCM", _ffmpeg("-c:a", "pcm_s16be")),
    Encoding("flac-44k.flac", 44100, "lossless", _ffmpeg("-c:a", "flac")),
    Encoding("alac-44k.m4a", 44100, "lossless in MP4", _ffmpeg("-c:a", "alac")),
    Encoding("aac-44k.m4a", 44100, "AAC, priming in the MP4 edit list", _ffmpeg("-c:a", "aac")),
    Encoding("mp3-lame-cbr-44k.mp3", 44100, "LAME CBR 320", _lame("-b", "320")),
    Encoding("mp3-lame-vbr-44k.mp3", 44100, "LAME VBR V0", _lame("-V", "0")),
    Encoding("mp3-lame-notag-44k.mp3", 44100, "LAME CBR 320, no tag", _lame("-b", "320", "-t")),
    Encoding(
        "mp3-ffmpeg-cbr-44k.mp3",
        44100,
        "ffmpeg CBR 320",
        _ffmpeg("-c:a", "libmp3lame", "-b:a", "320k"),
    ),
    Encoding(
        "mp3-ffmpeg-notag-44k.mp3",
        44100,
        "ffmpeg CBR 320, no tag",
        _ffmpeg("-c:a", "libmp3lame", "-b:a", "320k", "-write_xing", "0"),
    ),
    Encoding("wav-48k.wav", 48000, "PCM", None),
    Encoding("mp3-lame-cbr-48k.mp3", 48000, "LAME CBR 320", _lame("-b", "320")),
    Encoding("mp3-lame-notag-48k.mp3", 48000, "LAME CBR 320, no tag", _lame("-b", "320", "-t")),
    Encoding(
        "mp3-ffmpeg-cbr-48k.mp3",
        48000,
        "ffmpeg CBR 320",
        _ffmpeg("-c:a", "libmp3lame", "-b:a", "320k"),
    ),
]
HEADER_SOURCE = "mp3-lame-cbr-44k.mp3"
HEADER_NOTES = {
    "ffmpeg-string": "same audio as LAME CBR, encoder string set to Lavc (valid CRC)",
    "lame3-string": "same audio as LAME CBR, encoder string set to LAME3.100 (valid CRC)",
    "bad-crc": "same audio as LAME CBR, LAME tag CRC broken",
    "no-lame-extension": "same audio as LAME CBR, Info tag without LAME extension",
    "no-info-frame": "same audio as LAME CBR, Info frame removed",
}


# Real files carry ID3v2 tags, often with a large cover, before the first frame.
ID3_SOURCES = [
    ("mp3-lame-cbr-44k.mp3", "lame"),
    ("mp3-ffmpeg-cbr-44k.mp3", "ffmpeg"),
    ("mp3-lame-notag-44k.mp3", "notag"),
]


def add_id3(path: Path, version: int) -> None:
    """Prepend an ID3v2 tag with a title and a 300 KB front cover, as real files have."""
    from mutagen.id3 import APIC, ID3, TIT2

    tags = ID3()
    tags.add(TIT2(encoding=3, text=[path.stem]))
    cover = b"\xff\xd8\xff\xe0" + bytes(range(256)) * 1200 + b"\xff\xd9"
    tags.add(APIC(encoding=3, mime="image/jpeg", type=3, desc="Cover", data=cover))
    tags.save(path, v2_version=version)


# What a beatshift fixer could do to an MP3, each applied to a file with a LAME tag
# (case D) and one without any tag (case A). A file without a tag cannot say how
# much delay it carries, so its re-encodes trim LAME's 576 + 529 samples first.
LAME_TOTAL_DELAY = 576 + 529
FIXES = {
    "remux": ("-c:a", "copy"),
    "mp3-320": ("-c:a", "libmp3lame", "-b:a", "320k"),
    "mp3-v0": ("-c:a", "libmp3lame", "-q:a", "0"),
}
FIX_SOURCES = [("mp3-lame-cbr-44k.mp3", "lame"), ("mp3-lame-notag-44k.mp3", "notag")]


def fix_command(fix: str, source: Path, out: Path, *, untagged: bool) -> list[str]:
    """The ffmpeg command for one fixer variant."""
    argv = ["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-i", str(source)]
    if untagged and fix != "remux":
        argv += ["-af", f"atrim=start_sample={LAME_TOTAL_DELAY},asetpts=PTS-STARTPTS"]
    return [*argv, *FIXES[fix], str(out)]


def _run(argv: list[str]) -> None:
    subprocess.run(argv, check=True)  # noqa: S603 - argv is built from constants and paths


def build(out: Path, lead_in: str = "silence") -> list[dict[str, object]]:
    for tool in ("lame", "ffmpeg"):
        if shutil.which(tool) is None:
            raise SystemExit(f"{tool} is needed to build the kit")
    out.mkdir(parents=True, exist_ok=True)
    entries: list[dict[str, object]] = []
    with tempfile.TemporaryDirectory() as temp:
        sources = {rate: Path(temp) / f"ref-{rate}.wav" for rate in (44100, 48000)}
        for rate, path in sources.items():
            write_wav(path, rate, lead_in)
        for encoding in ENCODINGS:
            target = out / encoding.name
            if encoding.command is None:
                shutil.copyfile(sources[encoding.rate], target)
            else:
                _run(encoding.command(sources[encoding.rate], target))
            entries.append({"file": encoding.name, "rate": encoding.rate, "note": encoding.note})
    source = (out / HEADER_SOURCE).read_bytes()
    for suffix, data in header_variants(source).items():
        name = f"mp3-hdr-{suffix}-44k.mp3"
        (out / name).write_bytes(data)
        entries.append({"file": name, "rate": 44100, "note": HEADER_NOTES[suffix]})
    for source_name, case in ID3_SOURCES:
        for version in (3, 4):
            name = f"mp3-id3v2{version}-{case}-44k.mp3"
            shutil.copyfile(out / source_name, out / name)
            add_id3(out / name, version)
            note = f"{source_name} with an ID3v2.{version} tag and a 300 KB cover"
            entries.append({"file": name, "rate": 44100, "note": note})
    for source_name, case in FIX_SOURCES:
        for fix in FIXES:
            name = f"fix-{fix}-from-{case}-44k.mp3"
            _run(fix_command(fix, out / source_name, out / name, untagged=case == "notag"))
            note = f"fixer {fix} of {source_name}"
            entries.append({"file": name, "rate": 44100, "note": note})
    for entry in entries:
        data = (out / str(entry["file"])).read_bytes()
        entry["sha256"] = hashlib.sha256(data).hexdigest()
        if str(entry["file"]).endswith(".mp3"):
            frame = first_frame(data)
            entry.update(case=frame.case, tag=frame.tag, encoder=frame.encoder, crc_ok=frame.crc_ok)
    manifest = {
        "bpm": BPM,
        "first_beat_s": FIRST_BEAT_S,
        "length_s": LENGTH_S,
        "lead_in": lead_in,
        "lame": _version(["lame", "--version"]),
        "ffmpeg": _version(["ffmpeg", "-version"]),
        "files": entries,
    }
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return entries


def _version(argv: list[str]) -> str:
    result = subprocess.run(argv, capture_output=True, text=True, check=False)  # noqa: S603
    return result.stdout.splitlines()[0] if result.stdout else "?"


# ---------------------------------------------------------------------------
# Readers: first beat (seconds) and BPM per file name, for each app


Grids = dict[str, tuple[float, float]]


def mixxx_grids(db: Path, kit: Path) -> Grids:
    from tunedex.adapters.mixxx.beats import grid_from_mixxx

    grids: Grids = {}
    with sqlite3.connect(f"file:{db}?mode=ro", uri=True) as connection:
        rows = connection.execute(
            "SELECT l.directory, l.filename, t.beats_version, t.beats, t.samplerate"
            " FROM library t JOIN track_locations l ON t.location = l.id"
            " WHERE t.beats IS NOT NULL"
        )
        for directory, filename, version, blob, rate in rows:
            if Path(directory).resolve() != kit.resolve() or not rate:
                continue
            grid = grid_from_mixxx(version, bytes(blob), rate)
            if grid is not None:
                first = grid.markers[0]
                grids[filename] = (first.position_us / 1e6, first.bpm)
    return grids


def rekordbox_grids(xml: Path, folder: str | None = None) -> Grids:
    """Grids by file name, only for files in a folder named ``folder`` when given."""
    grids: Grids = {}
    for track in ET.parse(xml).getroot().iter("TRACK"):  # noqa: S314 - a file the user exported
        location, tempo = track.get("Location"), track.find("TEMPO")
        if location and tempo is not None:
            parts = urllib.parse.unquote(location).replace("\\", "/").rsplit("/", 2)
            if folder is not None and (len(parts) < 3 or parts[-2] != folder):
                continue
            name = parts[-1]
            grids[name] = (float(tempo.get("Inizio", "nan")), float(tempo.get("Bpm", "nan")))
    return grids


def traktor_grids(nml: Path) -> Grids:
    grids: Grids = {}
    for entry in ET.parse(nml).getroot().iter("ENTRY"):  # noqa: S314 - a file the user exported
        location, tempo = entry.find("LOCATION"), entry.find("TEMPO")
        grid = next((c for c in entry.iter("CUE_V2") if c.get("TYPE") == "4"), None)
        if location is not None and tempo is not None and grid is not None:
            name = location.get("FILE", "")
            grids[name] = (float(grid.get("START", "nan")) / 1000, float(tempo.get("BPM", "nan")))
    return grids


def parse_serato_beatgrid(payload: bytes) -> tuple[float, float]:
    """First marker position (s) and the grid's BPM from a ``Serato BeatGrid`` payload."""
    if payload[:2] != b"\x01\x00":
        raise ValueError("unknown Serato BeatGrid version")
    (count,) = struct.unpack(">I", payload[2:6])
    if count < 1:
        raise ValueError("empty Serato BeatGrid")
    (first,) = struct.unpack(">f", payload[6:10])
    last = 6 + 8 * (count - 1)
    _, bpm = struct.unpack(">ff", payload[last : last + 8])
    return first, bpm


def _serato_payload(path: Path) -> bytes | None:
    import mutagen
    from mutagen.id3 import ID3

    try:
        tags = ID3(path)
    except Exception:  # not an ID3 file: try FLAC and MP4 tags
        tags = None
    if tags is not None:
        frame = tags.get("GEOB:Serato BeatGrid")
        return None if frame is None else bytes(frame.data)
    audio = mutagen.File(path)  # pyright: ignore[reportPrivateImportUsage]
    if audio is None or audio.tags is None:
        return None
    for key in ("SERATO_BEATGRID", "----:com.serato.dj:beatgrid"):
        if key in audio.tags:
            value = audio.tags[key][0]
            raw = bytes(value) if isinstance(value, bytes | bytearray) else str(value).encode()
            decoded = base64.b64decode(b"".join(raw.split()) + b"===")
            marker = b"Serato BeatGrid\x00"
            return decoded.split(marker, 1)[1] if marker in decoded else decoded
    return None


def serato_grids(kit: Path) -> Grids:
    grids: Grids = {}
    for path in sorted(kit.iterdir()):
        try:
            payload = _serato_payload(path)
            if payload:
                grids[path.name] = parse_serato_beatgrid(payload)
        except Exception as error:
            print(f"serato: {path.name}: {error}", file=sys.stderr)
    return grids


# ---------------------------------------------------------------------------
# Measure


def shift_ms(first_beat_s: float, bpm: float) -> float | None:
    """The app's shift from the truth, in ms, or None when the analyzer missed."""
    if not math.isfinite(first_beat_s) or abs(bpm - BPM) > 0.01 * BPM:
        return None
    period = 60 / bpm
    offset = (first_beat_s - FIRST_BEAT_S + period / 2) % period - period / 2
    return None if abs(offset) > MAX_SHIFT_S else offset * 1000


def _cell(grid: tuple[float, float] | None) -> str:
    if grid is None:
        return "-"
    value = shift_ms(*grid)
    return f"bpm {grid[1]:.2f}?" if value is None else f"{value:+.1f}"


def measure(kit: Path, apps: dict[str, Grids]) -> None:
    manifest = json.loads((kit / "manifest.json").read_text(encoding="utf-8"))
    files = [entry for entry in manifest["files"]]
    names = list(apps)
    print("Shift from the truth (first beat at 1.000 s), in ms; '-' means not found.")
    print("In brackets: minus the app's WAV at the same rate (the decoder's part).\n")
    width = max(len(entry["file"]) for entry in files)
    print(f"{'file':{width}}  {'case':4}  " + "  ".join(f"{n:>18}" for n in names))
    for entry in files:
        cells: list[str] = []
        for name in names:
            grid = apps[name].get(entry["file"])
            text = _cell(grid)
            base = apps[name].get(f"wav-{'48k' if entry['rate'] == 48000 else '44k'}.wav")
            here = shift_ms(*grid) if grid else None
            ref = shift_ms(*base) if base else None
            if here is not None and ref is not None:
                text += f" [{here - ref:+.1f}]"
            cells.append(f"{text:>18}")
        print(f"{entry['file']:{width}}  {entry.get('case', ''):4}  " + "  ".join(cells))
    print()
    for entry in files:
        print(f"{entry['file']}: {entry['note']}")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Timing calibration kit for DJ apps.")
    commands = parser.add_subparsers(dest="command", required=True)
    build_parser = commands.add_parser("build", help="write the kit")
    build_parser.add_argument("out", type=Path)
    build_parser.add_argument(
        "--lead-in", choices=LEAD_INS, default="silence", help="what comes before the first beat"
    )
    measure_parser = commands.add_parser("measure", help="compare the apps' grids with the truth")
    measure_parser.add_argument("kit", type=Path)
    measure_parser.add_argument("--mixxx", type=Path, help="mixxxdb.sqlite")
    measure_parser.add_argument("--rekordbox", type=Path, help="Rekordbox collection XML")
    measure_parser.add_argument("--traktor", type=Path, help="Traktor collection.nml")
    measure_parser.add_argument("--serato", action="store_true", help="read Serato tags in KIT")
    args = parser.parse_args(argv)
    if args.command == "build":
        for entry in build(args.out, args.lead_in):
            print(f"{entry['file']:34} {entry.get('case', ''):5} {entry['note']}")
        return
    apps: dict[str, Grids] = {}
    if args.mixxx:
        apps["mixxx"] = mixxx_grids(args.mixxx, args.kit)
    if args.rekordbox:
        apps["rekordbox"] = rekordbox_grids(args.rekordbox, args.kit.resolve().name)
    if args.traktor:
        apps["traktor"] = traktor_grids(args.traktor)
    if args.serato:
        apps["serato"] = serato_grids(args.kit)
    if not apps:
        parser.error("give at least one app to measure")
    measure(args.kit, apps)


if __name__ == "__main__":
    main()
