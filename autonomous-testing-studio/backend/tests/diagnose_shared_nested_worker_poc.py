
import asyncio
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urljoin, urlparse

import websockets
from playwright.async_api import async_playwright


def get_origin(url):
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ValueError("Invalid redirect URL")

    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    return parsed.scheme.lower(), parsed.hostname.lower(), port


def create_server(routes=None):
    routes = routes if routes is not None else {}

    class Handler(BaseHTTPRequestHandler):
        counts = {}

        def do_GET(self):
            Handler.counts[self.path] = Handler.counts.get(self.path, 0) + 1

            if self.path in routes:
                self.send_response(302)
                self.send_header("Location", routes[self.path])
                self.end_headers()
                return

            if self.path == "/shared-worker.js":
                self.send_response(200)
                self.send_header("Content-Type", "application/javascript; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(
                    b"self.onconnect = event => {"
                    b"const port = event.ports[0];"
                    b"port.onmessage = async message => {"
                    b"if (message.data && message.data.url) {"
                    b"try {"
                    b"const response = await fetch(message.data.url);"
                    b"port.postMessage('completed:' + response.status);"
                    b"} catch (error) {"
                    b"port.postMessage('blocked:' + error.name);"
                    b"}"
                    b"}"
                    b"};"
                    b"};"
                )
                return

            if self.path == "/oopif-page":
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write(
                    b"<!doctype html><html><body>"
                    b"<script>window.location.replace('/oopif-redirect');</script>"
                    b"</body></html>"
                )
                return

            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"OK")

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.counts = Handler.counts
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server


class CDPController:
    def __init__(self, ws_url, expected_origin):
        self.ws_url = ws_url
        self.expected_origin = expected_origin
        self.ws = None
        self.reader_task = None
        self.next_id = 0
        self.pending = {}
        self.session_targets = {}
        self.decisions = []
        self.errors = []
        self.tasks = set()
        self.attached_targets = []

    async def connect(self):
        self.ws = await websockets.connect(
            self.ws_url,
            max_size=None,
        )
        self.reader_task = asyncio.create_task(self.reader())

        await self.command("Target.setDiscoverTargets", {
            "discover": True,
        })

        await self.command("Target.setAutoAttach", {
            "autoAttach": True,
            "waitForDebuggerOnStart": True,
            "flatten": True,
        })

    async def command(self, method, params=None, session_id=None):
        self.next_id += 1
        command_id = self.next_id

        message = {
            "id": command_id,
            "method": method,
            "params": params or {},
        }

        if session_id:
            message["sessionId"] = session_id

        future = asyncio.get_running_loop().create_future()
        self.pending[command_id] = future

        await self.ws.send(json.dumps(message))

        return await asyncio.wait_for(future, timeout=10)

    async def reader(self):
        try:
            async for raw in self.ws:
                message = json.loads(raw)

                if "id" in message:
                    future = self.pending.pop(message["id"], None)
                    if future and not future.done():
                        if "error" in message:
                            future.set_exception(
                                RuntimeError(str(message["error"]))
                            )
                        else:
                            future.set_result(message.get("result", {}))
                    continue

                method = message.get("method")
                params = message.get("params", {})
                session_id = message.get("sessionId")

                if method == "Target.attachedToTarget":
                    task = asyncio.create_task(
                        self.handle_attached(params)
                    )
                    self.tasks.add(task)
                    task.add_done_callback(self.tasks.discard)

                elif method == "Fetch.requestPaused":
                    task = asyncio.create_task(
                        self.handle_paused(params, session_id)
                    )
                    self.tasks.add(task)
                    task.add_done_callback(self.tasks.discard)

        except asyncio.CancelledError:
            raise
        except Exception as exc:
            self.errors.append(str(exc))

    async def handle_attached(self, params):
        session_id = params.get("sessionId")
        target_info = params.get("targetInfo", {})
        target_type = target_info.get("type")
        self.attached_targets.append({
            "type": target_type,
            "url": target_info.get("url", ""),
        })

        if not session_id:
            return
        self.session_targets[session_id] = target_type
        print("CDP session registered:", session_id, target_type)   
        try:
            if target_type == "page":
                await self.command(
                    "Fetch.enable",
                    {
                        "patterns": [{
                            "urlPattern": "*",
                            "requestStage": "Response",
                        }]
                    },
                    session_id,
                )

                print("Page Fetch interception enabled")

                await self.command(
                    "Target.setAutoAttach",
                    {
                        "autoAttach": True,
                        "waitForDebuggerOnStart": True,
                        "flatten": True,
                    },
                    session_id,
                )

                print("Page recursive target attachment enabled")

            elif target_type == "iframe":
                await self.command(
                    "Fetch.enable",
                    {
                        "patterns": [{
                            "urlPattern": "*",
                            "requestStage": "Response",
                        }]
                    },
                    session_id,
                )

                print("Iframe Fetch interception enabled")

            elif target_type in ("iframe", "worker", "shared_worker"):
                await self.command(
                    "Fetch.enable",
                    {
                        "patterns": [{
                            "urlPattern": "*",
                            "requestStage": "Response",
                        }]
                    },
                    session_id,
                )

                print(f"{target_type.title()} Fetch interception enabled")

            else:
                raise RuntimeError(
                    f"Unsupported target type: {target_type}"
                )

        except Exception as exc:
            self.errors.append(
                f"Target setup failed ({target_type}): {exc}"
            )
            print(f"TARGET SETUP ERROR ({target_type}): {type(exc).__name__}: {exc}")
            if target_type in ("worker", "shared_worker"):
                print(
                    f"DIAGNOSTIC ONLY: resuming {target_type} "
                    "without target-level Fetch interception"
                )
                try:
                    await self.command(
                        "Runtime.runIfWaitingForDebugger",
                        {},
                        session_id,
                    )
                    print(f"{target_type} resumed for coverage experiment only")
                except Exception as resume_exc:
                    self.errors.append(
                        f"Diagnostic {target_type} resume failed: {resume_exc}"
                    )
                    print(
                        f"Diagnostic {target_type} resume failed:",
                        resume_exc,
                    )
            else:
                print(f"FAIL-CLOSED: {target_type} remains paused")
            return

        try:
            await self.command(
                "Runtime.runIfWaitingForDebugger",
                {},
                session_id,
            )
            print(f"Target resumed: {target_type}")
        except Exception as exc:
            self.errors.append(
                f"Target resume failed ({target_type}): {exc}"
            )

    async def handle_paused(self, params, session_id):
        request_id = params.get("requestId")
        print(
            "Fetch interception session:",
            session_id,
            "target type:",
            self.session_targets.get(session_id, "unknown"),
        )
        response_status = params.get("responseStatusCode")
        response_headers = params.get("responseHeaders", [])
        source = params.get("request", {}).get("url", "")
        target_type = self.session_targets.get(session_id, "unknown")
        network_id = params.get("networkId")

        print(
            "FETCH EVENT DETAILS:",
            {
                "session_id": session_id,
                "target_type": target_type,
                "request_id": request_id,
                "network_id": network_id,
                "url": source,
                "status": response_status,
            },
        )

        try:
            if response_status and 300 <= response_status < 400:
                if response_status == 304:
                    await self.command(
                        "Fetch.continueResponse",
                        {"requestId": request_id},
                        session_id,
                    )
                    return

                locations = [
                    item.get("value")
                    for item in response_headers
                    if item.get("name", "").lower() == "location"
                ]

                if len(locations) != 1 or not locations[0]:
                    raise ValueError(
                        "Redirect has missing or ambiguous Location header"
                    )

                destination = urljoin(source, locations[0])
                destination_origin = get_origin(destination)

                if destination_origin != self.expected_origin:
                    self.decisions.append({
                        "decision": "blocked",
                        "status": response_status,
                        "source": source,
                        "destination": destination,
                    })

                    await self.command(
                        "Fetch.failRequest",
                        {
                            "requestId": request_id,
                            "errorReason": "BlockedByClient",
                        },
                        session_id,
                    )
                    return

                self.decisions.append({
                    "decision": "allowed",
                    "status": response_status,
                    "source": source,
                    "destination": destination,
                })

            await self.command(
                "Fetch.continueResponse",
                {"requestId": request_id},
                session_id,
            )

        except Exception as exc:
            self.errors.append(f"Redirect handling failed: {exc}")

            try:
                await self.command(
                    "Fetch.failRequest",
                    {
                        "requestId": request_id,
                        "errorReason": "BlockedByClient",
                    },
                    session_id,
                )
            except Exception as fail_exc:
                self.errors.append(
                    f"Could not fail paused request: {fail_exc}"
                )

    async def close(self):
        for task in list(self.tasks):
            task.cancel()

        if self.tasks:
            await asyncio.gather(
                *self.tasks,
                return_exceptions=True,
            )

        if self.reader_task:
            self.reader_task.cancel()
            await asyncio.gather(
                self.reader_task,
                return_exceptions=True,
            )

        if self.ws:
            await self.ws.close()


async def main():
    server_b_routes = {}
    server_b = create_server(server_b_routes)

    port_b = server_b.server_address[1]
    cross_target = f"http://127.0.0.1:{port_b}/cross-target"
    server_b_routes["/oopif-redirect"] = (
        f"http://localhost:{port_b}/cross-target"
    )

    server_a = create_server({
        "/same-start": "/same-final",
        "/cross-start": cross_target,
        "/chain-start": "/chain-middle",
        "/chain-middle": cross_target,
        "/worker-cross-start": cross_target,
        "/worker-xhr-start": cross_target,
        "/worker-script-start": cross_target,
        "/iframe-cross-start": cross_target,
    })

    port_a = server_a.server_address[1]

    same_start = f"http://127.0.0.1:{port_a}/same-start"
    cross_start = f"http://127.0.0.1:{port_a}/cross-start"
    chain_start = f"http://127.0.0.1:{port_a}/chain-start"
    chain_middle = f"http://127.0.0.1:{port_a}/chain-middle"

    scenarios = [
        ("same-origin", same_start, "/same-final", same_start),
        ("cross-origin", cross_start, None, cross_start),
        ("redirect-chain", chain_start, None, chain_middle),
    ]

    browser = None
    controller = None

    try:
        async with async_playwright() as p:
            browser = await p.chromium.launch(
                headless=True,
                args=[
                    "--remote-debugging-port=9222",
                    "--remote-debugging-address=127.0.0.1",
                    "--site-per-process",
                ],
            )

            import urllib.request

            with urllib.request.urlopen(
                "http://127.0.0.1:9222/json/version",
                timeout=5,
            ) as response:
                version = json.loads(response.read())

            ws_url = version["webSocketDebuggerUrl"]

            controller = CDPController(
                ws_url,
                get_origin(same_start),
            )
            await controller.connect()

            context = await browser.new_context()
            page = await context.new_page()

            print("\nTesting cross-site iframe redirect...")

            iframe_url = (
                f"http://localhost:{port_a}/iframe-cross-start"
            )

            await page.goto(
                same_start,
                wait_until="domcontentloaded",
            )

            before_b = sum(server_b.counts.values())
            iframe_decision_start = len(controller.decisions)
            iframe_target_start = len(controller.attached_targets)

            await page.evaluate("""
            url => {
                const iframe = document.createElement("iframe");
                iframe.id = "redirect-test-frame";
                iframe.src = url;
                document.body.appendChild(iframe);
            }
            """, iframe_url)

            await asyncio.sleep(2)

            iframe_decisions = controller.decisions[
                iframe_decision_start:
            ]

            iframe_targets = controller.attached_targets[
                iframe_target_start:
            ]

            print("Iframe frame URLs:", [
                frame.url for frame in page.frames
            ])

            print("Iframe target attachments:", [
                item for item in iframe_targets
                if item["type"] == "iframe"
            ])

            print("Iframe redirect decisions:", [
                item for item in iframe_decisions
                if item["source"] == iframe_url
            ])

            print(
                "External destination requests:",
                sum(server_b.counts.values()) - before_b,
            )

            print("\nTesting successful cross-site iframe / OOPIF attachment...")

            oopif_url = (
                f"http://localhost:{port_b}/cross-target"
            )

            target_start = len(controller.attached_targets)

            await page.evaluate("""
            url => {
                const iframe = document.createElement("iframe");
                iframe.id = "oopif-baseline-frame";
                iframe.src = url;
                document.body.appendChild(iframe);
            }
            """, oopif_url)

            await asyncio.sleep(3)

            new_targets = controller.attached_targets[target_start:]

            print("Cross-site iframe URL:", oopif_url)
            print("Current frame URLs:", [
                frame.url for frame in page.frames
            ])
            print("New CDP target attachments:", new_targets)
            print("OOPIF target detected:", any(
                item["type"] == "iframe"
                for item in new_targets
            ))

            print("\nTesting redirect initiated inside OOPIF...")

            oopif_page_url = (
                f"http://localhost:{port_b}/oopif-page"
            )
            oopif_redirect_url = (
                f"http://localhost:{port_b}/oopif-redirect"
            )

            target_start = len(controller.attached_targets)
            decision_start = len(controller.decisions)
            destination_before = server_b.counts.get(
                "/cross-target", 0
            )

            await page.evaluate("""
            url => {
                const iframe = document.createElement("iframe");
                iframe.id = "oopif-redirect-frame";
                iframe.src = url;
                document.body.appendChild(iframe);
            }
            """, oopif_page_url)

            await asyncio.sleep(3)

            new_targets = controller.attached_targets[target_start:]
            new_decisions = controller.decisions[decision_start:]

            print("OOPIF iframe URL:", oopif_page_url)
            print("OOPIF target attachments:", new_targets)

            print("OOPIF redirect decisions:", [
                item for item in new_decisions
                if item["source"] == oopif_redirect_url
            ])

            print("OOPIF redirect target request count:", (
                server_b.counts.get("/cross-target", 0)
                - destination_before
            ))

            print("OOPIF final frame URLs:", [
                frame.url for frame in page.frames
            ])

            print("\nTesting dedicated Web Worker attachment...")



            worker_result = await page.evaluate("""
            () => new Promise((resolve, reject) => {
                const blob = new Blob(
                    ["self.postMessage('worker-ready')"],
                    { type: "text/javascript" }
                );

                const workerUrl = URL.createObjectURL(blob);
                const worker = new Worker(workerUrl);

                worker.onmessage = event => {
                    worker.terminate();
                    URL.revokeObjectURL(workerUrl);
                    resolve(event.data);
                };

                worker.onerror = event => {
                    worker.terminate();
                    URL.revokeObjectURL(workerUrl);
                    reject(new Error(event.message));
                };
            })
            """)

            await asyncio.sleep(1)

            print("Worker execution result:", worker_result)
            print("Attached target types:", [
                item["type"] for item in controller.attached_targets
            ])

            print("Worker execution result:", worker_result)
            print("Attached target types:", [
                item["type"] for item in controller.attached_targets
            ])


            # ADD THE NEW WORKER REDIRECT TEST HERE

            worker_redirect_url = (
                f"http://127.0.0.1:{port_a}/worker-cross-start"
            )

            print("\nTesting worker cross-origin redirect...")

            before_b = sum(server_b.counts.values())

            worker_redirect_result = await page.evaluate("""
            url => new Promise(resolve => {
                const workerCode = `
                    fetch("${url}")
                        .then(response => self.postMessage("completed:" + response.status))
                        .catch(error => self.postMessage("blocked:" + error.name));
                `;

                const blob = new Blob(
                    [workerCode],
                    { type: "text/javascript" }
                );

                const workerUrl = URL.createObjectURL(blob);
                const worker = new Worker(workerUrl);

                worker.onmessage = event => {
                    worker.terminate();
                    URL.revokeObjectURL(workerUrl);
                    resolve(event.data);
                };

                worker.onerror = event => {
                    worker.terminate();
                    URL.revokeObjectURL(workerUrl);
                    resolve("worker-error:" + event.message);
                };

                setTimeout(() => {
                    worker.terminate();
                    URL.revokeObjectURL(workerUrl);
                    resolve("worker-timeout");
                }, 10000);
            })
            """, worker_redirect_url)

            await asyncio.sleep(1)

            print("Worker redirect result:", worker_redirect_result)
            print(
                "Worker redirect decisions:",
                [
                    item for item in controller.decisions
                    if item["source"] == worker_redirect_url
                ],
            )
            print(
                "External destination requests:",
                sum(server_b.counts.values()) - before_b,
            )


# EXISTING SCENARIO LOOP CONTINUES BELOW


            # Dedicated Worker XMLHttpRequest redirect test
            worker_xhr_url = (
                f"http://127.0.0.1:{port_a}/worker-xhr-start"
            )

            print("\nTesting Worker XMLHttpRequest cross-origin redirect...")

            before_b = sum(server_b.counts.values())
            decision_start = len(controller.decisions)

            worker_xhr_result = await page.evaluate("""
            url => new Promise(resolve => {
                const workerCode = `
                    const xhr = new XMLHttpRequest();
                    xhr.open("GET", "${url}");
                    xhr.onload = () => self.postMessage("completed:" + xhr.status);
                    xhr.onerror = () => self.postMessage("blocked:xhr-error");
                    xhr.send();
                `;

                const blob = new Blob([workerCode], { type: "text/javascript" });
                const workerUrl = URL.createObjectURL(blob);
                const worker = new Worker(workerUrl);

                worker.onmessage = event => {
                    worker.terminate();
                    URL.revokeObjectURL(workerUrl);
                    resolve(event.data);
                };

                worker.onerror = event => {
                    worker.terminate();
                    URL.revokeObjectURL(workerUrl);
                    resolve("worker-error:" + event.message);
                };

                setTimeout(() => {
                    worker.terminate();
                    URL.revokeObjectURL(workerUrl);
                    resolve("worker-timeout");
                }, 10000);
            })
            """, worker_xhr_url)

            await asyncio.sleep(1)

            print("Worker XHR result:", worker_xhr_result)
            print("Worker XHR decisions:", [
                item for item in controller.decisions[decision_start:]
                if item["source"] == worker_xhr_url
            ])
            print(
                "Worker XHR external requests:",
                sum(server_b.counts.values()) - before_b,
            )

            # Dedicated Worker importScripts redirect test
            worker_script_url = (
                f"http://127.0.0.1:{port_a}/worker-script-start"
            )

            print("\nTesting Worker importScripts cross-origin redirect...")

            before_b = sum(server_b.counts.values())
            decision_start = len(controller.decisions)

            worker_script_result = await page.evaluate("""
            url => new Promise(resolve => {
                const workerCode = `
                    try {
                        importScripts("${url}");
                        self.postMessage("completed");
                    } catch (error) {
                        self.postMessage("blocked:" + error.name);
                    }
                `;

                const blob = new Blob([workerCode], { type: "text/javascript" });
                const workerUrl = URL.createObjectURL(blob);
                const worker = new Worker(workerUrl);

                worker.onmessage = event => {
                    worker.terminate();
                    URL.revokeObjectURL(workerUrl);
                    resolve(event.data);
                };

                worker.onerror = event => {
                    worker.terminate();
                    URL.revokeObjectURL(workerUrl);
                    resolve("worker-error:" + event.message);
                };

                setTimeout(() => {
                    worker.terminate();
                    URL.revokeObjectURL(workerUrl);
                    resolve("worker-timeout");
                }, 10000);
            })
            """, worker_script_url)

            await asyncio.sleep(1)

            print("Worker importScripts result:", worker_script_result)
            print("Worker importScripts decisions:", [
                item for item in controller.decisions[decision_start:]
                if item["source"] == worker_script_url
            ])
            print(
                "Worker importScripts external requests:",
                sum(server_b.counts.values()) - before_b,
            )

            print("\nTesting SharedWorker cross-origin redirect...")

            shared_worker_url = (
                f"http://127.0.0.1:{port_a}/shared-worker.js"
            )
            shared_redirect_url = (
                f"http://127.0.0.1:{port_a}/worker-cross-start"
            )

            before_b = sum(server_b.counts.values())
            decision_start = len(controller.decisions)
            target_start = len(controller.attached_targets)
            error_start = len(controller.errors)

            shared_worker_result = await page.evaluate("""
            ({workerUrl, redirectUrl}) => new Promise(resolve => {
                let settled = false;
                const finish = value => {
                    if (settled) return;
                    settled = true;
                    try { shared.port.close(); } catch (_) {}
                    resolve(value);
                };

                const shared = new SharedWorker(workerUrl);
                shared.port.onmessage = event => finish(event.data);
                shared.port.start();
                shared.port.postMessage({url: redirectUrl});

                setTimeout(() => finish("shared-worker-timeout"), 10000);
            })
            """, {
                "workerUrl": shared_worker_url,
                "redirectUrl": shared_redirect_url,
            })

            await asyncio.sleep(1)

            shared_decisions = controller.decisions[decision_start:]
            shared_targets = controller.attached_targets[target_start:]
            shared_errors = controller.errors[error_start:]

            print("SharedWorker result:", shared_worker_result)
            print("SharedWorker target attachments:", [
                item for item in shared_targets
                if item["type"] in ("worker", "shared_worker")
            ])
            print("SharedWorker redirect decisions:", [
                item for item in shared_decisions
                if item["source"] == shared_redirect_url
            ])
            print("SharedWorker setup errors:", shared_errors)
            print(
                "SharedWorker external destination requests:",
                sum(server_b.counts.values()) - before_b,
            )

            print("\nTesting nested Dedicated Worker redirect...")

            # SharedWorker same-origin redirect test
            print("\nTesting SharedWorker same-origin redirect...")

            shared_same_url = (
                f"http://127.0.0.1:{port_a}/same-start"
            )

            decision_start = len(controller.decisions)
            before_b = sum(server_b.counts.values())

            shared_same_result = await page.evaluate("""
            ({workerUrl, redirectUrl, workerName}) =>
                new Promise(resolve => {
                    let settled = false;
                    const shared = new SharedWorker(workerUrl, workerName);

                    const finish = value => {
                        if (settled) return;
                        settled = true;
                        try { shared.port.close(); } catch (_) {}
                        resolve(value);
                    };

                    shared.port.onmessage = event => finish(event.data);
                    shared.port.start();
                    shared.port.postMessage({url: redirectUrl});

                    setTimeout(
                        () => finish("shared-worker-timeout"),
                        10000
                    );
                })
            """, {
                "workerUrl": shared_worker_url,
                "redirectUrl": shared_same_url,
                "workerName": "shared-worker-same-origin-poc",
            })

            await asyncio.sleep(1)

            same_decisions = controller.decisions[decision_start:]

            print("SharedWorker same-origin result:", shared_same_result)
            print("SharedWorker same-origin decisions:", [
                item for item in same_decisions
                if item["source"] == shared_same_url
            ])
            print(
                "SharedWorker same-origin external requests:",
                sum(server_b.counts.values()) - before_b,
            )

            # SharedWorker multi-hop redirect test
            print("\nTesting SharedWorker multi-hop redirect...")

            decision_start = len(controller.decisions)
            before_b = sum(server_b.counts.values())

            shared_chain_result = await page.evaluate("""
            ({workerUrl, redirectUrl, workerName}) =>
                new Promise(resolve => {
                    let settled = false;
                    const shared = new SharedWorker(workerUrl, workerName);

                    const finish = value => {
                        if (settled) return;
                        settled = true;
                        try { shared.port.close(); } catch (_) {}
                        resolve(value);
                    };

                    shared.port.onmessage = event => finish(event.data);
                    shared.port.start();
                    shared.port.postMessage({url: redirectUrl});

                    setTimeout(
                        () => finish("shared-worker-timeout"),
                        10000
                    );
                })
            """, {
                "workerUrl": shared_worker_url,
                "redirectUrl": chain_start,
                "workerName": "shared-worker-chain-poc",
            })

            await asyncio.sleep(1)

            chain_decisions = controller.decisions[decision_start:]

            print("SharedWorker multi-hop result:", shared_chain_result)
            print("SharedWorker multi-hop decisions:", [
                item for item in chain_decisions
                if item["source"] in (chain_start, chain_middle)
            ])
            print(
                "SharedWorker multi-hop external requests:",
                sum(server_b.counts.values()) - before_b,
            )



            nested_redirect_url = (
                f"http://127.0.0.1:{port_a}/worker-cross-start"
            )

            before_b = sum(server_b.counts.values())
            decision_start = len(controller.decisions)
            target_start = len(controller.attached_targets)
            error_start = len(controller.errors)

            nested_worker_result = await page.evaluate("""
            url => new Promise(resolve => {
                let settled = false;

                const finish = value => {
                    if (settled) return;
                    settled = true;
                    resolve(value);
                };

                const outerCode = `
                    const targetUrl = ${JSON.stringify(url)};

                    const innerCode =
                        "fetch(" + JSON.stringify(targetUrl) + ")" +
                        ".then(response => self.postMessage('completed:' + response.status))" +
                        ".catch(error => self.postMessage('blocked:' + error.name));";

                    const innerBlob = new Blob(
                        [innerCode],
                        { type: "text/javascript" }
                    );

                    const innerUrl = URL.createObjectURL(innerBlob);
                    const innerWorker = new Worker(innerUrl);

                    innerWorker.onmessage = event => {
                        self.postMessage(event.data);
                        innerWorker.terminate();
                        URL.revokeObjectURL(innerUrl);
                    };

                    innerWorker.onerror = event => {
                        self.postMessage("inner-worker-error:" + event.message);
                        innerWorker.terminate();
                        URL.revokeObjectURL(innerUrl);
                    };
                `;

                const outerBlob = new Blob(
                    [outerCode],
                    { type: "text/javascript" }
                );

                const outerUrl = URL.createObjectURL(outerBlob);
                const outerWorker = new Worker(outerUrl);

                outerWorker.onmessage = event => {
                    outerWorker.terminate();
                    URL.revokeObjectURL(outerUrl);
                    finish(event.data);
                };

                outerWorker.onerror = event => {
                    outerWorker.terminate();
                    URL.revokeObjectURL(outerUrl);
                    finish("outer-worker-error:" + event.message);
                };

                setTimeout(() => {
                    outerWorker.terminate();
                    URL.revokeObjectURL(outerUrl);
                    finish("nested-worker-timeout");
                }, 10000);
            })
            """, nested_redirect_url)

            await asyncio.sleep(1)

            nested_decisions = controller.decisions[decision_start:]
            nested_targets = controller.attached_targets[target_start:]
            nested_errors = controller.errors[error_start:]

            print("Nested Worker result:", nested_worker_result)
            print("New Worker target attachments:", [
                item for item in nested_targets
                if item["type"] in ("worker", "shared_worker")
            ])
            print("Nested Worker redirect decisions:", [
                item for item in nested_decisions
                if item["source"] == nested_redirect_url
            ])
            print("Nested Worker setup errors:", nested_errors)
            print(
                "Nested Worker external destination requests:",
                sum(server_b.counts.values()) - before_b,
            )

            print("\nTesting multiple simultaneous popup targets...")

            before_b = sum(server_b.counts.values())
            decision_start = len(controller.decisions)

            popup_results = await asyncio.gather(
                context.new_page(),
                context.new_page(),
            )

            async def navigate_test_popup(popup):
                try:
                    await popup.goto(cross_start, timeout=10000)
                except Exception as exc:
                    print(
                        "Expected popup navigation block:",
                        type(exc).__name__,
                    )

            await asyncio.gather(*(
                navigate_test_popup(popup)
                for popup in popup_results
            ))

            await asyncio.sleep(1)

            print("Popup final URLs:", [
                popup.url for popup in popup_results
            ])

            print("Popup target sessions:", [
                item for item in controller.attached_targets
                if item["type"] == "page"
            ])

            new_decisions = controller.decisions[decision_start:]

            print("New popup redirect decisions:", [
                item for item in new_decisions
                if item["source"] == cross_start
            ])

            print(
                "External destination requests:",
                sum(server_b.counts.values()) - before_b,
            )

            await asyncio.gather(*(
                popup.close() for popup in popup_results
            ))

            for name, start_url, expected_path, decision_source in scenarios:
                print(f"\nScenario: {name}")

                before_b = sum(server_b.counts.values())
                before_a = sum(server_a.counts.values())
                decision_start = len(controller.decisions)

                popup = await context.new_page()

                try:
                    await popup.goto(
                        "about:blank",
                        wait_until="domcontentloaded",
                    )

                    await popup.evaluate(
                        """url => {
                            window.location.href = url;
                        }""",
                        start_url,
                    )

                    try:
                        await popup.wait_for_load_state(
                            "domcontentloaded",
                            timeout=8000,
                        )
                    except Exception:
                        pass

                    await asyncio.sleep(1)

                except Exception as exc:
                    print("Navigation error:", type(exc).__name__)

                for _ in range(100):
                    matching = [
                        item for item in controller.decisions[decision_start:]
                        if item["source"] == decision_source
                    ]
                    if matching:
                        break
                    await asyncio.sleep(0.05)

                matching = [
                    item for item in controller.decisions[decision_start:]
                    if item["source"] == decision_source
                ]

                print("Popup URL:", popup.url)
                print("Matching redirect decisions:", matching)

                if expected_path:
                    expected_url = (
                        f"http://127.0.0.1:{port_a}{expected_path}"
                    )
                    print(
                        "Same-origin destination reached:",
                        popup.url == expected_url,
                    )

                after_b = sum(server_b.counts.values())
                after_a = sum(server_a.counts.values())

                print("Server A new requests:", after_a - before_a)
                print("Server B new requests:", after_b - before_b)

                await popup.close()

            print("\nAll redirect decisions:")
            for decision in controller.decisions:
                print(decision)

            print("\nCDP background errors:", controller.errors)

            await context.close()

    finally:
        if controller:
            await controller.close()

        if browser:
            await browser.close()

        server_a.shutdown()
        server_b.shutdown()
        server_a.server_close()
        server_b.server_close()


if __name__ == "__main__":
    asyncio.run(main())









