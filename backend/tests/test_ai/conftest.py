"""
conftest.py for test_ai/.

app.ai.workflow imports app.db.session (which imports app.core.config).
pydantic-settings validates DB_URL at import time, so we set a dummy value
before any app module is imported — same pattern as tests/test_api/conftest.py.
"""
import os

os.environ.setdefault("DB_URL", "sqlite:///./iwealth_test_dummy.db")
