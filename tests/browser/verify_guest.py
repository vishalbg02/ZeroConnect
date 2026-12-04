"""Verify browser-only guest mode against an isolated Streamlit process.

Run with the repository virtual environment and the Playwright Chrome backend.
"""

from __future__ import annotations

from collections.abc import Callable
import hashlib
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from zipfile import ZipFile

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


def open_guest(page, invite: str) -> None:
    try:
        page.goto(invite)
    except Error as error:
        if "ERR_CERT_AUTHORITY_INVALID" not in str(error):
            raise
        # The harness started this isolated listener itself.
        page.get_by_role("button", name="Advanced").click()
        page.locator("#proceed-link").click()
    expect(page.get_by_role("heading", name="Join the workspace")).to_be_visible()


def join_guest(page, host, name: str) -> None:
    page.get_by_label("Display name").fill(name)
    page.get_by_role("button", name="Request to join").click()
    expect(page.get_by_role("heading", name="Waiting for approval")).to_be_visible()
    expect(page.get_by_role("textbox", name="Message")).not_to_be_visible()
    host.get_by_role("button", name="Approve guest").click(timeout=10000)
    expect(page.get_by_role("textbox", name="Message")).to_be_visible(timeout=10000)


def start_room(host, guest_address: str, port: int) -> None:
    options = host.get_by_test_id("stExpander").filter(has_text="Network options")
    port_input = options.get_by_role("spinbutton", name="Workspace HTTPS port")
    if not port_input.is_visible():
        options.get_by_text("Network options", exact=True).click()
    options.get_by_role("textbox", name="This computer’s LAN IPv4 address").fill(guest_address)
    port_input.fill(str(port))
    host.get_by_role("button", name="Start workspace").click()
    host.get_by_role("tab", name="People & invite", exact=True).click()
    expect(host.get_by_text("Invite people", exact=True)).to_be_visible()


def create_invite(host, label: str) -> str:
    host.get_by_role("textbox", name="Custom code prefix (optional)").fill(label)
    host.get_by_role("button", name="Create invite", exact=True).click()
    first = host.get_by_test_id("stCode").locator("code").first
    expect(first).to_contain_text(f"#invite={label.upper()}-")
    return first.inner_text().strip()


def verify(web_port: int, guest_port: int, restart_host: Callable[[], None]) -> None:
    guest_host = os.environ.get("ZEROCONNECT_TEST_GUEST_HOST", "127.0.0.1")
    guest_address = f"https://{guest_host}:{guest_port}/"
    _, _, move_port = free_ports()
    move_address = f"https://127.0.0.1:{move_port}/"
    capture_dir = os.environ.get("ZEROCONNECT_TEST_GUEST_SCREENSHOTS")
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chrome", headless=True)
        try:
            host_context = browser.new_context(viewport={"width": 1280, "height": 900})
            guest_context = browser.new_context(viewport={"width": 390, "height": 844})
            def local_only(route):
                if route.request.url.startswith((f"http://127.0.0.1:{web_port}/", guest_address, move_address)):
                    route.continue_()
                else:
                    route.abort()

            for context in (host_context, guest_context):
                context.route("**/*", local_only)
            host, guest = host_context.new_page(), guest_context.new_page()
            errors = []
            for page in (host, guest):
                page.on("pageerror", lambda error: errors.append(str(error)))

            host_url = f"http://127.0.0.1:{web_port}/guest"
            host.goto(host_url)
            start_room(host, guest_host, guest_port)
            call_link = host.get_by_role("link", name="Open voice & video")
            expect(call_link).to_be_visible()
            assert call_link.get_attribute("href").endswith("&view=calls")
            if guest_host != "127.0.0.1":
                expect(host.get_by_text(f"Workspace address · {guest_address.rstrip('/')}", exact=True)).to_be_visible()
            # A host self-test must never be mistaken for a second device.
            help_panel = host.get_by_test_id("stExpander").filter(has_text="Friend can’t open the link?")
            help_panel.get_by_text("Friend can’t open the link?", exact=True).click()
            if guest_host != "127.0.0.1":
                windows_check = help_panel.get_by_test_id("stExpander").filter(has_text="Windows connection check")
                windows_check.get_by_text("Windows connection check", exact=True).click()
                expect(windows_check.locator("code")).to_have_text(
                    f'curl.exe --noproxy "*" --connect-timeout 5 --max-time 8 -o NUL -v {guest_address}'
                )
            help_panel.get_by_role("button", name="Create connection test link").click()
            check_code = help_panel.get_by_test_id("stCode").locator("code").first
            expect(check_code).to_contain_text(guest_address + "connection-check/")
            diagnostic_context = browser.new_context(ignore_https_errors=True)
            diagnostic_context.route("**/*", local_only)
            diagnostic = diagnostic_context.new_page()
            diagnostic.goto(check_code.inner_text().strip())
            diagnostic.get_by_role("button", name="Confirm connection").click()
            expect(diagnostic.get_by_role("heading", name="Opened on the host")).to_be_visible()
            expect(help_panel.get_by_text("This computer confirmed the link.", exact=False)).to_be_visible(timeout=15000)
            report = help_panel.get_by_test_id("stExpander").filter(has_text="Details for campus IT")
            report.get_by_text("Details for campus IT", exact=True).click()
            report_code = report.locator("code")
            expect(report_code).to_contain_text(f"Destination: {guest_host} TCP {guest_port} (HTTPS)")
            expect(report_code).to_contain_text("TCP accepted from another address: None observed")
            expect(report_code).to_contain_text("Test link confirmed by another address: No")
            assert "connection-check/" not in report_code.inner_text()
            diagnostic_context.close()
            help_panel.get_by_text("Friend can’t open the link?", exact=True).click()
            invite_link = create_invite(host, "study-group")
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

            open_guest(guest, invite_link)
            expect(guest.get_by_label("Invite code")).to_have_value(code)
            assert "#" not in guest.url
            guest.reload()
            expect(guest.get_by_label("Invite code")).to_have_value(code)
            if capture_dir:
                guest.screenshot(path=Path(capture_dir) / "guest-join.png")
            join_guest(guest, host, "Guest Browser")

            sender_context = browser.new_context()
            sender_context.route("**/*", local_only)
            sender = sender_context.new_page()
            sender.on("pageerror", lambda error: errors.append(str(error)))
            open_guest(sender, create_invite(host, "second-guest"))
            join_guest(sender, host, "Study Partner")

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

            sender.get_by_role("button", name="Notes & tasks", exact=True).click()
            sender.get_by_text("Add a note or task", exact=True).click()
            sender.get_by_label("Type").select_option("task")
            sender.get_by_label("Title").fill("Review the outline")
            sender.get_by_label("Details").fill("Confirm the methodology section.")
            sender.get_by_label("Assign to").select_option(label="Guest Browser")
            sender.get_by_label("Due date (optional)").fill("2027-01-08")
            sender.get_by_role("button", name="Add to room").click()

            sender.get_by_role("button", name="Files", exact=True).click()
            sender.get_by_label("Choose a file").set_input_files({
                "name": "peer-feedback.txt", "mimeType": "text/plain", "buffer": b"Selected guest only.",
            })
            sender.get_by_label("Send to").select_option("private")
            sender.get_by_role("checkbox", name="Guest Browser").check()
            sender.get_by_role("button", name="Offer file", exact=True).click()
            expect(sender.get_by_text("peer-feedback.txt", exact=True)).to_be_visible()
            guest.get_by_role("button", name=re.compile(r"^Inbox")).click()
            expect(guest.get_by_role("button", name="Review file · peer-feedback.txt")).to_be_visible(timeout=10000)
            expect(guest.get_by_role("button", name="Open task · Review the outline")).to_be_visible()
            if capture_dir:
                guest.screenshot(path=Path(capture_dir) / "guest-inbox.png", full_page=True)
            expect(host_files.get_by_text("peer-feedback.txt", exact=True)).to_have_count(0)
            guest.get_by_role("button", name="Open task · Review the outline").click()
            expect(guest.get_by_text(re.compile(r"Due 2027-01-08"))).to_be_visible()
            guest.get_by_role("button", name="Mark done", exact=True).click()
            guest.get_by_role("button", name=re.compile(r"^Inbox")).click()
            guest.get_by_role("button", name="Review file · peer-feedback.txt").click()
            guest.get_by_role("button", name="Accept", exact=True).click()
            private_file = guest.locator("#files li").filter(has_text="peer-feedback.txt")
            with guest.expect_download() as result:
                private_file.get_by_role("button", name="Download", exact=True).click()
            assert result.value.path().read_bytes() == b"Selected guest only."

            host.get_by_role("tab", name="Room analytics", exact=True).click()
            expect(host.get_by_text("Room activity", exact=True)).to_be_visible()
            expect(host.get_by_test_id("stPlotlyChart")).to_be_visible()
            expect(host.get_by_text("Calls connected", exact=True)).to_be_visible()
            if capture_dir:
                host.screenshot(path=Path(capture_dir) / "host-room-analytics.png")

            host.get_by_role("tab", name="People & invite", exact=True).click()
            host.get_by_text("Save or export", exact=True).click()
            host.get_by_role("textbox", name="Saved room name").fill("Research group")
            host.get_by_text("Keep recent chat in saved room", exact=True).click()
            expect(host.get_by_role("checkbox", name="Keep recent chat in saved room")).to_be_checked()
            host.get_by_role("button", name="Save room snapshot").click()
            expect(host.get_by_text("Saved Research group", exact=False)).to_be_visible()
            host.get_by_role("button", name="Prepare study pack", exact=True).click()
            with host.expect_download() as result:
                host.get_by_role("button", name="Download study pack").click()
            with ZipFile(result.value.path()) as bundle:
                summary = bundle.read("index.html")
                assert b"2027-01-08" in summary and b"peer-feedback.txt" not in summary

            host.get_by_role("button", name="End workspace", exact=True).click()
            host.get_by_role("button", name="Close workspace", exact=True).click()
            expect(host.get_by_role("button", name="Start workspace")).to_be_visible(timeout=10000)
            expect(guest.get_by_role("heading", name="Host unreachable")).to_be_visible(timeout=14000)
            restart_host()
            host.goto(host_url)
            host.get_by_role("combobox", name="Saved room (optional)").click()
            host.get_by_role("option", name="Research group", exact=True).click()
            if capture_dir:
                host.screenshot(path=Path(capture_dir) / "host-saved-rooms.png")
            start_room(host, guest_host, guest_port)
            fresh_link = host.get_by_test_id("stCode").locator("code").first.inner_text().strip()
            assert fresh_link != invite_link
            host.get_by_role("tab", name="Notes & tasks", exact=True).click()
            expect(host.get_by_text("Review the outline", exact=True)).to_be_visible()
            expect(host.get_by_text(re.compile(r"Completed · Guest Browser · Due 2027-01-08"))).to_be_visible()
            host.get_by_role("tab", name="Chat", exact=True).click()
            expect(host.get_by_text("Hello from the guest", exact=True)).to_be_visible()

            network = host.get_by_test_id("stExpander").filter(has_text="Use another network")
            network.get_by_text("Use another network", exact=True).click()
            network.get_by_role("textbox", name="Local IPv4 address").fill("127.0.0.1")
            network.get_by_role("spinbutton", name="Room HTTPS port").fill(str(move_port))
            network.get_by_role("button", name="Move workspace").click()
            expect(host.get_by_role("link", name="Open voice & video")).to_have_attribute(
                "href", re.compile("^" + re.escape(move_address))
            )
            host.get_by_role("tab", name="People & invite", exact=True).click()
            moved_link = create_invite(host, "after-move")
            assert moved_link.startswith(move_address + "#invite=")
            open_guest(guest, moved_link)
            join_guest(guest, host, "Returning participant")
            expect(guest.get_by_text("Hello from the guest", exact=True)).to_be_visible(timeout=10000)
            guest.get_by_role("button", name="Notes & tasks", exact=True).click()
            expect(guest.locator("#notes").get_by_text("Review the outline", exact=True)).to_be_visible()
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
            process = None

            def stop_process() -> None:
                if process is not None and process.poll() is None:
                    process.terminate()
                    try:
                        process.wait(timeout=10)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait()

            def restart() -> None:
                nonlocal process
                stop_process()
                process = subprocess.Popen(
                    [sys.executable, "-m", "streamlit", "run", "app.py", "--server.headless", "true",
                     "--server.port", str(web_port)], cwd=root, env=env, stdout=log, stderr=subprocess.STDOUT,
                )
                wait_for_server(web_port)

            try:
                restart()
                verify(web_port, guest_port, restart)
            except Exception:
                log.seek(0)
                print(log.read())
                raise
            finally:
                stop_process()
    print("Verified QR invites, approval, chat, public and private files, inbox, due dates, study pack, room analytics, saved room reopening, network migration, and mobile layout with external requests blocked.")


if __name__ == "__main__":
    main()
