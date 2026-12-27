"""Run the C++ dependency probe against a loopback-only HTTP fixture."""

from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import subprocess
import sys
from threading import Thread


class Echo(BaseHTTPRequestHandler):
    def do_POST(self):
        data = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        if self.path != '/echo' or data != {'topic': '递归'}:
            self.send_error(400)
            return
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.end_headers()
        self.wfile.write(json.dumps({'received': data['topic']}).encode())


with HTTPServer(('127.0.0.1', 0), Echo) as server:
    thread = Thread(target=server.serve_forever, args=(0.05,), daemon=True)
    thread.start()
    try:
        subprocess.run([sys.argv[1], str(server.server_port)], check=True, timeout=15)
    finally:
        server.shutdown()
        thread.join()
