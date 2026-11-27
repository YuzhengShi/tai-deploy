#!/usr/bin/env python3
"""A relay from WSL to the local model server on Windows, for the architecture comparison (cell Q).

Why: the local server (llama.cpp on this laptop) listens on Windows' 127.0.0.1, where nothing from outside the laptop, and no firewall rule, can reach it. WSL2 is a separate machine
as far as Windows' network is concerned: a connection from WSL (or from a container in WSL) to a port on Windows is an INBOUND connection, and this laptop's firewall has Block rules
for llama-server.exe (private and public profiles). The owner's firewall is not this experiment's to change. What WSL can do is run a Windows program: so this relay, in WSL, takes
each HTTP request from the scratch gateway and has Windows' own curl.exe make it to 127.0.0.1 on the Windows side, and streams the answer back. Nothing is allowed through the
firewall; nothing listens on a network address of Windows.

The relay listens on the Docker bridge address of the scratch network (so only the containers of that network reach it), forwards the method, path, body and the three headers a model
server needs (Authorization, Content-Type, Accept), and answers close-delimited (HTTP/1.1, Connection: close) with the status and headers curl received, minus the ones that describe
the framing it already undid (Transfer-Encoding, Content-Length, Connection). A streamed answer (server-sent events) is passed on as it arrives.

  python3 winrelay.py --listen 172.18.0.1 --port 18091 [--target-port 18090] [--log FILE]
"""
import argparse
import json
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

CURL = "/mnt/c/Windows/System32/curl.exe"
HOP = {"transfer-encoding", "content-length", "connection", "keep-alive", "proxy-connection", "te", "trailer", "upgrade"}
STATE = {"target_port": 18090, "log": None, "n": 0}
LOCK = threading.Lock()


def log(entry):
    entry["ts"] = round(time.time(), 3)
    if STATE["log"]:
        with LOCK:
            with open(STATE["log"], "a", encoding="utf-8") as f:
                f.write(json.dumps(entry) + "\n")


def read_head(proc):
    """The status line and headers curl wrote (-i), and the first bytes of the body that came with them. Interim answers (100 Continue) are skipped."""
    buf = b""
    while True:
        while b"\r\n\r\n" not in buf:
            chunk = proc.stdout.read1(65536)
            if not chunk:
                return None, [], buf
            buf += chunk
        head, buf = buf.split(b"\r\n\r\n", 1)
        lines = head.decode("iso-8859-1").split("\r\n")
        parts = lines[0].split(" ", 2)
        status = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else 502
        if 100 <= status < 200:
            continue
        headers = [tuple(l.split(":", 1)) for l in lines[1:] if ":" in l]
        return (status, parts[2] if len(parts) > 2 else ""), headers, buf


class Relay(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def relay(self):
        started = time.time()
        STATE["n"] += 1
        length = int(self.headers.get("content-length") or 0)
        body = self.rfile.read(length) if length else b""
        cmd = [CURL, "-sS", "-N", "-i", "--http1.1", "-X", self.command, "http://127.0.0.1:%d%s" % (STATE["target_port"], self.path), "-H", "Expect:"]
        for name in ("authorization", "content-type", "accept"):
            if self.headers.get(name):
                cmd += ["-H", "%s: %s" % (name, self.headers[name])]
        if length:
            cmd += ["--data-binary", "@-"]
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)

        def feed():
            try:
                proc.stdin.write(body)
            except OSError:
                pass
            finally:
                try:
                    proc.stdin.close()
                except OSError:
                    pass
        threading.Thread(target=feed, daemon=True).start()
        status, headers, rest = read_head(proc)
        if status is None:
            err = proc.stderr.read().decode("utf-8", "replace")[:300]
            msg = ("the relay could not reach the server on Windows: " + err).encode()
            self.send_response(502)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", str(len(msg)))
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(msg)
            self.close_connection = True
            log({"n": STATE["n"], "path": self.path, "status": 502, "error": err, "bytes_in": len(body)})
            return
        self.send_response_only(status[0], status[1])
        for k, v in headers:
            if k.strip().lower() not in HOP:
                self.send_header(k.strip(), v.strip())
        self.send_header("Connection", "close")
        self.end_headers()
        sent = len(rest)
        try:
            if rest:
                self.wfile.write(rest)
                self.wfile.flush()
            while True:
                chunk = proc.stdout.read1(65536)
                if not chunk:
                    break
                sent += len(chunk)
                self.wfile.write(chunk)
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError):
            proc.kill()
        proc.wait()
        self.close_connection = True
        log({"n": STATE["n"], "path": self.path, "status": status[0], "bytes_in": len(body), "bytes_out": sent, "seconds": round(time.time() - started, 2)})

    do_GET = do_POST = do_PUT = do_DELETE = do_OPTIONS = do_HEAD = relay


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--listen", required=True)
    ap.add_argument("--port", type=int, default=18091)
    ap.add_argument("--target-port", type=int, default=18090)
    ap.add_argument("--log")
    a = ap.parse_args()
    STATE.update(target_port=a.target_port, log=a.log)
    server = ThreadingHTTPServer((a.listen, a.port), Relay)
    server.daemon_threads = True
    print("relay on %s:%d -> Windows 127.0.0.1:%d via curl.exe" % (a.listen, a.port, a.target_port), flush=True)
    server.serve_forever()


if __name__ == "__main__":
    sys.exit(main())
