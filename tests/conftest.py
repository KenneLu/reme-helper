"""Shared test bootstrap.

The suites import ``main`` the same way the app runs it: with ``src/`` on
``sys.path``. Doing that here (instead of in every file) is what let the tests
move out of the repository root without touching how they import the tool.

Run the suites from the repository root, e.g. ``python tests/test_helper.py``.
"""

from __future__ import annotations

import atexit
import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent      # repository root
SRC = ROOT / "src"                                 # where main.py / i18n.py / guide.py live

for path in (str(SRC), str(ROOT)):
    if path not in sys.path:
        sys.path.insert(0, path)

_AUTO_SANDBOX: Path | None = None


def cleanup_test_sandbox() -> None:
    """Remove the auto-created test sandbox directory (safe to invoke before os._exit)."""
    global _AUTO_SANDBOX
    target = _AUTO_SANDBOX
    if target is None:
        return
    _AUTO_SANDBOX = None
    shutil.rmtree(target, ignore_errors=True)
    parent = target.parent
    try:
        if parent.is_dir() and not any(parent.iterdir()):
            parent.rmdir()
    except OSError:
        pass


def _ensure_test_isolation() -> None:
    """Ensure standalone test runs never touch the user's real %LOCALAPPDATA% or %TEMP%."""
    global _AUTO_SANDBOX
    # When invoked standalone (outside build.bat / CI where REME_HELPER_DATA_DIR is pinned),
    # isolate both data root and scratch root so tests never touch production %LOCALAPPDATA%
    # or %TEMP%\reme-helper\. When build.bat / CI already pins REME_HELPER_DATA_DIR, keep
    # REME_HELPER_SCRATCH_DIR as provided so temp_gate.py can still observe real temp leaks.
    if os.environ.get("REME_HELPER_DATA_DIR"):
        return
    base = ROOT / "build" / "test-sandbox"
    base.mkdir(parents=True, exist_ok=True)
    sandbox = Path(tempfile.mkdtemp(prefix=f"pid-{os.getpid()}-", dir=str(base)))
    _AUTO_SANDBOX = sandbox
    data_dir = sandbox / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    os.environ["REME_HELPER_DATA_DIR"] = str(data_dir)
    if not os.environ.get("REME_HELPER_SCRATCH_DIR"):
        scratch_dir = sandbox / "scratch"
        scratch_dir.mkdir(parents=True, exist_ok=True)
        os.environ["REME_HELPER_SCRATCH_DIR"] = str(scratch_dir)
    atexit.register(cleanup_test_sandbox)


_ensure_test_isolation()

# The suites print Chinese check names. When stdout is not a console - a CI pipe
# or a redirect - Windows Python falls back to the locale encoding, which on a
# hosted runner is cp1252, and every such print raises UnicodeEncodeError before
# the suite can report anything. Declare UTF-8 here so the suites behave the same
# wherever they run, and degrade instead of crashing while reporting.
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, OSError):  # not a TextIOWrapper, or already detached
        pass

#: Repository root - tests write their per-run logs here, next to the build.
TOOL = ROOT
#: Where the application sources live (main.py / i18n.py / guide.py).
SRC_DIR = SRC
