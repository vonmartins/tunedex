"""The core library must not depend on its interface layers."""

import subprocess
import sys

import pytest

from tunedex.waveform import available

CORE_PACKAGES = [
    "tunedex.model",
    "tunedex.store",
    "tunedex.snapshots",
    "tunedex.adapters",
    "tunedex.sources",
    "tunedex.enrich",
    "tunedex.duplicates",
    "tunedex.planning",
    "tunedex.query",
    "tunedex.artwork",
    "tunedex.timing",
    "tunedex.rpc",
]
if available():  # its modules need the optional waveform dependencies
    CORE_PACKAGES.insert(-1, "tunedex.waveform")
# Packages the protocol server builds on: none of them may import it.
BELOW_RPC = [p for p in CORE_PACKAGES if p != "tunedex.rpc"]


@pytest.mark.parametrize("module", CORE_PACKAGES)
def test_core_does_not_import_the_cli(module: str) -> None:
    code = (
        f"import sys, {module}, pkgutil, importlib\n"
        f"for info in pkgutil.walk_packages({module}.__path__, '{module}.'):\n"
        "    importlib.import_module(info.name)\n"
        "print(sorted(m for m in sys.modules if m == 'typer' or m.startswith('tunedex.cli')))"
    )
    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=True
    )

    assert result.stdout.strip() == "[]"


@pytest.mark.parametrize("module", BELOW_RPC)
def test_core_does_not_import_the_rpc_server(module: str) -> None:
    code = (
        f"import sys, {module}, pkgutil, importlib\n"
        f"for info in pkgutil.walk_packages({module}.__path__, '{module}.'):\n"
        "    importlib.import_module(info.name)\n"
        "print(sorted(m for m in sys.modules if m.startswith('tunedex.rpc')))"
    )
    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=True
    )

    assert result.stdout.strip() == "[]"
