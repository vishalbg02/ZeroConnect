"""Verify browser-only guest mode against an isolated Streamlit process.

Run with the repository virtual environment and the Playwright Chrome backend.
"""

from __future__ import annotations

import hashlib
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import Error, expect, sync_playwright


def free_ports() -> tuple[int, int, int]:
    with socket.socket() as browser, socket.socket() as peer, socket.socket() as guest:
        for listener in (browser, peer, guest):
            listener.bind(("127.0.0.1", 0))
        return tuple(listener.getsockname()[1] for listener in (browser, peer, guest))


def wait_for_server(port: int) -> None:
    for _ in range(100):
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/_stcore/health", timeout=0.2):
                return
        except OSError:
            time.sleep(0.1)
    raise RuntimeError("Streamlit failed to start")


def verify(web_port: int, guest_port: int) -> None:
    guest_host = os.environ.get("ZEROCONNECT_TEST_GUEST_HOST", "127.0.0.1")
    guest_address = f"https://{guest_host}:{guest_port}/"
    capture_dir = os.environ.get("ZEROCONNECT_TEST_GUEST_SCREENSHOTS")
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chrome", headless=True)
        try:
            host_context = browser.new_context(viewport={"width": 1280, "height": 900})
            guest_context = browser.new_context(viewport={"width": 390, "height": 844})
            for context in (host_context, guest_context):
                def local_only(route):
                    if route.request.url.startswith((f"http://127.0.0.1:{web_port}/", guest_address)):
                        route.continue_()
                    else:
                        route.abort()

                context.route("**/*", local_only)
            host, guest = host_context.new_page(), guest_context.new_page()
            errors = []
            for page in (host, guest):
                page.on("pageerror", lambda error: errors.append(str(error)))

            host.goto(f"http://127.0.0.1:{web_port}/guest")
            host.get_by_role("textbox", name="This computer’s LAN IPv4 address").fill(guest_host)
            host.get_by_text("Network options", exact=True).click()
            host.get_by_role("spinbutton", name="Guest HTTPS port").fill(str(guest_port))
            host.get_by_role("button", name="Host a session").click()
            expect(host.get_by_text("Invite a guest", exact=True)).to_be_visible()
            call_link = host.get_by_role("link", name="Open voice & video")
            expect(call_link).to_be_visible()
            assert call_link.get_attribute("href").endswith("&view=calls")
            prefix = host.get_by_role("textbox", name="Custom code prefix (optional)")
            prefix.fill("study-group")
            host.get_by_role("button", name="Create invite", exact=True).click()
            code_blocks = host.get_by_test_id("stCode").locator("code")
            expect(code_blocks.first).to_contain_text("#invite=STUDY-GROUP-")
            invite_link = code_blocks.first.inner_text().strip()
            code = parse_qs(urlsplit(invite_link).fragment)["invite"][0]
            assert invite_link == f"{guest_address}#invite={code}"
            qr = host.get_by_test_id("stImage").locator("img")
            expect(qr).to_be_visible()
            if capture_dir:
                host.screenshot(path=Path(capture_dir) / "host-invite.png")
                if qr_capture := os.environ.get("ZEROCONNECT_TEST_QR_CAPTURE"):
                    qr.screenshot(path=qr_capture)
            manual = host.get_by_test_id("stExpander").filter(has_text="Join manually")
            manual.get_by_text("Join manually", exact=True).click()
            expect(manual.locator("code").last).to_have_text(code)

            try:
                guest.goto(invite_link)
            except Error as error:
                if "ERR_CERT_AUTHORITY_INVALID" not in str(error):
                    raise
                # The harness started this isolated listener itself.
                guest.get_by_role("button", name="Advanced").click()
                guest.locator("#proceed-link").click()
            expect(guest.get_by_role("heading", name="Join a guest session")).to_be_visible()
            expect(guest.get_by_label("Invite code")).to_have_value(code)
            assert "#" not in guest.url
            guest.reload()
            expect(guest.get_by_label("Invite code")).to_have_value(code)
            if capture_dir:
                guest.screenshot(path=Path(capture_dir) / "guest-join.png")
            guest.get_by_label("Display name").fill("Guest Browser")
            guest.get_by_role("button", name="Request to join").click()
            expect(guest.get_by_role("heading", name="Waiting for approval")).to_be_visible()
            expect(guest.get_by_role("textbox", name="Message")).not_to_be_visible()
            host.get_by_role("button", name="Approve guest").click(timeout=10000)

            host.get_by_role("tab", name="Chat", exact=True).click()
            host_chat = host.get_by_role("tabpanel", name="Chat", exact=True)
            guest.get_by_role("textbox", name="Message").fill("Hello from the guest")
            guest.get_by_role("button", name="Send", exact=True).click()
            expect(host_chat.get_by_text("Hello from the guest", exact=True)).to_be_visible(timeout=10000)
            host_chat.get_by_role("textbox", name="Message").fill("Hello from the host")
            host_chat.get_by_role("button", name="Send message", exact=True).click()
            expect(guest.get_by_text("Hello from the host", exact=True)).to_be_visible(timeout=10000)
            assert guest.evaluate("document.documentElement.scrollWidth <= innerWidth")
            expect(guest.get_by_role("button", name="Voice & video")).to_be_in_viewport()
            if capture_dir:
                guest.screenshot(path=Path(capture_dir) / "guest-workspace.png", full_page=True)

            host.get_by_role("tab", name="Notes & tasks", exact=True).click()
            host.get_by_role("textbox", name="Title", exact=True).fill("Room agenda")
            host.get_by_role("textbox", name="Details", exact=True).fill("Review the handout")
            host.get_by_role("button", name="Add to room", exact=True).click()
            guest.get_by_role("button", name="Notes & tasks", exact=True).click()
            expect(guest.locator("#notes").get_by_text("Room agenda", exact=True)).to_be_visible(timeout=10000)
            guest.get_by_role("navigation", name="Room sections").get_by_role("button", name="Search", exact=True).click()
            guest.get_by_label("Find messages, files, notes and tasks").fill("handout")
            guest.get_by_role("search").get_by_role("button", name="Search", exact=True).click()
            expect(guest.locator("#search-results").get_by_text("Room agenda", exact=True)).to_be_visible()
            guest.reload()
            expect(guest.get_by_text("Hello from the host", exact=True)).to_be_visible(timeout=10000)

            host.get_by_role("tab", name="Files", exact=True).click()
            host_files = host.get_by_role("tabpanel", name="Files", exact=True)
            guest.get_by_role("button", name="Files", exact=True).click()
            guest_payload = b"Guest file contents."
            guest.get_by_label("Choose a file").set_input_files({
                "name": "guest.txt", "mimeType": "text/plain", "buffer": guest_payload,
            })
            guest.get_by_role("button", name="Offer file", exact=True).click()
            expect(host_files.get_by_text("guest.txt", exact=True)).to_be_visible(timeout=10000)
            host_files.get_by_role("button", name="Accept", exact=True).click()
            with host.expect_download() as result:
                host_files.get_by_role("button", name="Download", exact=True).click()
            assert result.value.path().read_bytes() == guest_payload

            host_payload = b"Host file contents."
            host_files.locator('input[type="file"]').set_input_files({
                "name": "host.txt", "mimeType": "text/plain", "buffer": host_payload,
            })
            expect(host_files.get_by_test_id("stFileUploader").get_by_text("host.txt", exact=True)).to_be_visible()
            host_files.get_by_role("button", name="Offer file", exact=True).click()
            expect(host_files.locator("strong").get_by_text("host.txt", exact=True)).to_be_visible()
            expect(guest.get_by_text("host.txt", exact=True)).to_be_visible(timeout=10000)
            guest.get_by_role("button", name="Accept", exact=True).click()
            with guest.expect_download() as result:
                guest.get_by_role("button", name="Download", exact=True).click()
            assert hashlib.sha256(result.value.path().read_bytes()).digest() == hashlib.sha256(host_payload).digest()
            if capture_dir:
                guest.screenshot(path=Path(capture_dir) / "guest-files.png", full_page=True)

            host.get_by_role("button", name="End session", exact=True).click()
            host.get_by_role("button", name="End room now", exact=True).click()
            expect(host.get_by_role("button", name="Host a session")).to_be_visible(timeout=10000)
            expect(guest.get_by_role("heading", name="Host unreachable")).to_be_visible(timeout=14000)
            assert not errors, errors
        finally:
            browser.close()


def main() -> None:
    root = Path(__file__).resolve().parents[2]
    web_port, peer_port, guest_port = free_ports()
    with tempfile.TemporaryDirectory(prefix="zeroconnect-browser-guest-") as directory:
        profile = Path(directory)
        env = dict(os.environ, ZEROCONNECT_APP_DIR=str(profile), ZEROCONNECT_DATA_DIR=str(profile / "data"),
                   ZEROCONNECT_DB_PATH=str(profile / "data" / "guest-test.sqlite3"),
                   ZEROCONNECT_DOWNLOAD_DIR=str(profile / "downloads"), ZEROCONNECT_DISPLAY_NAME="Local Host",
                   ZEROCONNECT_HOST="127.0.0.1", ZEROCONNECT_TCP_PORT=str(peer_port),
                   ZEROCONNECT_DISCOVERY_ENABLED="false")
        with (profile / "app.log").open("w+") as log:
            process = subprocess.Popen(
                [sys.executable, "-m", "streamlit", "run", "app.py", "--server.headless", "true",
                 "--server.port", str(web_port)], cwd=root, env=env, stdout=log, stderr=subprocess.STDOUT,
            )
            try:
                wait_for_server(web_port)
                verify(web_port, guest_port)
            except Exception:
                log.seek(0)
                print(log.read())
                raise
            finally:
                process.terminate()
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
    print("Verified guest approval, two-way chat and files, notes, search, reload, mobile layout, and room shutdown with external requests blocked.")


if __name__ == "__main__":
    main()
