# Code Guide (for you; publishing it on GitHub is optional)

## 1. Big picture
A **server** program waits for connections. Each **client** program connects over the network and talks to the server using a fixed message format (a *protocol*). The server relays messages between users. You can run everything on one computer because `127.0.0.1` means "this computer".

## 2. Key concepts
- **Socket**: one end of a network connection. `socket.socket(...)` creates it; `bind` attaches it to an address and port, `listen` waits, `accept` returns a new socket for each connecting client.
- **TCP**: a reliable, ordered stream of bytes. It has no concept of "messages", so we must mark where one ends. That's why every message ends with `\n`.
- **Thread**: lets the server serve many clients at once. Without it, `readline()` on one client would block everyone else. `daemon=True` threads die automatically when the program exits.
- **Race condition / lock**: if two threads change the same dictionary at once, it can corrupt. `with self.lock:` lets only one thread in at a time.
- **Framing**: reading a JSON line, then exactly `size` bytes for files. This is how text and binary share one connection.
- **File-like wrapper**: `sock.makefile("rb")` gives `readline()` and `read(n)` on a socket, with buffering handled for you.

## 3. server.py
- **valid_nick**: allows 1-16 letters, digits, underscores.
- **ClientConn**: bundles a client's socket, its buffered reader, its nickname, and a `wlock`. `send()` builds `JSON + newline + optional raw bytes` and sends it in one locked step. `close()` first calls `shutdown`, which wakes any thread blocked reading that socket; closing a reader while another thread is blocked on it can freeze the program (a deadlock I hit and fixed during testing).
- **ChatServer.__init__**: creates the listening socket. `SO_REUSEADDR` lets you restart quickly. Passing port 0 makes the OS choose a free port, which tests use.
- **serve_forever**: loops on `accept()`, starting a thread (`handle`) per client. `stop()` closes the socket, which makes `accept()` raise and the loop end.
- **handle**: the per-client thread. Registers the user, then loops reading JSON lines and calling `dispatch`. The `try/except` catches network errors and bad data; `finally: self.remove(c)` guarantees cleanup however the session ends. That's the "error recovery on disconnect".
- **register**: first message must be a valid, unused nickname. The check-and-add happens inside one lock so two people can't claim the same name simultaneously.
- **dispatch**: handles each message type. For `file`, it validates the size, reads exactly that many bytes (even if the target is missing), sanitizes the filename with `os.path.basename`, and forwards header + bytes.
- **broadcast**: copies the client list under the lock, then sends outside the lock so one slow client can't stall the lock.
- **remove**: deletes the client and announces "X left".

## 4. client.py
- **main**: asks for a nickname, connects (with a friendly error if the server is down), starts the `receive` thread, then loops on `input()`.
- **receive** (background thread): prints whatever the server sends; for files it reads exactly `size` bytes and saves them. Two threads let you type and receive at the same time.
- **handle_input**: converts commands like `/pm bob hi` into protocol messages.
- **save_file**: avoids overwriting by adding `_1`, `_2`, etc.

## 5. Tests (test_chat.py)
They start a real server on a free port and connect real sockets. `connect()` waits for the welcome message first; without it, tests sent messages before the server had registered the user (a test race I fixed). `read_until` skips unrelated join/leave notices. The tests cover: broadcast, private messages staying private, duplicate/invalid nicknames, user list, a 100 KB binary file arriving byte-exact with path stripping, abrupt disconnect with the server surviving, and 25 simultaneous users.

## 6. Interview questions you should be able to answer
- *Why one thread per client?* Blocking reads; simple to reason about. Limits: memory per thread, so `asyncio` scales better.
- *Why locks?* Shared dictionary and per-socket writes.
- *What if a client vanishes?* `readline` returns empty or raises; `finally` removes them and announces it.
- *How do you send text and files on one connection?* Length-prefixed framing: header says the size, then exactly that many bytes.
- *Security gaps?* No encryption or authentication; mitigations like TLS are listed in the README.

## 7. Resume bullets (accurate to what the tests verify)
- "Built a multi-threaded TCP chat and file-transfer server in Python using raw sockets, supporting public and private messaging, nickname validation, and 10 MB file transfers."
- "Designed a JSON-line protocol with length-prefixed binary framing and wrote an integration test suite (8 tests, including 25 concurrent users and abrupt-disconnect recovery)."
Say "tested with 25 concurrent users" rather than a bigger number you haven't run.

## 8. A real bug story (great for interviews)
While testing, the server froze because closing a socket's reader while another thread was blocked reading it caused a deadlock. Calling `shutdown()` first wakes the blocked thread. A second bug was a race in my own tests (messages sent before registration finished). Being able to describe debugging like this shows real understanding.
