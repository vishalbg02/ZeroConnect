"""Verify the offline host dashboard, including old bookmarks and narrow viewports."""

from contextlib import ExitStack
import os
from pathlib import Path
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

from verify_guest import free_ports, wait_for_server


ROOT = Path(__file__).resolve().parents[2]
PAGES = {"": "Shared Workspace", "overview": "Overview", "analytics": "Analytics",
         "settings": "Settings", "diagnostics": "Diagnostics"}


def verify() -> None:
    with ExitStack() as stack:
        profile = Path(stack.enter_context(TemporaryDirectory(prefix="zc-browser-host-")))
        web_port, _, _ = free_ports()
        # A host-only installation must start when both of the former native
        # transport ports are unavailable. Leave the reservations open for this run.
        tcp = stack.enter_context(socket.socket())
        udp = stack.enter_context(socket.socket(socket.AF_INET, socket.SOCK_DGRAM))
        tcp.bind(("127.0.0.1", 0))
        tcp.listen(1)
        udp.bind(("127.0.0.1", 0))
        env = dict(os.environ, ZEROCONNECT_APP_DIR=str(profile),
                   ZEROCONNECT_DATA_DIR=str(profile / "data"),
                   ZEROCONNECT_DB_PATH=str(profile / "host.sqlite3"),
                   ZEROCONNECT_DOWNLOAD_DIR=str(profile / "downloads"),
                   ZEROCONNECT_DISPLAY_NAME="Study group", ZEROCONNECT_HOST="127.0.0.1",
                   ZEROCONNECT_TCP_PORT=str(tcp.getsockname()[1]),
                   ZEROCONNECT_DISCOVERY_PORT=str(udp.getsockname()[1]))
        process = stack.enter_context(subprocess.Popen(
            [sys.executable, "-m", "streamlit", "run", "app.py", "--server.headless", "true",
             "--server.address", "127.0.0.1", "--server.port", str(web_port)],
            env=env, cwd=ROOT, stdout=subprocess.DEVNULL,
        ))
        stack.callback(process.terminate)
        wait_for_server(web_port)

        browser = stack.enter_context(sync_playwright()).chromium.launch(channel="chrome")
        stack.callback(browser.close)
        origin = f"http://127.0.0.1:{web_port}/"
        page = browser.new_page(viewport={"width": 1440, "height": 960})
        page.route("**/*", lambda request: request.continue_()
                   if request.request.url.startswith(origin) else request.abort())
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))

        def open_page(path: str, title: str) -> None:
            page.goto(origin + path)
            expect(page.get_by_role("heading", level=1, name=title, exact=True)).to_be_visible(timeout=15000)
            expect(page.get_by_test_id("stException")).to_have_count(0)

        open_page("guest", "Shared Workspace")
        expect(page.get_by_role("button", name="Start workspace")).to_be_visible()
        sidebar = page.get_by_test_id("stSidebar")
        for item in PAGES.values():
            expect(sidebar.get_by_role("link", name=item, exact=True)).to_have_count(1)
        for retired in ("Peers", "File Transfers", "Messages", "Guest Session"):
            expect(sidebar.get_by_role("link", name=retired, exact=True)).to_have_count(0)
        sidebar.get_by_role("link", name="Settings", exact=True).click()
        size = page.get_by_label("File size limit (MiB)", exact=True)
        size.fill("48")
        page.get_by_role("button", name="Save settings", exact=True).click()
        expect(page.get_by_text("Settings saved. They apply the next time you start a workspace.", exact=True)).to_be_visible(timeout=10000)
        open_page("settings", "Settings")
        expect(size).to_have_value("48")

        for width in (1440, 1024, 768, 390):
            page.set_viewport_size({"width": width, "height": 900})
            for path, title in PAGES.items():
                open_page(path, title)
                if path == "":
                    expect(page.get_by_role("button", name="Start workspace")).to_be_visible()
                assert page.get_by_test_id("stMain").evaluate(
                    "element => element.scrollWidth <= element.clientWidth + 1"
                ), (width, path)
                if "--capture" in sys.argv and width == 1440:
                    name = path or "entry"
                    page.screenshot(path=ROOT / "screenshots" / f"workspace-{name}.png",
                                    animations="disabled")
            print(f"Verified {len(PAGES)} offline host screens at {width}px.", flush=True)
        assert not errors, errors
        print("Verified legacy workspace bookmark, single-host navigation, saved settings, and occupied native ports.")


if __name__ == "__main__":
    verify()
