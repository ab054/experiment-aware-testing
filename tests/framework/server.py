"""Run the app in a background thread on a free port, for the browser tests."""
from __future__ import annotations

import socket
import threading
import time

import httpx
import uvicorn

from app.main import create_app


class AppServer:
    def __init__(self) -> None:
        with socket.socket() as s:  # a free port, so parallel runs never collide
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        self.base_url = f"http://127.0.0.1:{self.port}"
        config = uvicorn.Config(create_app(), host="127.0.0.1", port=self.port, log_level="warning")
        self._server = uvicorn.Server(config)
        self._thread = threading.Thread(target=self._server.run, daemon=True)

    def start(self, timeout: float = 10.0) -> "AppServer":
        self._thread.start()
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:  # wait by condition: until /health answers
            try:
                if httpx.get(f"{self.base_url}/health", timeout=1).status_code == 200:
                    return self
            except httpx.TransportError:
                pass
            time.sleep(0.05)
        raise RuntimeError(f"app did not start on {self.base_url} within {timeout}s")

    def stop(self) -> None:
        self._server.should_exit = True
        self._thread.join(timeout=5)
