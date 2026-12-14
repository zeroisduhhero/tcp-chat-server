# Multi-User TCP Chat & File-Transfer Server

A chat room and file-sharing system built from scratch in Python using raw TCP sockets and multi-threading, with no third-party libraries. Many users can connect at once, chat publicly, send private messages, and transfer files to each other. The server keeps running when clients disconnect unexpectedly.

## Features
- Raw TCP sockets, one thread per client
- Unique nicknames with validation
- Public chat, private messages (`/pm`), online user list (`/list`)
- File transfer between users (`/send`), byte-exact, up to 10 MB
- Join/leave announcements and graceful handling of abrupt disconnects
- Defensive server: bad JSON, oversized files, duplicate nicknames and path tricks like `../../x` are handled safely
- 8 integration tests, including 25 simultaneous users

## Files
```
tcp-chat-server/
├── server.py        # The chat server
├── client.py        # Terminal chat client
├── test_chat.py     # Integration tests (real sockets)
├── requirements.txt # (no dependencies)
├── .gitignore
├── LICENSE
└── README.md
```

## Run it (no installs needed, Python 3.9+)
Open **three terminals** (in PyCharm, click the `+` next to "Local" for each new tab).

1. Terminal 1, start the server: `python server.py`
2. Terminal 2, first user: `python client.py` then type a nickname
3. Terminal 3, second user: `python client.py` then type a different nickname

Try: type a message, `/list`, `/pm NICK hello`, and `/send NICK somefile.txt`. Received files are saved to a `downloads` folder.

To chat across your home network, start the server with `python server.py --host 0.0.0.0`, allow it through the Windows firewall prompt, and connect other computers with `python client.py --host YOUR_COMPUTER_IP`.

## Run the tests
```
python -m unittest -v
```

## Protocol
Each message is one line of JSON ending in a newline, for example `{"type":"msg","text":"hi"}`. A file message is a JSON header with `"size": N`, immediately followed by exactly N raw bytes. Reading the header line and then exactly N bytes keeps text and binary data from getting mixed up on the same connection.

| Direction | Types |
|-----------|-------|
| Client to server | `nick`, `msg`, `pm`, `list`, `file`, `quit` |
| Server to client | `info`, `error`, `msg`, `pm`, `users`, `file` |

## Design notes
- A lock protects the shared client dictionary; each connection has its own write lock so two threads can't interleave bytes on one socket.
- The server always reads a file's full payload, even if the recipient doesn't exist, so the stream never goes out of sync.
- Filenames are stripped to their base name to prevent path-traversal.

## Possible improvements
TLS encryption, user authentication, chat rooms, an `asyncio` rewrite for thousands of users, a graphical client.

## License
MIT
