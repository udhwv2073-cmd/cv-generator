import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app import create_app  # noqa: E402


@pytest.fixture
def app(tmp_path):
    return create_app(
        {
            "TESTING": True,
            "SECRET_KEY": "test-secret-key",
            "DATA_FILE": str(tmp_path / "cv_data.json"),
            "HTML_OUTPUT": str(tmp_path / "my_cv.html"),
            "PDF_OUTPUT": str(tmp_path / "my_cv.pdf"),
            "APP_PASSWORD": "",
            "PDF_ENABLED": False,
            "CSRF_ENABLED": True,
            "MAX_CONTENT_LENGTH": 512 * 1024,
            "MAX_IMPORT_BYTES": 256 * 1024,
        }
    )


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def auth_app(tmp_path):
    return create_app(
        {
            "TESTING": True,
            "SECRET_KEY": "test-secret-key",
            "DATA_FILE": str(tmp_path / "cv_data.json"),
            "HTML_OUTPUT": str(tmp_path / "my_cv.html"),
            "PDF_OUTPUT": str(tmp_path / "my_cv.pdf"),
            "APP_PASSWORD": "correct horse battery staple",
            "PDF_ENABLED": False,
            "CSRF_ENABLED": True,
        }
    )


@pytest.fixture
def unicode_auth_app(tmp_path):
    return create_app(
        {
            "TESTING": True,
            "SECRET_KEY": "test-secret-key",
            "DATA_FILE": str(tmp_path / "cv_data.json"),
            "HTML_OUTPUT": str(tmp_path / "my_cv.html"),
            "PDF_OUTPUT": str(tmp_path / "my_cv.pdf"),
            "APP_PASSWORD": "كلمة-مرور-قوية",
            "PDF_ENABLED": False,
            "CSRF_ENABLED": True,
        }
    )
