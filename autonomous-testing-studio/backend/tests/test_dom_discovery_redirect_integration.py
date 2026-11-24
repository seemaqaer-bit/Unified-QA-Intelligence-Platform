from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

import backend.execution.dom_discovery_runner as runner


def test_real_browser_blocks_cross_origin_redirect():
    source_requests = []
    destination_requests = []

    class DestinationHandler(BaseHTTPRequestHandler):
        def do_GET(self):
            destination_requests.append(self.path)
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"Destination reached")

        def log_message(self, *args):
            pass

    destination_server = ThreadingHTTPServer(
        ("127.0.0.1", 0),
        DestinationHandler,
    )
    destination_server.daemon_threads = True

    destination_url = (
        f"http://127.0.0.1:"
        f"{destination_server.server_address[1]}/destination"
    )

    class RedirectHandler(BaseHTTPRequestHandler):
        def do_GET(self):
            source_requests.append(self.path)
            self.send_response(302)
            self.send_header("Location", destination_url)
            self.end_headers()

        def log_message(self, *args):
            pass

    source_server = ThreadingHTTPServer(
        ("127.0.0.1", 0),
        RedirectHandler,
    )
    source_server.daemon_threads = True

    source_url = (
        f"http://127.0.0.1:"
        f"{source_server.server_address[1]}/redirect"
    )

    servers = [destination_server, source_server]
    threads = [
        Thread(target=server.serve_forever, daemon=True)
        for server in servers
    ]

    for thread in threads:
        thread.start()

    try:
        result = runner.discover_dom_elements(
            source_url,
            timeout_ms=8000,
        )

        assert source_requests, (
            "Browser never reached the initial redirect endpoint."
        )

        assert result["status"] == "error", result

        assert destination_requests == [], (
            "Cross-origin redirect reached the destination server."
        )

    finally:
        for server in servers:
            server.shutdown()
            server.server_close()

        for thread in threads:
            thread.join(timeout=2)


def test_cdp_redirect_blocking_coexists_with_context_route():
    from playwright.sync_api import sync_playwright

    source_requests = []
    destination_requests = []
    redirect_events = []

    class DestinationHandler(BaseHTTPRequestHandler):
        def do_GET(self):
            destination_requests.append(self.path)
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"Destination reached")

        def log_message(self, *args):
            pass

    destination_server = ThreadingHTTPServer(
        ("127.0.0.1", 0),
        DestinationHandler,
    )
    destination_server.daemon_threads = True

    destination_url = (
        f"http://127.0.0.1:"
        f"{destination_server.server_address[1]}/destination"
    )

    class RedirectHandler(BaseHTTPRequestHandler):
        def do_GET(self):
            source_requests.append(self.path)
            self.send_response(302)
            self.send_header("Location", destination_url)
            self.end_headers()

        def log_message(self, *args):
            pass

    source_server = ThreadingHTTPServer(
        ("127.0.0.1", 0),
        RedirectHandler,
    )
    source_server.daemon_threads = True

    source_url = (
        f"http://127.0.0.1:"
        f"{source_server.server_address[1]}/redirect"
    )

    servers = [destination_server, source_server]
    threads = [
        Thread(target=server.serve_forever, daemon=True)
        for server in servers
    ]

    for thread in threads:
        thread.start()

    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            context = browser.new_context(
                service_workers="block",
            )
            page = context.new_page()

            # Existing Playwright request routing remains active.
            context.route(
                "**/*",
                lambda route: route.continue_(),
            )

            cdp = context.new_cdp_session(page)

            def handle_paused_request(event):
                request_id = event["requestId"]
                status = event.get("responseStatusCode")

                if status in (301, 302, 303, 307, 308):
                    redirect_events.append({
                        "status": status,
                        "url": event.get("request", {}).get("url"),
                    })
                    cdp.send(
                        "Fetch.failRequest",
                        {
                            "requestId": request_id,
                            "errorReason": "BlockedByClient",
                        },
                    )
                else:
                    cdp.send(
                        "Fetch.continueRequest",
                        {"requestId": request_id},
                    )

            cdp.on(
                "Fetch.requestPaused",
                handle_paused_request,
            )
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
                    source_url,
                    wait_until="domcontentloaded",
                    timeout=8000,
                )
            except Exception:
                # Navigation is expected to fail when redirect is blocked.
                pass

            cdp.detach()
            context.close()
            browser.close()

        assert source_requests, (
            "Initial redirect endpoint was not reached."
        )
        assert redirect_events, (
            "CDP did not observe the redirect response."
        )
        assert destination_requests == [], (
            "CDP and context.route coexistence failed: "
            "redirect reached destination."
        )

    finally:
        for server in servers:
            server.shutdown()
            server.server_close()

        for thread in threads:
            thread.join(timeout=2)
