"""pytest 隔离配置：测试统一使用临时 SQLite 数据库，不污染 backend/runtime。"""
from __future__ import annotations

import os
import tempfile
from pathlib import Path

_TMP_DIR = Path(tempfile.mkdtemp(prefix="workbench-pytest-"))
os.environ.setdefault("WORKBENCH_DB", str(_TMP_DIR / "workbench-test.sqlite3"))
