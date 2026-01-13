import socket
import threading
import os
import argparse
import logging
from handler import RequestHandler

class HTTPServer:
    """A simple, multi-threaded HTTP server.

    This class manages the server socket lifecycle, including binding
    to a port and accepting new connections. It uses a new thread and a
    RequestHandler instance for each client connection.
    """
    def __init__(self, host: str, port: int, files_dir: str) -> None:
        """Initializes the server with a host, port, and files directory."""
        self.host = host
        self.port = port
        self.files_dir = files_dir
        self.server_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.server_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)

    def run(self) -> None:
        """Starts the server and begins listening for client connections."""
        try:
            self.server_socket.bind((self.host, self.port))
            self.server_socket.listen(5)
            logging.info(f"Server listening on {self.host}:{self.port}...")
            logging.info(f"Serving files from directory: {self.files_dir}")
        except socket.error as e:
            logging.critical(f"Failed to bind server socket: {e}")
            return

        while True:
            try:
                client_socket, client_address = self.server_socket.accept()
                logging.info(f"Accepted connection from {client_address[0]}:{client_address[1]}")
                # Pass the files_dir to the RequestHandler instance.
                handler = RequestHandler(client_socket, self.files_dir)
                # Handle the request in a new thread.
                threading.Thread(target=handler.handle, daemon=True).start()
            except socket.error as e:
                logging.error(f"Error accepting connection: {e}")
                continue


def main() -> None:
    """Main function to create and run the HTTP server."""
    # Use argparse to handle command-line arguments.
    parser = argparse.ArgumentParser(description="A simple multi-threaded HTTP server.")
    parser.add_argument("--host", type=str, default="localhost", help="The host to bind to.")
    parser.add_argument("--port", type=int, default=4221, help="The port to listen on.")
    parser.add_argument("--dir", type=str, default="./tmp", help="The directory for file I/O.")
    parser.add_argument("--log-level", type=str, default="INFO", 
                        choices=["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"],
                        help="The logging level.")
    args = parser.parse_args()

    # Configure logging based on the command-line argument.
    numeric_level = getattr(logging, args.log_level.upper(), None)
    if not isinstance(numeric_level, int):
        raise ValueError(f"Invalid log level: {args.log-level}")
    
    logging.basicConfig(level=numeric_level,
                        format='%(asctime)s - %(levelname)s - %(message)s')

    # Ensure the directory exists before starting the server.
    if not os.path.exists(args.dir):
        os.makedirs(args.dir)

    # Pass the command-line arguments to the HTTPServer instance.
    server = HTTPServer(args.host, args.port, args.dir)
    server.run()


if __name__ == "__main__":
    main()
