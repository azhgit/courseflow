"""Shared pytest configuration.

Points the app at a throwaway SQLite file before ``courseflow.config`` is imported.
Without this, tests that hit query endpoints would write rate-limit and quota rows
to the developer's real ``data/courseflow.db``.
"""

import os
import tempfile
from pathlib import Path

_TEST_DATA_DIR = tempfile.TemporaryDirectory(prefix="courseflow-tests-")
os.environ["DATABASE_URL"] = (
    f"sqlite+aiosqlite:///{Path(_TEST_DATA_DIR.name) / 'courseflow-test.db'}"
)
