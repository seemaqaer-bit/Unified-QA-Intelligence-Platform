import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from backend.execution.playwright_runner import execute_playwright_steps


class RedirectTestState:
    def __init__(self):
        self.lock = threading.Lock()
        self.redirect_requests = 0
        self.destination_requests = 0

    def increment(self, field):
        with self.lock:
            setattr(self, field, getattr(self, field) + 1)

    def read(self, field):
        with self.lock:
            return getattr(self, field)


@pytest.fixture
def redirect_servers():
    state = RedirectTestState()
    server_b_holder = {}

    class ServerAHandler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/":
                body = b"""
                <!doctype html>
                <html>
                  <body>
                    <button id="cross-origin"
                      onclick="location.href='/cross-redirect'">
                      Cross-origin redirect
                    </button>
                    <button id="same-origin"
                      onclick="location.href='/same-redirect'">
                      Same-origin redirect
                    </button>
                  </body>
                </html>
                """
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return

            if self.path == "/cross-redirect":
                state.increment("redirect_requests")
                destination = (
                    f"http://127.0.0.1:"
                    f"{server_b_holder['server'].server_port}/destination"
                )
                self.send_response(302)
                self.send_header("Location", destination)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return

            if self.path == "/same-redirect":
                state.increment("redirect_requests")
                self.send_response(302)
                self.send_header("Location", "/destination")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return

            if self.path == "/destination":
                state.increment("destination_requests")
                body = b"same-origin destination reached"
                self.send_response(200)
                self.send_header("Content-Type", "text/plain")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return

            self.send_error(404)

        def log_message(self, format, *args):
            pass

    class ServerBHandler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/destination":
                state.increment("destination_requests")
                body = b"cross-origin destination reached"
                self.send_response(200)
                self.send_header("Content-Type", "text/plain")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return

            self.send_error(404)

        def log_message(self, format, *args):
            pass

    server_b = ThreadingHTTPServer(
        ("127.0.0.1", 0),
        ServerBHandler,
    )
    server_b_holder["server"] = server_b

    server_a = ThreadingHTTPServer(
        ("127.0.0.1", 0),
        ServerAHandler,
    )

    threads = [
        threading.Thread(target=server.serve_forever, daemon=True)
        for server in (server_a, server_b)
    ]

    for thread in threads:
        thread.start()

    try:
        yield {
            "application_url": (
                f"http://127.0.0.1:{server_a.server_port}/"
            ),
            "state": state,
        }
    finally:
        for server in (server_a, server_b):
            server.shutdown()
            server.server_close()

        for thread in threads:
            thread.join(timeout=2)


def run_redirect_click(application_url, selector):
    return execute_playwright_steps(
        application_url=application_url,
        execution_steps=[
            {
                "action": "click",
                "selector": selector,
            }
        ],
        timeout_ms=15000,
    )


def test_cross_origin_redirect_is_blocked(redirect_servers):
    result = run_redirect_click(
        redirect_servers["application_url"],
        "#cross-origin",
    )

    state = redirect_servers["state"]

    assert state.read("redirect_requests") == 1
    assert state.read("destination_requests") == 0


def test_same_origin_redirect_is_allowed(redirect_servers):
    result = run_redirect_click(
        redirect_servers["application_url"],
        "#same-origin",
    )

    state = redirect_servers["state"]

    assert state.read("redirect_requests") == 1
    assert state.read("destination_requests") == 1
