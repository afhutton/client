import socket
import ssl
import threading
import queue
import sys

HOST = "localhost"
PORT = 3500

# The server's certificate. Put a copy of it next to this file.
CERT_FILE = "cert.pem"

# What each status code from the server means, in plain words
STATUS_MESSAGES = {
    "100": "You joined the chat.",
    "101": "That username is already taken.",
    "102": "Username is too long (max 16 characters).",
    "103": "Username can only use letters and numbers.",
    "104": "Username can't be empty.",
    "200": "You left the chat.",
    "300": "Message sent.",
    "301": "Message is too long (max 1000 characters).",
    "400": "Private message sent.",
    "401": "Nobody with that username is in the chat.",
    "402": "Private message is too long (max 1000 characters).",
    "403": "That isn't a valid username.",
    "500": "The server didn't understand that.",
}

HELP_TEXT = """
How to chat:
  type anything            send a message to everyone
  /msg <name> <message>    send a private message
  /help                    show this help
  /quit                    leave the chat
"""


def send(sock, line):
    # Every protocol line ends with \r\n
    sock.sendall((line + "\r\n").encode("utf-8"))


def receive_messages(reader, status_queue):
    # Runs in the background and prints anything the server sends us
    for line in reader:
        line = line.removesuffix("\r\n")

        # A status code is exactly 3 digits. Hand it to the main thread.
        if len(line) == 3 and line.isdigit():
            status_queue.put(line)
            continue

        parts = line.split(" ", 2)
        command = parts[0]

        if command == "PUBLIC" and len(parts) == 3:
            print(f"[{parts[1]}] {parts[2]}")
        elif command == "PRIVATE" and len(parts) == 3:
            print(f"[private from {parts[1]}] {parts[2]}")
        elif command == "JOINED" and len(parts) == 2:
            print(f"*** {parts[1]} joined the chat")
        elif command == "LEFT" and len(parts) == 2:
            print(f"*** {parts[1]} left the chat")

    # The loop ends when the server closes the connection
    print("Disconnected from server.")
    status_queue.put(None)


def wait_for_status(status_queue):
    # Wait for the server's reply to the command we just sent
    try:
        return status_queue.get(timeout=5)
    except queue.Empty:
        print("The server didn't respond.")
        return None


def main():
    # You can pass a different host, e.g. python chat_client.py 192.168.1.5
    host = sys.argv[1] if len(sys.argv) > 1 else HOST

    # Trust only the server's own certificate (cert.pem)
    try:
        context = ssl.create_default_context(cafile=CERT_FILE)
    except FileNotFoundError:
        print(f"Could not find {CERT_FILE}. Put the server's cert.pem next to this file.")
        return

    try:
        plain_sock = socket.create_connection((host, PORT))
        # Wrap the connection in TLS. This checks the server's certificate
        # matches the address we connected to.
        sock = context.wrap_socket(plain_sock, server_hostname=host)
    except ssl.SSLError as e:
        print(f"TLS failed: {e}")
        print("Make sure cert.pem is the server's current certificate and includes this address.")
        return
    except OSError:
        print(f"Could not connect to {host}:{PORT}. Is the server running?")
        return

    # newline="\r\n" makes each line end only at \r\n, like the protocol says
    reader = sock.makefile("r", encoding="utf-8", errors="replace", newline="\r\n")
    status_queue = queue.Queue()

    listener = threading.Thread(target=receive_messages, args=(reader, status_queue), daemon=True)
    listener.start()

    try:
        # Keep asking for a username until the join works
        while True:
            name = input("Choose a username: ")
            send(sock, "JOIN " + name)
            status = wait_for_status(status_queue)

            if status is None:
                return
            print(STATUS_MESSAGES.get(status, "Unknown reply: " + status))
            if status == "100":
                break

        print(HELP_TEXT)

        # Main chat loop
        while True:
            text = input()

            if text == "/help":
                print(HELP_TEXT)
                continue

            if text == "/quit":
                send(sock, "EXIT")
                status = wait_for_status(status_queue)
                if status is not None:
                    print(STATUS_MESSAGES.get(status, "Unknown reply: " + status))
                break

            if text == "/msg" or text.startswith("/msg "):
                parts = text.split(" ", 2)
                if len(parts) < 2:
                    print("Usage: /msg <name> <message>")
                    continue
                recipient = parts[1]
                message = parts[2] if len(parts) == 3 else ""
                send(sock, f"PRIVATE {recipient} {message}")
            else:
                send(sock, "PUBLIC " + text)

            status = wait_for_status(status_queue)
            if status is None:
                break

            # Only show the status if something went wrong
            if status not in ("300", "400"):
                print(STATUS_MESSAGES.get(status, "Unknown reply: " + status))

    except (KeyboardInterrupt, EOFError):
        # Ctrl+C: leave the chat politely
        try:
            send(sock, "EXIT")
        except OSError:
            pass

    sock.close()


if __name__ == "__main__":
    main()
