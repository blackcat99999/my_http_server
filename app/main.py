import socket
import os
import threading
import gzip
import io
from typing import Dict, List, Any

# Directory to store or read files from
FILES_DIR = "./tmp"


def handle_client(client_socket: socket.socket) -> None:
    """Handles all HTTP requests from a single client connection.

    This function reads and parses an HTTP request from the client socket,
    then generates and sends an appropriate HTTP response. It is designed to
    handle various routes, including file uploads, file downloads, string echo,
    and user-agent retrieval. The function supports persistent connections
    by looping until the client closes the connection.

    Args:
        client_socket: The socket object for the client connection.
    """
    try:
        while True:
            # Read until full HTTP header is received
            request = b""
            while b"\r\n\r\n" not in request:
                chunk = client_socket.recv(1024)
                if not chunk:
                    return  # Client closed the connection
                request += chunk

            # Split headers from body
            header_data, _, body = request.partition(b"\r\n\r\n")
            header_lines: List[str] = header_data.decode().splitlines()

            if not header_lines:
                break

            # Parse the request line (e.g., GET /path HTTP/1.1)
            request_line: str = header_lines[0]
            method, path, _ = request_line.split()

            # Parse headers into a dictionary
            headers: Dict[str, str] = {}
            for line in header_lines[1:]:
                if ": " in line:
                    key, value = line.split(": ", 1)
                    headers[key.lower()] = value

            # Check for Connection: close
            should_close: bool = headers.get("connection", "").lower() == "close"

            # Function to optionally close the connection
            def maybe_close() -> bool:
                if should_close:
                    client_socket.close()
                    return True
                return False

            # Prepare the response headers list (populated in each branch)
            response_headers: List[str] = []

            # Handle POST /files/{filename} — save body content to file
            if method == "POST" and path.startswith("/files/"):
                filename: str = path[len("/files/"):]
                filepath: str = os.path.join(FILES_DIR, filename)
                content_length: int = int(headers.get("content-length", "0"))

                # Read entire request body
                while len(body) < content_length:
                    body += client_socket.recv(1024)

                with open(filepath, "wb") as f:
                    f.write(body[:content_length])

                # Send 201 Created response
                response_headers = [
                    "HTTP/1.1 201 Created",
                ]
                if should_close:
                    response_headers.append("Connection: close")

                response = "\r\n".join(response_headers) + "\r\n\r\n"
                client_socket.sendall(response.encode())
                if maybe_close():
                    return
                continue

            # Handle GET /echo/{string} — return the echoed string
            elif method == "GET" and path.startswith("/echo/"):
                echoed_string: str = path[len("/echo/"):]
                accept_encoding: str = headers.get("accept-encoding", "")
                encodings: List[str] = [e.strip() for e in accept_encoding.split(",")]
                supports_gzip: bool = "gzip" in encodings

                body_bytes: bytes = echoed_string.encode()

                # If gzip is accepted, compress the body
                if supports_gzip:
                    buffer: io.BytesIO = io.BytesIO()
                    with gzip.GzipFile(fileobj=buffer, mode='wb') as gzip_file:
                        gzip_file.write(body_bytes)
                    compressed_body: bytes = buffer.getvalue()
                    content_length: int = len(compressed_body)

                    response_headers = [
                        "HTTP/1.1 200 OK",
                        "Content-Type: text/plain",
                        "Content-Encoding: gzip",
                        f"Content-Length: {content_length}"
                    ]
                    if should_close:
                        response_headers.append("Connection: close")

                    response = "\r\n".join(response_headers) + "\r\n\r\n"
                    client_socket.sendall(response.encode() + compressed_body)
                    if maybe_close():
                        return
                    continue

                # No gzip requested; send plain response
                else:
                    content_length: int = len(body_bytes)
                    response_headers = [
                        "HTTP/1.1 200 OK",
                        "Content-Type: text/plain",
                        f"Content-Length: {content_length}"
                    ]
                    if should_close:
                        response_headers.append("Connection: close")

                    response = "\r\n".join(response_headers) + "\r\n\r\n" + echoed_string
                    client_socket.sendall(response.encode())
                    if maybe_close():
                        return
                    continue

            # Handle GET /user-agent — return the User-Agent header value
            elif method == "GET" and path == "/user-agent":
                user_agent: str = headers.get("user-agent", "")
                content_length: int = len(user_agent)

                response_headers = [
                    "HTTP/1.1 200 OK",
                    "Content-Type: text/plain",
                    f"Content-Length: {content_length}"
                ]
                if should_close:
                    response_headers.append("Connection: close")

                response = "\r\n".join(response_headers) + "\r\n\r\n" + user_agent
                client_socket.sendall(response.encode())
                if maybe_close():
                    return
                continue

            # Handle GET /files/{filename} — read file content and return it
            elif method == "GET" and path.startswith("/files/"):
                filename: str = path[len("/files/"):]
                filepath: str = os.path.join(FILES_DIR, filename)

                if os.path.exists(filepath) and os.path.isfile(filepath):
                    with open(filepath, "rb") as f:
                        file_data: bytes = f.read()

                    content_length: int = len(file_data)
                    response_headers = [
                        "HTTP/1.1 200 OK",
                        "Content-Type: application/octet-stream",
                        f"Content-Length: {content_length}"
                    ]
                    if should_close:
                        response_headers.append("Connection: close")

                    header_block: str = "\r\n".join(response_headers) + "\r\n\r\n"
                    client_socket.sendall(header_block.encode() + file_data)
                else:
                    # File not found
                    response = "HTTP/1.1 404 Not Found\r\n"
                    if should_close:
                        response += "Connection: close\r\n"
                    response += "\r\n"
                    client_socket.sendall(response.encode())

                if maybe_close():
                    return
                continue

            # Handle GET / — return 200 OK with no body
            elif method == "GET" and path == "/":
                response_headers = ["HTTP/1.1 200 OK"]
                if should_close:
                    response_headers.append("Connection: close")

                response = "\r\n".join(response_headers) + "\r\n\r\n"
                client_socket.sendall(response.encode())
                if maybe_close():
                    return
                continue

            # Handle unknown routes — 404 Not Found
            else:
                response = "HTTP/1.1 404 Not Found\r\n"
                if should_close:
                    response += "Connection: close\r\n"
                response += "\r\n"
                client_socket.sendall(response.encode())
                if maybe_close():
                    return
                continue

    except Exception as e:
        print(f"Error: {e}")
    finally:
        # Ensure socket is closed in all cases
        client_socket.close()


def main() -> None:
    """The main function to set up and run the HTTP server.

    It ensures the necessary directory for file storage exists, binds the
    server to a specific port, and starts a new thread to handle each incoming
    client connection.
    """
    os.makedirs(FILES_DIR, exist_ok=True)  # Ensure tmp/ dir exists

    server_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server_socket.bind(("localhost", 4221))  # Bind to localhost:4221
    server_socket.listen(5)  # Allow up to 5 queued connections

    print("Listening on port 4221...")

    # Accept connections in a loop and handle them using threads
    while True:
        client_socket, _ = server_socket.accept()
        threading.Thread(target=handle_client, args=(client_socket,), daemon=True).start()


# Start the server
if __name__ == "__main__":
    main()
