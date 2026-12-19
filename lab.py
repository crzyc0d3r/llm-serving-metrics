"""Inspect a timed request cohort, or serve the interactive example locally."""

import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from metrics import analyze, demo, sweep

HERE = Path(__file__).resolve().parent
ASSETS = {"/": ("index.html", "text/html"), "/lab.css": ("lab.css", "text/css"),
          "/lab.js": ("lab.js", "text/javascript")}


def report(data, first, finish):
    result = analyze(data, first, finish)
    result["targets"] = {"ttft_ms": first, "e2el_ms": finish}
    return result


class Handler(BaseHTTPRequestHandler):
    def send_bytes(self, data, kind, status=200):
        self.send_response(status)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        url = urlsplit(self.path)
        if url.path in ASSETS:
            name, kind = ASSETS[url.path]
            self.send_bytes((HERE / name).read_bytes(), kind)
            return
        if url.path == "/example.json":
            self.send_bytes(json.dumps(demo(), indent=2).encode(), "application/json")
            return
        if url.path != "/api":
            self.send_error(404)
            return
        try:
            params = parse_qs(url.query, strict_parsing=True, max_num_fields=2,
                              keep_blank_values=True)
            if params.keys() - {"first", "finish"} or any(len(v) != 1 for v in params.values()):
                raise ValueError
            first = int(params.get("first", ["300"])[0])
            finish = int(params.get("finish", ["500"])[0])
            if not (0 <= first <= 60000 and 0 <= finish <= 60000):
                raise ValueError
        except ValueError:
            self.send_bytes(b"Expected first and finish in whole milliseconds from 0 to 60000.",
                            "text/plain", 400)
            return
        output = report(demo(), first, finish)
        output["sweep"] = sweep(first, finish)
        self.send_bytes(json.dumps(output, allow_nan=False).encode(), "application/json")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    modes.add_parser("example", help="Print the sample trace")
    serve = modes.add_parser("serve", help="Open a loopback HTTP server")
    serve.add_argument("--port", type=int, default=8919)
    compare = modes.add_parser("sweep", help="Model increasing request rates")
    measure = modes.add_parser("analyze", help="Measure a trace or the built-in sample")
    measure.add_argument("--file", type=Path, help="JSON trace file")
    for mode in (measure, compare):
        mode.add_argument("--first", type=int, default=300, help="First-token limit in ms")
        mode.add_argument("--finish", type=int, default=500, help="Completion limit in ms")
    args = parser.parse_args()
    try:
        if args.mode == "serve":
            with ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as server:
                print(f"Open http://127.0.0.1:{server.server_port}/", flush=True)
                server.serve_forever()
            return
        if args.mode == "example":
            output = demo()
        elif args.mode == "sweep":
            output = sweep(args.first, args.finish)
        else:
            data = json.loads(args.file.read_text(encoding="utf-8-sig")) if args.file else demo()
            output = report(data, args.first, args.finish)
        print(json.dumps(output, indent=2, allow_nan=False))
    except (OSError, ValueError, OverflowError) as exc:
        parser.error(str(exc))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
