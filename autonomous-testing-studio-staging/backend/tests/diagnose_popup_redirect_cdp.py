import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urljoin, urlparse

from playwright.sync_api import sync_playwright


state = {
    "external_requests": 0,
    "lock": threading.Lock(),
}


class DestinationHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        with state["lock"]:
            state["external_requests"] += 1

        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"External destination reached")

    def log_message(self, *args):
        pass


class SourceHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/":
            body = b"""
            <html>
              <body>
                <a id="popup"
                   href="/popup-start"
                   target="_blank">Open popup</a>
              </body>
            </html>
            """
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(body)
            return

        if self.path == "/popup-start":
            self.send_response(302)
            self.send_header(
                "Location",
                destination_origin + "/destination",
            )
            self.end_headers()
            return

        self.send_response(404)
        self.end_headers()

    def log_message(self, *args):
        pass


def get_origin(url):
    parsed = urlparse(url)

    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ValueError(f"Invalid HTTP URL: {url}")

    port = parsed.port
    if port is None:
        port = 443 if parsed.scheme == "https" else 80

    return f"{parsed.scheme}://{parsed.hostname}:{port}"


def main():
    global destination_origin

    destination_server = ThreadingHTTPServer(
        ("127.0.0.1", 0),
        DestinationHandler,
    )
    destination_origin = (
        f"http://127.0.0.1:{destination_server.server_port}"
    )

    source_server = ThreadingHTTPServer(
        ("127.0.0.1", 0),
        SourceHandler,
    )
    source_origin = f"http://127.0.0.1:{source_server.server_port}"

    threads = [
        threading.Thread(
            target=destination_server.serve_forever,
            daemon=True,
        ),
        threading.Thread(
            target=source_server.serve_forever,
            daemon=True,
        ),
    ]

    for thread in threads:
        thread.start()

    sessions = {}
    intercepted = []
    blocked = []
    handler_errors = []
    setup_errors = []
    popup_pages = []

    def attach_popup_cdp(popup):
        try:
            session = context.new_cdp_session(popup)
            sessions[id(popup)] = session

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
                                f"Invalid Location header: {request_url}"
                            )

                        destination = urljoin(request_url, locations[0])
                        intercepted.append(destination)

                        if get_origin(destination) != source_origin:
                            blocked.append(destination)
                            session.send(
                                "Fetch.failRequest",
                                {
                                    "requestId": request_id,
                                    "errorReason": "BlockedByClient",
                                },
                            )
                            return

                    session.send(
                        "Fetch.continueResponse",
                        {"requestId": request_id},
                    )

                except Exception as exc:
                    handler_errors.append(
                        f"{type(exc).__name__}: {exc}"
                    )
                    try:
                        session.send(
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

            session.on("Fetch.requestPaused", on_paused)
            session.send(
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

            popup_pages.append(popup)

        except Exception as exc:
            setup_errors.append(
                f"{type(exc).__name__}: {exc}"
            )

    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            global context
            context = browser.new_context(
                accept_downloads=False,
                service_workers="block",
            )

            # Attach when Playwright reports a newly opened page.
            context.on("page", attach_popup_cdp)

            page = context.new_page()
            page.goto(source_origin, wait_until="load")

            with page.expect_popup(timeout=10000) as popup_info:
                page.locator("#popup").click()

            popup = popup_info.value

            # Allow popup navigation and CDP event processing to settle.
            try:
                popup.wait_for_load_state("load", timeout=5000)
            except Exception:
                pass

            time.sleep(0.5)

            with state["lock"]:
                external_count = state["external_requests"]

            print("Source origin:", source_origin)
            print("Expected origin:", source_origin)
            print("External origin:", destination_origin)
            print("Popup URL:", popup.url)
            print("Popup CDP attached:", id(popup) in sessions)
            print("Intercepted redirects:", intercepted)
            print("Blocked redirects:", blocked)
            print("External destination requests:", external_count)
            print("Setup errors:", setup_errors)
            print("Handler errors:", handler_errors)

            passed = (
                id(popup) in sessions
                and len(intercepted) == 1
                and len(blocked) == 1
                and external_count == 0
                and not setup_errors
                and not handler_errors
            )

            if passed:
                print("\nPOPUP REDIRECT POC: PASS")
            else:
                print("\nPOPUP REDIRECT POC: FAIL")
                raise SystemExit(1)

            for session in sessions.values():
                try:
                    session.detach()
                except Exception:
                    pass

            context.close()
            browser.close()

    finally:
        source_server.shutdown()
        destination_server.shutdown()
        source_server.server_close()
        destination_server.server_close()


if __name__ == "__main__":
    main()
