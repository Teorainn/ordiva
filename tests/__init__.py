"""Test package.  Make the source tree importable without installing first."""

from contextlib import contextmanager
from pathlib import Path
import shutil
import sys
import uuid

ROOT = Path(__file__).resolve().parents[1]
_SRC = ROOT / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))


@contextmanager
def workspace_tmpdir():
    """Yield a short-lived directory inside the workspace.

    The suite writes scenario fixtures.  A plain uniquely named directory is
    used instead of ``tempfile.TemporaryDirectory`` so the tests do not depend
    on the operating system's temporary directory being writable.
    """

    path = ROOT / f".test-tmp-{uuid.uuid4().hex}"
    path.mkdir()
    try:
        yield path
    finally:
        shutil.rmtree(path)
