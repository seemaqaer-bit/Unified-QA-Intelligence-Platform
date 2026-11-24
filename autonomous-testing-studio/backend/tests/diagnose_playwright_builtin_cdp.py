import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urljoin, urlparse

from playwright.sync_api import sync_playwright


class State:
    def __init__(self):
        self.lock = threading.Lock()
        self.a_destination_requests = 0
        self.b_destination_requests = 0

    def increment(self, name):
        with self.lock:
            setattr(self, name, getattr(self, name) + 1)

    def reset(self):
        with self.lock:
            self.a_destination_requests = 0
            self.b_destination_requests = 0

    def snapshot(self):
        with self.lock:
            return (
                self.a_destination_requests,
                self.b_destination_requests,
            )


state = State()
server_b_origin = None


class ServerAHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/same-redirect":
            self.send_response(302)
            self.send_header("Location", "/destination")
            self.end_headers()
            return

        if self.path == "/cross-redirect":
            self.send_response(302)
            self.send_header("Location", server_b_origin + "/destination")
            self.end_headers()
            return

        if self.path == "/chain-start":
            self.send_response(302)
            self.send_header("Location", "/chain-same")
            self.end_headers()
            return

        if self.path == "/chain-same":
            self.send_response(302)
            self.send_header("Location", server_b_origin + "/destination")
            self.end_headers()
            return

        if self.path == "/destination":
            state.increment("a_destination_requests")
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"Server A destination")
            return

        self.send_response(404)
        self.end_headers()

    def log_message(self, *args):
        pass


class ServerBHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/destination":
            state.increment("b_destination_requests")
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"Server B destination")
            return

        self.send_response(404)
        self.end_headers()

    def log_message(self, *args):
        pass


def get_origin(url):
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ValueError(f"Invalid HTTP origin: {url}")

    port = parsed.port
    if port is None:
        port = 443 if parsed.scheme == "https" else 80

    return f"{parsed.scheme}://{parsed.hostname}:{port}"


def run_scenario(browser, expected_origin, path, scenario_name):
    allowed = []
    blocked = []
    handler_errors = []

    context = browser.new_context(
        accept_downloads=False,
        service_workers="block",
    )
    page = context.new_page()
    cdp = context.new_cdp_session(page)

    def on_paused(params):
        request_id = params["requestId"]
        request_url = params.get("request", {}).get("url", "")

        try:
            status = params.get("responseStatusCode")

            if status in (301, 302, 303, 307, 308):
                headers = params.get("responseHeaders", [])
                locations = [
                    item.get("value", "")
                    for item in headers
                    if item.get("name", "").lower() == "location"
                ]

                if len(locations) != 1 or not locations[0].strip():
                    raise RuntimeError(
                        f"Missing or ambiguous Location header: {request_url}"
                    )

                destination = urljoin(request_url, locations[0])
                destination_origin = get_origin(destination)

                if destination_origin != expected_origin:
                    blocked.append(destination)
                    cdp.send(
                        "Fetch.failRequest",
                        {
                            "requestId": request_id,
                            "errorReason": "BlockedByClient",
                        },
                    )
                    return

                allowed.append(destination)

            cdp.send(
                "Fetch.continueResponse",
                {"requestId": request_id},
            )

        except Exception as exc:
            handler_errors.append(
                f"{scenario_name}: {type(exc).__name__}: {exc}"
            )
            try:
                cdp.send(
                    "Fetch.failRequest",
                    {
                        "requestId": request_id,
                        "errorReason": "BlockedByClient",
                    },
                )
            except Exception as fail_exc:
                handler_errors.append(
                    f"Fail-closed attempt failed: {fail_exc}"
                )

    try:
        cdp.on("Fetch.requestPaused", on_paused)
        cdp.send(
            "Fetch.enable",
            {
                "patterns": [
                    {
                        "urlPattern": "*",
                        "requestStage": "Response",
                    }
                ]
            },
        )

        try:
            page.goto(
                expected_origin + path,
                wait_until="load",
                timeout=10000,
            )
        except Exception as exc:
            print(f"{scenario_name}: Navigation stopped: {type(exc).__name__}")

        result = {
            "allowed": list(allowed),
            "blocked": list(blocked),
            "handler_errors": list(handler_errors),
            "final_url": page.url,
        }
        return result

    finally:
        try:
            cdp.detach()
        except Exception:
            pass
        context.close()


def main():
    global server_b_origin

    server_a = ThreadingHTTPServer(
        ("127.0.0.1", 0),
        ServerAHandler,
    )
    server_b = ThreadingHTTPServer(
        ("127.0.0.1", 0),
        ServerBHandler,
    )

    thread_a = threading.Thread(target=server_a.serve_forever, daemon=True)
    thread_b = threading.Thread(target=server_b.serve_forever, daemon=True)
    thread_a.start()
    thread_b.start()

    origin_a = f"http://127.0.0.1:{server_a.server_port}"
    server_b_origin = f"http://127.0.0.1:{server_b.server_port}"

    print("Expected origin:", origin_a)
    print("External origin:", server_b_origin)

    failures = []

    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)

            try:
                # Scenario 1: same-origin redirect must be allowed.
                state.reset()
                same = run_scenario(
                    browser,
                    origin_a,
                    "/same-redirect",
                    "SAME-ORIGIN",
                )
                a_count, b_count = state.snapshot()

                print("\n[1] SAME-ORIGIN")
                print("Allowed redirects:", same["allowed"])
                print("Blocked redirects:", same["blocked"])
                print("Server A destination requests:", a_count)
                print("Server B destination requests:", b_count)

                if (
                    len(same["allowed"]) != 1
                    or same["blocked"]
                    or a_count != 1
                    or b_count != 0
                    or same["handler_errors"]
                ):
                    failures.append("Same-origin redirect scenario failed")

                # Scenario 2: cross-origin redirect must be blocked.
                state.reset()
                cross = run_scenario(
                    browser,
                    origin_a,
                    "/cross-redirect",
                    "CROSS-ORIGIN",
                )
                a_count, b_count = state.snapshot()

                print("\n[2] CROSS-ORIGIN")
                print("Allowed redirects:", cross["allowed"])
                print("Blocked redirects:", cross["blocked"])
                print("Server A destination requests:", a_count)
                print("Server B destination requests:", b_count)

                if (
                    cross["allowed"]
                    or len(cross["blocked"]) != 1
                    or b_count != 0
                    or cross["handler_errors"]
                ):
                    failures.append("Cross-origin redirect scenario failed")

                # Scenario 3: A -> A must be allowed; A -> B must be blocked.
                state.reset()
                chain = run_scenario(
                    browser,
                    origin_a,
                    "/chain-start",
                    "REDIRECT-CHAIN",
                )
                a_count, b_count = state.snapshot()

                print("\n[3] REDIRECT CHAIN")
                print("Allowed redirects:", chain["allowed"])
                print("Blocked redirects:", chain["blocked"])
                print("Server A destination requests:", a_count)
                print("Server B destination requests:", b_count)

                if (
                    len(chain["allowed"]) != 1
                    or len(chain["blocked"]) != 1
                    or not chain["allowed"][0].endswith("/chain-same")
                    or not chain["blocked"][0].endswith("/destination")
                    or b_count != 0
                    or chain["handler_errors"]
                ):
                    failures.append("Redirect-chain scenario failed")

            finally:
                browser.close()

        if failures:
            print("\nREDIRECT CHAIN POC: FAIL")
            for failure in failures:
                print("-", failure)
            raise SystemExit(1)

        print("\nREDIRECT CHAIN POC: PASS")

    finally:
        server_a.shutdown()
        server_b.shutdown()
        server_a.server_close()
        server_b.server_close()


if __name__ == "__main__":
    main()
