import os
import tempfile
from pathlib import Path

import pytest

_TMP = Path(tempfile.mkdtemp(prefix="grant-binder-tests-"))
os.environ.setdefault("GRANT_BINDER_DB", str(_TMP / "test.db"))
os.environ.setdefault("GRANT_BINDER_ATTACHMENTS", str(_TMP / "attachments"))
os.environ.setdefault("GRANT_BINDER_SETTINGS", str(_TMP / "settings.json"))


@pytest.fixture(autouse=True)
def fresh_database():
    from grant_binder.adapters import db

    db.init_db()
    db.reset_database()
    yield
