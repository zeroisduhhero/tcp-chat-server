"""Terminal chat client. Run:  python client.py   (start server.py first)"""
import argparse
import json
import os
import socket
import threading

HELP = ("Commands:  /pm NICK TEXT   private message\n"
        "           /send NICK PATH send a file\n"
        "           /list           who is online\n"
        "           /quit           leave\n"
        "Anything else is sent to everyone.")


def save_file(folder, name, data):
    """Save received bytes into `folder`, never overwriting an existing file."""
    os.makedirs(folder, exist_ok=True)
    name = os.path.basename(name) or "file"
    base, ext = os.path.splitext(name)
    path, n = os.path.join(folder, name), 1
    while os.path.exists(path):
        path = os.path.join(folder, f"{base}_{n}{ext}")
        n += 1
    with open(path, "wb") as f:
        f.write(data)
    return path


def receive(rfile, folder, done):
    """Background thread: print everything the server sends."""
    try:
        while True:
            line = rfile.readline()
            if not line:
                break
            msg = json.loads(line)
            kind = msg.get("type")
            if kind == "msg":
                print(f"[{msg['from']}] {msg['text']}")
            elif kind == "pm":
                print(f"[PM {msg['from']} -> {msg['to']}] {msg['text']}")
            elif kind == "users":
                print("Online: " + ", ".join(msg["users"]))
            elif kind in ("info", "error"):
                print(f"* {msg['text']}")
            elif kind == "file":
                data = rfile.read(msg["size"])
                print(f"* Received '{msg['name']}' from {msg['from']} -> {save_file(folder, msg['name'], data)}")
    except (OSError, ValueError):
        pass
    done.set()
    print("* Disconnected from server. Press Enter to exit.")


def send_json(sock, obj, payload=b""):
    sock.sendall(json.dumps(obj).encode() + b"\n" + payload)


def handle_input(sock, text):
    """Turn what the user typed into a protocol message. Returns False to quit."""
    if text == "/quit":
        send_json(sock, {"type": "quit"})
        return False
    if text == "/help":
        print(HELP)
    elif text == "/list":
        send_json(sock, {"type": "list"})
    elif text.startswith("/pm "):
        parts = text.split(" ", 2)
        if len(parts) < 3:
            print("Usage: /pm NICK TEXT")
        else:
            send_json(sock, {"type": "pm", "to": parts[1], "text": parts[2]})
    elif text.startswith("/send "):
        parts = text.split(" ", 2)
        if len(parts) < 3 or not os.path.isfile(parts[2]):
            print("Usage: /send NICK PATH   (file must exist)")
        else:
            with open(parts[2], "rb") as f:
                data = f.read()
            send_json(sock, {"type": "file", "to": parts[1], "name": os.path.basename(parts[2]),
                             "size": len(data)}, data)
    elif text.startswith("/"):
        print("Unknown command. Type /help")
    else:
        send_json(sock, {"type": "msg", "text": text})
    return True


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=5000)
    parser.add_argument("--downloads", default="downloads")
    args = parser.parse_args()
    nick = input("Choose a nickname: ").strip()
    try:
        sock = socket.create_connection((args.host, args.port), timeout=5)
    except OSError as err:
        print(f"Could not connect to {args.host}:{args.port} ({err}). Is server.py running?")
        return
    sock.settimeout(None)
    send_json(sock, {"type": "nick", "name": nick})
    done = threading.Event()
    threading.Thread(target=receive, args=(sock.makefile("rb"), args.downloads, done), daemon=True).start()
    print(HELP)
    while not done.is_set():
        try:
            text = input().strip()
        except (EOFError, KeyboardInterrupt):
            break
        if done.is_set() or not text:
            continue
        try:
            if not handle_input(sock, text):
                break
        except OSError:
            print("* Connection lost.")
            break
    sock.close()


if __name__ == "__main__":
    main()
