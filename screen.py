"""Shows verses on a projector through a web page served from this computer."""
import json
import os
import socket
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

FONT = Path(__file__).parent / "cards" / "NotoSerif-SemiBold.ttf"  # has the Twi letters
PAGE = Path(__file__).with_name("screen.html")


class Screen:
    def __init__(self, seconds=60, church="", turn="auto", letters=300,
                 clock=time.monotonic):
        self.seconds, self.church, self.clock = seconds, church, clock
        self.turn = turn        # "auto" (reading speed), "manual", or seconds per page
        self.letters = letters  # long passages are split into pages of about this size
        self.held = None        # the page someone turned to by hand
        self.lock = threading.Lock()
        self.count, self.ref, self.pages, self.start = int(time.time()), None, [], 0

    def show(self, ref, blocks):
        """blocks: [(title, version, [(number, text)])], one for each language."""
        pages = []
        size = sum(len(t) for _, _, verses in blocks for _, t in verses)
        if len(blocks) == 2 and all(len(b[2]) == 1 for b in blocks) and size <= self.letters * 1.5:
            # One short verse in two languages fits on one page.
            (title, one, first), (_, two, second) = blocks
            pages = [{"title": title, "version": f"{one}, {two}", "numbers": False,
                      "verses": [[*first[0], ""], [*second[0], "second"]]}]
        else:
            for title, version, verses in blocks:
                letters, many = 0, len(verses) > 1
                page = {"title": title, "version": version, "numbers": many, "verses": []}
                for number, text in verses:
                    if page["verses"] and letters + len(text) > self.letters:
                        pages.append(page)
                        page, letters = {**page, "verses": []}, 0
                    page["verses"].append([number, text, ""])
                    letters += len(text)
                pages.append(page)
        with self.lock:
            self.count += 1
            self.ref, self.pages, self.start = ref, pages, self.clock()
            self.held = 0 if self.turn == "manual" and len(pages) > 1 else None

    def clear(self, ref=None):
        """Blank the screen. With a ref, only if that verse is the one showing."""
        with self.lock:
            if ref is None or ref == self.ref:
                self.ref, self.pages = None, []

    def current(self):
        """Index of the page to show now, or None."""
        if self.held is not None and self.pages:
            return self.held
        left = self.clock() - self.start
        for i, page in enumerate(self.pages):
            # Time to read each page aloud; the last one stays up for the full time.
            stay = max(8, sum(len(t) for _, t, _ in page["verses"]) / 13) if self.turn in ("auto", "manual") else self.turn
            if i == len(self.pages) - 1:
                stay = max(stay, self.seconds)
            if left < stay:
                return i
            left -= stay
        return None

    def move(self, step):
        """Turn the page by hand. It then stays put until the next move, verse or clear."""
        with self.lock:
            i = self.current()
            if i is None:
                return "Nothing is on the screen."
            self.held = min(max(i + step, 0), len(self.pages) - 1)
            return f"{self.pages[self.held]['title']}: page {self.held + 1} of {len(self.pages)}"

    def state(self):
        with self.lock:
            i = self.current()
            if i is None:
                return {"id": "", "church": self.church}
            return {"id": f"{self.count}.{i}", **self.pages[i],
                    "page": i + 1, "pages": len(self.pages), "church": self.church}

    def serve(self, port=8000, lan=False):
        screen = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                path = self.path.split("?")[0]
                if path == "/":
                    kind, body = "text/html", PAGE.read_bytes()
                elif path == "/font":
                    kind, body = "font/ttf", FONT.read_bytes()
                elif path == "/state":
                    kind, body = "application/json", json.dumps(screen.state()).encode()
                else:
                    return self.send_error(404)
                self.send_response(200)
                self.send_header("Content-Type", kind if path == "/font" else f"{kind}; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)

            def do_POST(self):
                # Only this computer, and only our own page (other websites can't add this header).
                if self.client_address[0] != "127.0.0.1" or self.headers.get("X-Screen") != "1":
                    return self.send_error(403)
                actions = {"/next": lambda: screen.move(1), "/back": lambda: screen.move(-1), "/clear": screen.clear,
                           "/hold": lambda: screen.move(0)}
                if self.path not in actions:
                    return self.send_error(404)
                actions[self.path]()
                self.send_response(204)
                self.end_headers()

            def log_message(self, *args):
                pass

        class Server(ThreadingHTTPServer):
            daemon_threads = True
            allow_reuse_address = os.name != "nt"  # on Windows this would hide a port clash

            def handle_error(self, request, address):
                pass  # a browser tab closing mid-request isn't worth reporting

        try:
            server = Server(("0.0.0.0" if lan else "127.0.0.1", port), Handler)
        except OSError:
            sys.exit(f"Port {port} is in use. Close the other copy of the bot, or set SCREEN_PORT to another number.")
        threading.Thread(target=server.serve_forever, daemon=True).start()
        print(f"Projector screen: http://localhost:{port}")
        if lan:
            print(f"From another computer on this network: http://{lan_address()}:{port}")
        return server


def lan_address():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.0.2.1", 9))  # sends nothing; just asks which address would be used
            return s.getsockname()[0]
        except OSError:
            return "this-computer's-IP"
