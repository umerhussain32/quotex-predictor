"""
QuotexPredictor - one-file launcher (this is what the .exe is built from).

Double-click the .exe, choose 1 or 2, and your browser opens the tool.
Keep the black window open while you use the tool; close it to stop.
"""

import threading
import time
import webbrowser


def open_browser_later(url):
    def go():
        time.sleep(1.5)
        webbrowser.open(url)
    threading.Thread(target=go, daemon=True).start()


def main():
    print("=" * 55)
    print("        Quotex UP / DOWN Signal Tool")
    print("=" * 55)
    print("  1 = Signal site from real market data")
    print("  2 = LIVE screen reader (watches your Quotex chart)")
    print("  3 = TRUE-FEED predictor (Playwright opens Quotex and")
    print("      reads its real data feed - the strongest version)")
    print()
    choice = input("Type 1, 2 or 3 and press Enter: ").strip()
    if choice == "3":
        import qx_predictor
        qx_predictor.main()
        return
    if choice == "2":
        import live_app
        print("\nOpening the LIVE screen tool in your browser...")
        print("Keep this window open. Close it to stop the tool.")
        open_browser_later(f"http://localhost:{live_app.PORT}")
        live_app.main()
    else:
        import app
        print("\nOpening the signal site in your browser...")
        print("Keep this window open. Close it to stop the tool.")
        open_browser_later(f"http://localhost:{app.PORT}")
        app.main()


if __name__ == "__main__":
    main()
