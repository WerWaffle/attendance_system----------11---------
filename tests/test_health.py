import os
import sys
from pathlib import Path

os.environ["SYNC_ON_STARTUP"] = "false"
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("SQLALCHEMY_ECHO", "false")

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from fastapi.testclient import TestClient

from main import app


def test_health_endpoint_returns_healthy_status():
    client = TestClient(app)
    response = client.get("/health")

    assert response.status_code == 200

    payload = response.json()
    assert payload["status"] == "healthy"
    assert "timestamp" in payload
    assert "database" in payload
