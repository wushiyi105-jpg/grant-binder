import os
import tempfile
from pathlib import Path

os.environ.setdefault("GRANT_BINDER_DB", str(Path(tempfile.mkdtemp()) / "test.db"))
