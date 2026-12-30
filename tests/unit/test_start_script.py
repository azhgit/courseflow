"""scripts/start.sh installs the knowledge base; scripts/restore_index.sh undoes it."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).parents[2] / "scripts"

pytestmark = pytest.mark.skipif(not shutil.which("sha256sum"), reason="needs sha256sum")


@pytest.fixture
def app(tmp_path):
    """A container-like directory where uvicorn only reports that it was started."""
    uvicorn = tmp_path / "bin" / "uvicorn"
    uvicorn.parent.mkdir()
    uvicorn.write_text("#!/bin/sh\necho started\n")
    uvicorn.chmod(0o755)
    _write(tmp_path / "seed/chroma", "seed 1")
    return tmp_path


def _write(folder: Path, content: str) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "chroma.sqlite3").write_text(content)


def _run(app: Path, script: str, check: bool = True) -> subprocess.CompletedProcess:
    env = {**os.environ, "PATH": f"{app / 'bin'}:{os.environ['PATH']}", "PORT": "8000"}
    result = subprocess.run(
        ["bash", str(SCRIPTS / script)], cwd=app, env=env, capture_output=True, text=True
    )
    if check:
        assert result.returncode == 0, result.stderr
    return result


def _index(app: Path, name: str = "chroma") -> str:
    return (app / "data" / name / "chroma.sqlite3").read_text()


def test_empty_volume_gets_the_seed(app):
    assert "started" in _run(app, "start.sh").stdout
    assert _index(app) == "seed 1"
    assert not (app / "data/chroma.previous").exists()


def test_restart_keeps_changes_to_the_live_index(app):
    _run(app, "start.sh")
    _write(app / "data/chroma", "seed 1 and an upload")
    _run(app, "start.sh")
    assert _index(app) == "seed 1 and an upload"


def test_unversioned_index_is_replaced_and_kept(app):
    """Volumes from before this check have no version marker."""
    _write(app / "data/chroma", "old")
    (app / "data/courseflow.db").write_text("conversations")
    _run(app, "start.sh")
    assert (_index(app), _index(app, "chroma.previous")) == ("seed 1", "old")
    assert (app / "data/courseflow.db").read_text() == "conversations"


def test_new_seed_replaces_the_index(app):
    _run(app, "start.sh")
    _write(app / "seed/chroma", "seed 2")
    _run(app, "start.sh")
    assert (_index(app), _index(app, "chroma.previous")) == ("seed 2", "seed 1")


def test_interrupted_update_is_finished_on_the_next_start(app):
    """Stopped after the old index was moved away and before the new one was in place."""
    _write(app / "data/chroma.previous", "old")
    _write(app / "data/chroma.tmp", "half copied")
    _run(app, "start.sh")
    assert (_index(app), _index(app, "chroma.previous")) == ("seed 1", "old")


def test_restored_index_survives_a_restart(app):
    _write(app / "data/chroma", "old")
    _run(app, "start.sh")
    _run(app, "restore_index.sh")
    _run(app, "start.sh")
    assert (_index(app), _index(app, "chroma.previous")) == ("old", "seed 1")


def test_restore_without_a_backup_changes_nothing(app):
    _run(app, "start.sh")
    assert _run(app, "restore_index.sh", check=False).returncode == 1
    assert _index(app) == "seed 1"
