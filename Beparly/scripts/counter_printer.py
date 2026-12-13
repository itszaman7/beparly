"""Loopback receipt printing for a Windows GotiBooks checkout counter."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Lock
from urllib.parse import urlsplit


HOST = "127.0.0.1"
PORT = 17341
MAX_PDF_BYTES = 8 * 1024 * 1024
CHECK_PRINTER = """
$ErrorActionPreference = 'Stop'
$printer = Get-CimInstance -ClassName Win32_Printer |
    Where-Object { $_.Name -eq $env:GOTIBOOKS_COUNTER_PRINTER } |
    Select-Object -First 1
if (!$printer -or $printer.WorkOffline -or $printer.PrinterStatus -in @(6, 7) -or
    $printer.ExtendedPrinterStatus -in @(7, 8, 9, 11, 12, 16, 17, 18, 19, 20)) {
    exit 1
}
"""


class ReceiptPrinter:
    def __init__(self, origin, printer, paper, sumatra):
        self.origin = origin
        self.printer = printer
        self.paper = paper
        self.sumatra = sumatra
        self.print_lock = Lock()

    def ready(self):
        if not self.sumatra.is_file():
            return False
        try:
            result = subprocess.run(
                ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", CHECK_PRINTER],
                env={**os.environ, "GOTIBOOKS_COUNTER_PRINTER": self.printer},
                capture_output=True, timeout=4,
            )
            return result.returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            return False

    def print_pdf(self, pdf):
        if not self.print_lock.acquire(blocking=False):
            return "unavailable"
        try:
            if not self.ready():
                return "unavailable"
            with tempfile.TemporaryDirectory(prefix="gotibooks-receipt-") as folder:
                path = Path(folder) / "receipt.pdf"
                path.write_bytes(pdf)
                try:
                    result = subprocess.run(
                        [str(self.sumatra), "-print-to", self.printer, "-print-settings",
                         "noscale", "-silent", str(path)],
                        timeout=20,
                    )
                except OSError:
                    return "unavailable"
                except subprocess.TimeoutExpired:
                    return "unknown"
                return "sent" if result.returncode == 0 else "unknown"
        except OSError:
            return "unknown"
        finally:
            self.print_lock.release()


class ReceiptHandler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(10)

    def check_request(self, path):
        if (self.headers.get("Host") != f"{HOST}:{self.server.server_port}"
                or self.headers.get("Origin") != self.server.printer.origin):
            self.send_error(403)
            return False
        if self.path != path:
            self.reply(404, "unavailable")
            return False
        return True

    def reply(self, code, status=None):
        data = {"status": status}
        if status == "ready":
            data["paper"] = self.server.printer.paper
        body = json.dumps(data).encode() if status else b""
        self.send_response(code)
        self.send_header("Access-Control-Allow-Origin", self.server.printer.origin)
        self.send_header("Vary", "Origin")
        self.send_header("Cache-Control", "no-store")
        if code == 204:
            self.send_header("Access-Control-Allow-Methods", "GET, POST")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            if self.headers.get("Access-Control-Request-Private-Network") == "true":
                self.send_header("Access-Control-Allow-Private-Network", "true")
        else:
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if body:
            self.wfile.write(body)

    def do_OPTIONS(self):
        path = "/receipt" if self.headers.get("Access-Control-Request-Method") == "GET" else self.job_path
        if self.check_request(path):
            self.reply(204)

    def do_GET(self):
        if self.check_request("/receipt"):
            ready = self.server.printer.ready()
            self.reply(200 if ready else 503, "ready" if ready else "unavailable")

    @property
    def job_path(self):
        return f"/receipt/{self.server.printer.paper}"

    def do_POST(self):
        if not self.check_request(self.job_path):
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            length = 0
        if self.headers.get("Content-Type") != "application/pdf" or not 0 < length <= MAX_PDF_BYTES:
            self.reply(400, "unavailable")
            return
        try:
            pdf = self.rfile.read(length)
        except TimeoutError:
            self.reply(408, "unavailable")
            return
        if len(pdf) != length or not pdf.startswith(b"%PDF-"):
            self.reply(400, "unavailable")
            return
        status = self.server.printer.print_pdf(pdf)
        self.reply({"sent": 200, "unavailable": 503, "unknown": 502}[status], status)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--origin", required=True, help="Exact HTTPS address of the GotiBooks web app")
    parser.add_argument("--printer", required=True, help="Printer name from Windows Settings")
    parser.add_argument("--paper", choices=("58mm", "80mm"), default="80mm")
    parser.add_argument("--sumatra", required=True, type=Path, help="Path to SumatraPDF.exe")
    args = parser.parse_args()
    if os.name != "nt":
        parser.error("The receipt printer helper runs on Windows.")
    origin = urlsplit(args.origin)
    local = origin.scheme == "http" and origin.hostname in {"localhost", "127.0.0.1"}
    if (not origin.hostname or origin.username or origin.path or origin.query or origin.fragment
            or (origin.scheme != "https" and not local)):
        parser.error("Use an exact HTTPS origin with no trailing slash, or localhost for development.")
    sumatra = args.sumatra.resolve()
    if not sumatra.is_file() or sumatra.name.lower() != "sumatrapdf.exe":
        parser.error("Provide an installed SumatraPDF.exe path.")
    with ThreadingHTTPServer((HOST, PORT), ReceiptHandler) as server:
        server.printer = ReceiptPrinter(args.origin, args.printer, args.paper, sumatra)
        print(f"GotiBooks receipt printing is listening for {args.origin}.", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
