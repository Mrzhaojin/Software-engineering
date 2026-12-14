from __future__ import annotations

import shutil
import sys
import uuid
import os
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# v1 回归测试显式关闭认证；v2 测试用 monkeypatch 设为 1。
os.environ.setdefault("STUDYAGENT_AUTH_ENABLED", "0")
os.environ.setdefault("STUDYAGENT_REMINDER_LOOP", "0")

from db.connection import connect  # noqa: E402
from db.init import init_db  # noqa: E402
from runtime.confirmations import ConfirmationStore  # noqa: E402
from tools.context import ToolContext  # noqa: E402


@pytest.fixture()
def test_tmp() -> Path:
    """Workspace-local temp directory; avoids pytest's tmpdir ACL issues here."""
    path = ROOT / "tests" / ".tmp" / uuid.uuid4().hex
    path.mkdir(parents=True, exist_ok=True)
    yield path
    shutil.rmtree(path, ignore_errors=True)


@pytest.fixture()
def db_path(test_tmp: Path) -> Path:
    path = test_tmp / "studyagent-test.db"
    init_db(path, reset=True)
    return path


@pytest.fixture()
def conn(db_path: Path):
    connection = connect(db_path)
    yield connection
    connection.close()


@pytest.fixture()
def store() -> ConfirmationStore:
    return ConfirmationStore(ttl_seconds=600)


@pytest.fixture()
def ctx(conn, store: ConfirmationStore) -> ToolContext:
    return ToolContext(conn=conn, confirmations=store, session_id="test-session")
