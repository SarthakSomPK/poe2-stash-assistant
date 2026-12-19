"""Cross-platform launcher: starts the local server and opens the browser.

Usage:  python run.py [--host 127.0.0.1] [--port 5151] [--no-browser] [--debug]
Also the PyInstaller entry point (see build.py).
"""
import argparse
import os
import threading
import webbrowser


def main() -> None:
    parser = argparse.ArgumentParser(description="PoE2 Stash Assistant")
    parser.add_argument("--host", default=os.environ.get("POE2_ASSISTANT_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("POE2_ASSISTANT_PORT", 5151)))
    parser.add_argument("--no-browser", action="store_true", help="don't open a browser tab")
    parser.add_argument("--debug", action="store_true", help="Flask debug/reloader (source runs only)")
    args = parser.parse_args()

    from app.main import app

    url = f"http://{args.host}:{args.port}"
    print(f"PoE2 Stash Assistant running at {url}  (Ctrl+C to quit)")
    if not args.no_browser and not args.debug:
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    app.run(host=args.host, port=args.port, debug=args.debug, use_reloader=args.debug)


if __name__ == "__main__":
    main()
