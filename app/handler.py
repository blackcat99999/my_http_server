import socket
import os
import gzip
import io
import mimetypes
import logging
from typing import Dict, List, Any

class RequestHandler:
    """Handles all logic for a single client connection and HTTP request.

    This class encapsulates the request reading, parsing, and response
    generation logic, making the main server loop cleaner and more modular.
    """
    def __init__(self, client_socket: socket.socket, files_dir: str) -> None:
        """Initializes the handler with a client socket and the files directory."""
        self.client_socket = client_socket
        self.files_dir = files_dir

    def handle(self) -> None:
        """The main method to process the client's request.

        This method contains the core logic for reading the request, routing
        to the correct response function, and sending the final response back
        to the client.
        """
        try:
            while True:
                # Read until the full HTTP header is received.
                request = b""
                try:
                    while b"\r\n\r\n" not in request:
                        chunk = self.client_socket.recv(1024)
                        if not chunk:
                            return  # Client closed the connection.
                        request += chunk
                except socket.error as e:
                    logging.warning(f"Connection reset by peer during header read: {e}")
                    return

                # Split headers from the body.
                header_data, _, body = request.partition(b"\r\n\r\n")
                header_lines: List[str] = header_data.decode().splitlines()

                if not header_lines:
                    break

                # Parse the request line (e.g., GET /path HTTP/1.1).
                try:
                    request_line: str = header_lines[0]
                    method, path, _ = request_line.split()
                except ValueError:
                    logging.warning("Malformed request line received.")
                    self._send_response("HTTP/1.1 400 Bad Request", [])
                    break

                # Parse headers into a dictionary.
                headers: Dict[str, str] = {}
                for line in header_lines[1:]:
                    if ": " in line:
                        key, value = line.split(": ", 1)
                        headers[key.lower()] = value

                # Check for "Connection: close" header.
                should_close: bool = headers.get("connection", "").lower() == "close"

                # --- Routing Logic ---
                logging.info(f"Handling {method} request for path: {path}")

                # Handle POST /files/{filename} — save body content to file.
                if method == "POST" and path.startswith("/files/"):
                    filename = path[len("/files/"):]
                    filepath = os.path.join(self.files_dir, filename)

                    # CRITICAL SECURITY CHECK for path traversal
                    safe_filepath = os.path.abspath(filepath)
                    if not safe_filepath.startswith(os.path.abspath(self.files_dir)):
                        logging.warning(f"Attempted path traversal detected: {path}")
                        self._send_response("HTTP/1.1 403 Forbidden", [])
                    else:
                        content_length = int(headers.get("content-length", "0"))

                        # Read the rest of the request body.
                        try:
                            while len(body) < content_length:
                                body += self.client_socket.recv(1024)

                            with open(safe_filepath, "wb") as f:
                                f.write(body[:content_length])
                            
                            self._send_response("HTTP/1.1 201 Created", [])
                            logging.info(f"File '{filename}' created successfully.")
                        except (IOError, OSError) as e:
                            logging.error(f"Error writing file '{filename}': {e}")
                            self._send_response("HTTP/1.1 500 Internal Server Error", [])

                # Handle GET /echo/{string} — return the echoed string.
                elif method == "GET" and path.startswith("/echo/"):
                    echoed_string = path[len("/echo/"):]
                    accept_encoding = headers.get("accept-encoding", "")
                    supports_gzip = "gzip" in [e.strip() for e in accept_encoding.split(",")]
                    body_bytes = echoed_string.encode()

                    if supports_gzip:
                        buffer = io.BytesIO()
                        with gzip.GzipFile(fileobj=buffer, mode='wb') as gzip_file:
                            gzip_file.write(body_bytes)
                        compressed_body = buffer.getvalue()
                        self._send_response("HTTP/1.1 200 OK", [
                            "Content-Type: text/plain",
                            "Content-Encoding: gzip",
                            f"Content-Length: {len(compressed_body)}"
                        ], compressed_body)
                        logging.info(f"Echoing '{echoed_string}' with gzip compression.")
                    else:
                        self._send_response("HTTP/1.1 200 OK", [
                            "Content-Type: text/plain",
                            f"Content-Length: {len(body_bytes)}"
                        ], body_bytes)
                        logging.info(f"Echoing '{echoed_string}' without compression.")

                # Handle GET /user-agent — return the User-Agent header value.
                elif method == "GET" and path == "/user-agent":
                    user_agent = headers.get("user-agent", "")
                    self._send_response("HTTP/1.1 200 OK", [
                        "Content-Type: text/plain",
                        f"Content-Length: {len(user_agent)}"
                    ], user_agent.encode())
                    logging.info(f"Returning user-agent: '{user_agent}'")

                # Handle GET /files/{filename} — read file content and return it.
                elif method == "GET" and path.startswith("/files/"):
                    filename = path[len("/files/"):]
                    filepath = os.path.join(self.files_dir, filename)
                    
                    # CRITICAL SECURITY CHECK for path traversal
                    safe_filepath = os.path.abspath(filepath)
                    if not safe_filepath.startswith(os.path.abspath(self.files_dir)):
                        logging.warning(f"Attempted path traversal detected: {path}")
                        self._send_response("HTTP/1.1 403 Forbidden", [])
                    else:
                        self._serve_file(safe_filepath)

                # Handle GET / — serve index.html by default.
                elif method == "GET" and path == "/":
                    index_path = os.path.join(self.files_dir, "index.html")
                    # No need for a security check here since the path is hardcoded.
                    self._serve_file(index_path)

                # Handle GET for other paths (e.g., /styles.css, /scripts.js)
                elif method == "GET":
                    # Assume any other GET request is for a static file.
                    requested_path = os.path.join(self.files_dir, path.strip("/"))
                    
                    # CRITICAL SECURITY CHECK for path traversal
                    safe_path = os.path.abspath(requested_path)
                    if not safe_path.startswith(os.path.abspath(self.files_dir)):
                        logging.warning(f"Attempted path traversal detected: {path}")
                        self._send_response("HTTP/1.1 403 Forbidden", [])
                    else:
                        self._serve_file(safe_path)
                
                # Handle unknown routes — 404 Not Found.
                else:
                    self._send_response("HTTP/1.1 404 Not Found", [])
                    logging.warning(f"404 Not Found for path: {path}")

                if should_close:
                    break

        except socket.error as e:
            # Handle socket-level errors, like connection resets
            logging.error(f"Socket error during request handling: {e}")
        except Exception as e:
            # Catch-all for any unexpected errors
            logging.critical(f"An unhandled exception occurred: {e}", exc_info=True)
            self._send_response("HTTP/1.1 500 Internal Server Error", [])
        finally:
            # Ensure the socket is closed in all cases.
            self.client_socket.close()

    def _send_response(self, status_line: str, headers_list: List[str], body_data: bytes = b"") -> None:
        """Helper method to send a complete HTTP response."""
        response_header_block = "\r\n".join([status_line] + headers_list) + "\r\n\r\n"
        self.client_socket.sendall(response_header_block.encode() + body_data)

    def _serve_file(self, filepath: str) -> None:
        """Helper method to serve a static file."""
        try:
            with open(filepath, "rb") as f:
                file_data = f.read()

            content_type, _ = mimetypes.guess_type(filepath)
            if content_type is None:
                content_type = "application/octet-stream"

            self._send_response("HTTP/1.1 200 OK", [
                f"Content-Type: {content_type}",
                f"Content-Length: {len(file_data)}"
            ], file_data)
            logging.info(f"Serving file: {filepath}")
        except FileNotFoundError:
            logging.warning(f"File not found: {filepath}")
            self._send_response("HTTP/1.1 404 Not Found", [])
        except IOError as e:
            logging.error(f"IOError reading file {filepath}: {e}")
            self._send_response("HTTP/1.1 500 Internal Server Error", [])
