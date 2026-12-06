import argparse
import threading
import webbrowser

from werkzeug.serving import make_server

from saldo import create_app

HOST = "127.0.0.1"


def main():
    parser = argparse.ArgumentParser(description="Сальдо — локальный запуск")
    parser.add_argument("--port", type=int, default=5000)
    parser.add_argument("--open", action="store_true", help="Открыть страницу в браузере")
    options = parser.parse_args()
    with make_server(HOST, options.port, create_app(), threaded=True) as server:
        address = f"http://{HOST}:{server.server_port}/"
        print(f"Сальдо: {address}  ·  Для остановки нажмите Ctrl+C.", flush=True)
        if options.open:
            threading.Thread(target=webbrowser.open, args=(address,), daemon=True).start()
        server.serve_forever()


if __name__ == "__main__":
    main()
