import unittest
import socket
import threading
import time
import os
import shutil
import logging
from server import HTTPServer  # Assuming server.py is in the same directory as this file

class TestHTTPServer(unittest.TestCase):
    """
    Automated tests for the HTTP server using Python's unittest framework.
    This version includes a test to verify path traversal protection.
    """
    
    SERVER_HOST = "localhost"
    SERVER_PORT = 4221
    FILES_DIR = "./test-files"
    
    @classmethod
    def setUpClass(cls):
        """
        This method runs once before all tests. It starts the server in a separate thread.
        """
        print("\nStarting HTTP server for testing...")
        
        # Ensure a clean directory for testing file I/O
        if os.path.exists(cls.FILES_DIR):
            shutil.rmtree(cls.FILES_DIR)
        os.makedirs(cls.FILES_DIR)
        
        cls.server = HTTPServer(cls.SERVER_HOST, cls.SERVER_PORT, cls.FILES_DIR)
        cls.server_thread = threading.Thread(target=cls.server.run, daemon=True)
        cls.server_thread.start()
        
        # Give the server a moment to start up
        time.sleep(0.1)
        
    @classmethod
    def tearDownClass(cls):
        """
        This method runs once after all tests are finished. It safely shuts down the server.
        """
        print("Stopping HTTP server...")
        cls.server.server_socket.close()
        cls.server_thread.join(timeout=1)
        
        # Clean up the test directory
        if os.path.exists(cls.FILES_DIR):
            shutil.rmtree(cls.FILES_DIR)

    def _send_request(self, request_data: str) -> bytes:
        """
        Helper method to send a request and receive a full response from the server.
        """
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            try:
                sock.connect((self.SERVER_HOST, self.SERVER_PORT))
                sock.sendall(request_data.encode())
                
                response = b""
                # Read until the connection is closed
                while True:
                    chunk = sock.recv(1024)
                    if not chunk:
                        break
                    response += chunk
                return response
            except ConnectionRefusedError:
                self.fail("Connection refused. The server might not be running.")
        return b""

    def test_01_get_root_not_found(self):
        """Test GET request to the root path without an index.html file."""
        print("Running test_01_get_root_not_found...")
        request = "GET / HTTP/1.1\r\nHost: localhost:4221\r\n\r\n"
        response = self._send_request(request)
        
        # The expected response is a 404 Not Found since no index.html exists
        self.assertTrue(response.startswith(b"HTTP/1.1 404 Not Found"),
                        f"Expected 404 Not Found, got: {response[:30]}")

    def test_02_get_echo(self):
        """Test GET request to the /echo/ path."""
        print("Running test_02_get_echo...")
        request = "GET /echo/hello-world HTTP/1.1\r\nHost: localhost:4221\r\n\r\n"
        response = self._send_request(request)
        
        # We expect a 200 OK response with the body "hello-world"
        self.assertTrue(response.startswith(b"HTTP/1.1 200 OK"),
                        f"Expected 200 OK, got: {response[:30]}")
        self.assertIn(b"Content-Length: 11", response)
        self.assertTrue(response.endswith(b"hello-world"),
                        f"Expected body 'hello-world', got: {response[-20:]}")

    def test_03_get_user_agent(self):
        """Test GET request to the /user-agent path."""
        print("Running test_03_get_user_agent...")
        user_agent_header = "User-Agent: test-runner\r\n"
        request = f"GET /user-agent HTTP/1.1\r\nHost: localhost:4221\r\n{user_agent_header}\r\n"
        response = self._send_request(request)

        # The server should echo back the user-agent header value
        self.assertTrue(response.startswith(b"HTTP/1.1 200 OK"),
                        f"Expected 200 OK, got: {response[:30]}")
        self.assertIn(b"Content-Length: 13", response)
        self.assertTrue(response.endswith(b"test-runner"),
                        f"Expected body 'test-runner', got: {response[-20:]}")

    def test_04_post_and_get_file(self):
        """Test POST request to create a file and a subsequent GET to retrieve it."""
        print("Running test_04_post_and_get_file...")
        
        # --- POST request to create a file ---
        file_content = "This is a test file for the server."
        post_request = (
            f"POST /files/testfile.txt HTTP/1.1\r\n"
            f"Host: localhost:4221\r\n"
            f"Content-Type: text/plain\r\n"
            f"Content-Length: {len(file_content)}\r\n"
            f"\r\n"
            f"{file_content}"
        )
        post_response = self._send_request(post_request)
        
        # Verify the POST request returns 201 Created
        self.assertTrue(post_response.startswith(b"HTTP/1.1 201 Created"),
                        f"Expected 201 Created, got: {post_response[:30]}")
        
        # --- GET request to retrieve the created file ---
        get_request = "GET /files/testfile.txt HTTP/1.1\r\nHost: localhost:4221\r\n\r\n"
        get_response = self._send_request(get_request)
        
        # Verify the GET request returns 200 OK and the correct file content
        self.assertTrue(get_response.startswith(b"HTTP/1.1 200 OK"),
                        f"Expected 200 OK, got: {get_response[:30]}")
        self.assertIn(f"Content-Length: {len(file_content)}".encode(), get_response)
        self.assertTrue(get_response.endswith(file_content.encode()),
                        f"Expected file content, got: {get_response[-30:]}")
    
    def test_05_get_file_not_found_logs_warning(self):
        """
        Test that a GET request for a non-existent file results in a 404 response
        AND a 'File not found' warning log.
        """
        print("Running test_05_get_file_not_found_logs_warning...")
        
        non_existent_file = "/files/nonexistent.txt"
        request = f"GET {non_existent_file} HTTP/1.1\r\nHost: localhost:4221\r\n\r\n"
        
        # Use a context manager to capture log output.
        with self.assertLogs('root', level='WARNING') as cm:
            response = self._send_request(request)

        # 1. Verify the HTTP response is a 404 Not Found.
        self.assertTrue(response.startswith(b"HTTP/1.1 404 Not Found"),
                        f"Expected 404 Not Found, got: {response[:30]}")
        
        # 2. Verify that the correct log message was captured.
        expected_log_message = f"File not found: {os.path.join(self.FILES_DIR, 'nonexistent.txt')}"
        self.assertIn(expected_log_message, cm.output[0],
                      f"Expected log '{expected_log_message}' not found in logs: {cm.output}")

    def test_06_get_path_traversal_forbidden(self):
        """
        Test that a GET request with path traversal results in a 403 Forbidden
        response and a logged warning.
        """
        print("Running test_06_get_path_traversal_forbidden...")

        malicious_path = "/files/../server.py"
        request = f"GET {malicious_path} HTTP/1.1\r\nHost: localhost:4221\r\n\r\n"
        
        # Use a context manager to capture log output.
        with self.assertLogs('root', level='WARNING') as cm:
            response = self._send_request(request)

        # 1. Verify the HTTP response is a 403 Forbidden.
        self.assertTrue(response.startswith(b"HTTP/1.1 403 Forbidden"),
                        f"Expected 403 Forbidden, got: {response[:30]}")
        
        # 2. Verify that the correct log message was captured.
        expected_log_message = f"Attempted path traversal detected: {malicious_path}"
        self.assertIn(expected_log_message, cm.output[0],
                      f"Expected log '{expected_log_message}' not found in logs: {cm.output}")


if __name__ == "__main__":
    unittest.main()
