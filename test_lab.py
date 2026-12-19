"""End-to-end smoke checks of the command line and loopback endpoints."""
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from urllib.error import HTTPError
from urllib.request import urlopen

from lab import Handler, ThreadingHTTPServer


def cli(*args):
    return subprocess.run([sys.executable, "-B", str(Path(__file__).with_name("lab.py")), *args],
                          capture_output=True, text=True, timeout=10)


class LabTests(unittest.TestCase):
    def test_cli_round_trip(self):
        with TemporaryDirectory() as folder:
            path = Path(folder, "sample.json")
            path.write_text(cli("example").stdout, encoding="utf-8")
            result = cli("analyze", "--file", path, "--finish", "700")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout)["summary"]["goodput"], 2)
            path.write_text("{}", encoding="utf-8")
            self.assertEqual(cli("analyze", "--file", path).returncode, 2)

    def test_sweep(self):
        points = json.loads(cli("sweep", "--first", "0").stdout)
        self.assertEqual(len(points), 16)
        self.assertTrue(all(p["late_start"] == 120 for p in points))

    def test_http(self):
        with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
            thread = Thread(target=server.serve_forever)
            thread.start()
            try:
                def read(route):
                    with urlopen(f"http://127.0.0.1:{server.server_port}{route}", timeout=5) as res:
                        return res.read()

                for route in ["/", "/lab.css", "/lab.js"]:
                    self.assertTrue(read(route))
                self.assertEqual(json.loads(read("/example.json")), json.loads(cli("example").stdout))
                self.assertEqual(json.loads(read("/api"))["summary"]["goodput"], 1.5)
                result = json.loads(read("/api?first=200&finish=700"))
                self.assertEqual(result["summary"]["late_start"], 4)
                self.assertEqual(len(result["sweep"]), 16)
                for route, code in [("/lab.py", 404), ("/api?first=bad", 400),
                                    ("/api?finish=-1", 400), ("/api?first=1&first=2", 400)]:
                    with self.assertRaises(HTTPError) as exc:
                        read(route)
                    self.assertEqual(exc.exception.code, code)
            finally:
                server.shutdown()
                thread.join()


if __name__ == "__main__":
    unittest.main()
