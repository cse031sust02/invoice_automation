"""Shared test fixtures."""

import importlib.util
import socket
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

MOCK_API_PATH = Path(__file__).resolve().parents[1] / "mock_api" / "accounting_api.py"
MOCK_API_KEY = "demo-key-1234"


def free_port() -> int:
    """A port with nothing listening on it."""
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@pytest.fixture(scope="session")
def _accounting_api_server():
    """The real accounting API, run in-process on a random port."""
    spec = importlib.util.spec_from_file_location("accounting_api", MOCK_API_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.Handler.log_message = lambda *args: None  # keep test output quiet

    server = ThreadingHTTPServer(("127.0.0.1", 0), module.Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield module, f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()


@pytest.fixture
def accounting_api_url(_accounting_api_server):
    """URL of a running accounting API with no registered invoices."""
    module, url = _accounting_api_server
    module._records = []
    return url


@pytest.fixture(autouse=True)
def _no_real_accounting_api(settings):
    """Tests never reach a real accounting API unless they ask for one."""
    settings.ACCOUNTING_API_URL = f"http://127.0.0.1:{free_port()}"
    settings.ACCOUNTING_API_KEY = MOCK_API_KEY
    settings.ACCOUNTING_API_TIMEOUT = 2
