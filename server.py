"""Multi-user TCP chat + file-transfer server (standard library only).

Protocol: every message is one line of JSON ending in "\n".
A "file" message is followed immediately by exactly `size` raw bytes.
Run:  python server.py            (local only)
      python server.py --host 0.0.0.0   (reachable from your network)
"""
import argparse
import json
import os
import socket
import threading

MAX_FILE = 10 * 1024 * 1024   # 10 MB limit per file
MAX_LINE = 65536              # longest allowed JSON line


def valid_nick(name):
    """1-16 characters: letters, digits, underscore."""
    return isinstance(name, str) and 1 <= len(name) <= 16 and name.replace("_", "").isalnum()


class ClientConn:
    """One connected client: its socket, a buffered reader, and a write lock."""

    def __init__(self, sock):
        self.sock = sock
        self.rfile = sock.makefile("rb")
        self.wlock = threading.Lock()  # stops two threads interleaving bytes on one socket
        self.nick = None

    def send(self, obj, payload=b""):
        data = json.dumps(obj).encode() + b"\n" + payload
        with self.wlock:
            self.sock.sendall(data)

    def close(self):
        try:
            self.sock.shutdown(socket.SHUT_RDWR)  # wakes any thread blocked reading this socket
        except OSError:
            pass
        for resource in (self.rfile, self.sock):
            try:
                resource.close()
            except OSError:
                pass


class ChatServer:
    def __init__(self, host="127.0.0.1", port=5000):
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind((host, port))
        self.sock.listen()
        self.host, self.port = self.sock.getsockname()[:2]  # port=0 picks a free port
        self.clients = {}                 # nickname -> ClientConn
        self.lock = threading.Lock()      # protects self.clients
        self.running = False

    # ---------- lifecycle ----------
    def serve_forever(self):
        self.running = True
        while self.running:
            try:
                conn, _ = self.sock.accept()
            except OSError:
                break  # socket closed by stop()
            threading.Thread(target=self.handle, args=(ClientConn(conn),), daemon=True).start()

    def start_background(self):
        thread = threading.Thread(target=self.serve_forever, daemon=True)
        thread.start()
        return thread

    def stop(self):
        self.running = False
        self.sock.close()
        with self.lock:
            conns = list(self.clients.values())
        for c in conns:
            c.close()

    # ---------- per-client thread ----------
    def handle(self, c):
        try:
            if not self.register(c):
                return
            while True:
                line = c.rfile.readline(MAX_LINE)
                if not line:
                    break  # client closed the connection
                if not self.dispatch(c, json.loads(line)):
                    break
        except (OSError, ValueError, TypeError, AttributeError):
            pass  # dropped connection or garbage data: just clean up
        finally:
            self.remove(c)

    def register(self, c):
        """First message must be {"type":"nick","name":...}. Returns True on success."""
        msg = json.loads(c.rfile.readline(MAX_LINE))
        name = msg.get("name")
        if msg.get("type") != "nick" or not valid_nick(name):
            c.send({"type": "error", "text": "Nickname must be 1-16 letters, digits or _"})
            return False
        with self.lock:
            if name in self.clients:
                taken = True
            else:
                taken = False
                c.nick = name
                self.clients[name] = c
        if taken:
            c.send({"type": "error", "text": f"Nickname '{name}' is already taken"})
            return False
        c.send({"type": "info", "text": f"Welcome, {name}! Type /help for commands."})
        self.broadcast({"type": "info", "text": f"{name} joined"}, exclude=c)
        print(f"[server] {name} connected")
        return True

    def dispatch(self, c, msg):
        """Handle one message. Returns False to end this client's session."""
        kind = msg.get("type")
        if kind == "msg":
            self.broadcast({"type": "msg", "from": c.nick, "text": str(msg.get("text", ""))[:2000]})
        elif kind == "pm":
            target = self.find(msg.get("to"))
            if target is None:
                c.send({"type": "error", "text": f"No such user: {msg.get('to')}"})
            else:
                pm = {"type": "pm", "from": c.nick, "to": target.nick,
                      "text": str(msg.get("text", ""))[:2000]}
                target.send(pm)
                c.send(pm)
        elif kind == "list":
            with self.lock:
                users = sorted(self.clients)
            c.send({"type": "users", "users": users})
        elif kind == "file":
            try:
                size = int(msg.get("size"))
            except (TypeError, ValueError):
                size = -1
            if not 0 <= size <= MAX_FILE:
                c.send({"type": "error", "text": "Invalid or too large file (max 10 MB)"})
                return False  # we can't safely skip unknown bytes, so end the session
            data = c.rfile.read(size)  # ALWAYS consume the bytes so the stream stays in sync
            if len(data) < size:
                return False
            target = self.find(msg.get("to"))
            if target is None:
                c.send({"type": "error", "text": f"No such user: {msg.get('to')}"})
            else:
                name = os.path.basename(str(msg.get("name", "file"))) or "file"
                target.send({"type": "file", "from": c.nick, "name": name, "size": size}, data)
                c.send({"type": "info", "text": f"Sent '{name}' to {target.nick}"})
        elif kind == "quit":
            return False
        else:
            c.send({"type": "error", "text": "Unknown command"})
        return True

    # ---------- helpers ----------
    def find(self, nick):
        with self.lock:
            return self.clients.get(nick)

    def broadcast(self, obj, exclude=None):
        with self.lock:
            targets = [c for c in self.clients.values() if c is not exclude]
        for c in targets:
            try:
                c.send(obj)
            except OSError:
                pass  # that client's own thread will notice and clean up

    def remove(self, c):
        announce = False
        with self.lock:
            if c.nick and self.clients.get(c.nick) is c:
                del self.clients[c.nick]
                announce = True
        c.close()
        if announce:
            print(f"[server] {c.nick} disconnected")
            self.broadcast({"type": "info", "text": f"{c.nick} left"})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="TCP chat + file-transfer server")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=5000)
    args = parser.parse_args()
    server = ChatServer(args.host, args.port)
    print(f"[server] listening on {server.host}:{server.port}  (Ctrl+C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[server] shutting down")
        server.stop()
