"""Integration tests: a real server on a free port, real TCP clients.
Run with:  python -m unittest -v
"""
import json
import socket
import unittest
from server import ChatServer


def send(sock, obj, payload=b""):
    sock.sendall(json.dumps(obj).encode() + b"\n" + payload)


def read_until(rfile, kind):
    """Read messages until one of type `kind` arrives (skips join/leave info)."""
    while True:
        msg = json.loads(rfile.readline())
        if msg["type"] == kind:
            return msg


class ChatTests(unittest.TestCase):
    def setUp(self):
        self.server = ChatServer("127.0.0.1", 0)
        self.server.start_background()
        self.socks = []

    def tearDown(self):
        for s, _ in self.socks:
            s.close()
        self.server.stop()

    def connect(self, nick, wait=True):
        s = socket.create_connection(("127.0.0.1", self.server.port), timeout=3)
        f = s.makefile("rb")
        self.socks.append((s, f))
        send(s, {"type": "nick", "name": nick})
        if wait:
            f.readline()  # wait for the server's welcome so the user is registered
        return s, f

    def test_broadcast(self):
        a, fa = self.connect("alice")
        b, fb = self.connect("bob")
        send(a, {"type": "msg", "text": "hello"})
        msg = read_until(fb, "msg")
        self.assertEqual((msg["from"], msg["text"]), ("alice", "hello"))

    def test_private_message_only_reaches_target(self):
        a, fa = self.connect("alice")
        b, fb = self.connect("bob")
        c, fc = self.connect("carol")
        send(a, {"type": "pm", "to": "bob", "text": "secret"})
        self.assertEqual(read_until(fb, "pm")["text"], "secret")
        send(a, {"type": "msg", "text": "public"})
        self.assertEqual(read_until(fc, "msg")["text"], "public")  # carol never saw the pm

    def test_duplicate_nickname_rejected(self):
        self.connect("alice")
        _, f2 = self.connect("alice", wait=False)
        self.assertEqual(read_until(f2, "error")["type"], "error")

    def test_invalid_nickname_rejected(self):
        _, f = self.connect("bad name!", wait=False)
        self.assertEqual(read_until(f, "error")["type"], "error")

    def test_user_list(self):
        a, fa = self.connect("alice")
        self.connect("bob")
        send(a, {"type": "list"})
        self.assertEqual(read_until(fa, "users")["users"], ["alice", "bob"])

    def test_file_transfer_is_byte_exact(self):
        a, fa = self.connect("alice")
        b, fb = self.connect("bob")
        data = bytes(range(256)) * 400  # ~100 KB of binary, includes newline bytes
        send(a, {"type": "file", "to": "bob", "name": "../evil/x.bin", "size": len(data)}, data)
        header = read_until(fb, "file")
        self.assertEqual(header["name"], "x.bin")  # path stripped for safety
        self.assertEqual(fb.read(header["size"]), data)

    def test_disconnect_is_announced_and_server_survives(self):
        a, fa = self.connect("alice")
        b, fb = self.connect("bob")
        b.shutdown(socket.SHUT_RDWR)  # abrupt disconnect, no goodbye
        b.close()
        self.assertIn("bob left", self._wait_left(fa))
        send(a, {"type": "list"})
        self.assertEqual(read_until(fa, "users")["users"], ["alice"])

    def _wait_left(self, f):
        while True:
            text = json.loads(f.readline()).get("text", "")
            if "left" in text:
                return text

    def test_25_concurrent_users(self):
        clients = [self.connect(f"user{i}") for i in range(25)]
        send(clients[0][0], {"type": "msg", "text": "ping"})
        for _, f in clients:
            self.assertEqual(read_until(f, "msg")["text"], "ping")


if __name__ == "__main__":
    unittest.main()
