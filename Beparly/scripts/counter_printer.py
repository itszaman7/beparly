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
$printers = Get-CimInstance -ClassName Win32_Printer
$name = $env:GOTIBOOKS_COUNTER_PRINTER
$printer = if ($name) {
    $printers | Where-Object { $_.Name -eq $name } | Select-Object -First 1
} else {
    $printers | Where-Object { $_.Default -and $_.PortName -notin @('PORTPROMPT:', 'FILE:', 'NUL:') -and
        $_.Name -notmatch 'Microsoft Print to PDF|Microsoft XPS Document Writer|OneNote|^Fax$|PDF' } |
        Select-Object -First 1
}
if (!$printer) { exit 2 }
if ($printer.WorkOffline -or $printer.PrinterStatus -in @(6, 7) -or
    $printer.ExtendedPrinterStatus -in @(7, 8, 9, 11, 12, 16, 17, 18, 19, 20)) {
    exit 3
}
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
[Console]::WriteLine($printer.Name)
"""


class ReceiptPrinter:
    def __init__(self, origin, printer, paper, sumatra):
        self.origin = origin
        self.printer = printer
        self.paper = paper
        self.sumatra = sumatra
        self.print_lock = Lock()

    def detect_printer(self):
        if not self.sumatra.is_file():
            return None, "pdf_engine_missing"
        try:
            result = subprocess.run(
                ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", CHECK_PRINTER],
                env={**os.environ, "GOTIBOOKS_COUNTER_PRINTER": self.printer or ""},
                capture_output=True, encoding="utf-8", errors="replace", timeout=4,
            )
        except (OSError, subprocess.TimeoutExpired):
            return None, "detection_failed"
        if result.returncode == 0 and result.stdout.strip():
            return result.stdout.strip(), None
        if result.returncode == 2:
            return None, "configured_missing" if self.printer else "no_default"
        if result.returncode == 3:
            return None, "offline"
        return None, "detection_failed"

    def print_pdf(self, pdf):
        if not self.print_lock.acquire(blocking=False):
            return "unavailable", "busy"
        try:
            printer, reason = self.detect_printer()
            if not printer:
                return "unavailable", reason
            with tempfile.TemporaryDirectory(prefix="gotibooks-receipt-") as folder:
                path = Path(folder) / "receipt.pdf"
                path.write_bytes(pdf)
                try:
                    result = subprocess.run(
                        [str(self.sumatra), "-print-to", printer, "-print-settings",
                         "noscale", "-silent", str(path)],
                        timeout=20,
                    )
                except OSError:
                    return "unavailable", "pdf_engine_failed"
                except subprocess.TimeoutExpired:
                    return "unknown", None
                return ("sent", None) if result.returncode == 0 else ("unknown", None)
        except OSError:
            return "unknown", None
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

    def reply(self, code, status=None, reason=None):
        data = {"status": status}
        if status == "ready":
            data["paper"] = self.server.printer.paper
        if reason:
            data["reason"] = reason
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
            printer, reason = self.server.printer.detect_printer()
            self.reply(200 if printer else 503, "ready" if printer else "unavailable", reason)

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
        status, reason = self.server.printer.print_pdf(pdf)
        self.reply({"sent": 200, "unavailable": 503, "unknown": 502}[status], status, reason)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--origin", required=True, help="Exact HTTPS address of the GotiBooks web app")
    parser.add_argument("--printer", help="Printer name from Windows Settings (defaults to the Windows default printer)")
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
