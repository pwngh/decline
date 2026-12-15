"""Serve the generated site on loopback while running the Chromium suites."""

from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import subprocess
import sys
from threading import Thread


ROOT = Path(__file__).resolve().parents[1]


class QuietHandler(SimpleHTTPRequestHandler):
    # Even a failing privacy test should keep request targets out of CI logs.
    def log_message(self, *args):
        pass


def main():
    handler = partial(QuietHandler, directory=ROOT / "docs")
    # A cold documentation page can request more assets at once than the
    # default socket backlog on older Python runtimes.
    ThreadingHTTPServer.request_queue_size = 128
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        origin = f"http://127.0.0.1:{server.server_port}"
        thread = Thread(target=server.serve_forever)
        thread.start()
        try:
            for name in ("search", "compare", "paste", "run", "debugger"):
                page = "usage.html" if name == "run" else "index.html"
                suite = ROOT / "test" / f"docs-{name}-browser.py"
                subprocess.run([sys.executable, suite, f"{origin}/{page}"], check=True)
        finally:
            server.shutdown()
            thread.join()


if __name__ == "__main__":
    main()
