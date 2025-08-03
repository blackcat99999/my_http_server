import socket

def main():
    server_socket = socket.create_server(("localhost", 4221), reuse_port=True)
    while True:
        client_socket, _ = server_socket.accept()
        request = client_socket.recv(1024).decode()
        
        # Parse the request line (first line)
        request_line = request.splitlines()[0]  # e.g., "GET / HTTP/1.1"
        method, path, _ = request_line.split()

        if method == "GET" and path == "/":
            response = "HTTP/1.1 200 OK\r\n\r\n"
        else:
            response = "HTTP/1.1 404 Not Found\r\n\r\n"
        
        client_socket.send(response.encode())
        client_socket.close()

if __name__ == "__main__":
    main()



