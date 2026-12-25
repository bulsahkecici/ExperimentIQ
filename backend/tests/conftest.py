"""Isolate API tests from the developer database and data directory.

Settings are read once at import time, so the environment must be set before
``app`` is imported by any test module in this directory.
"""

import atexit
import os
import shutil
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="experimentiq-tests-"))
atexit.register(shutil.rmtree, _TMP, ignore_errors=True)
os.environ["EXPERIMENTIQ_DATABASE_URL"] = f"sqlite:///{_TMP / 'test.db'}"
os.environ["EXPERIMENTIQ_UPLOAD_DIR"] = str(_TMP / "uploads")
os.environ["EXPERIMENTIQ_DATA_DIR"] = str(_TMP)
os.environ["EXPERIMENTIQ_AUTO_CREATE_SCHEMA"] = "true"
