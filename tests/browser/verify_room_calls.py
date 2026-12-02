"""Verify the real room page and WebRTC with Chrome's synthetic microphone and camera."""

from __future__ import annotations

import os
import sys
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from zeroconnect.guest.server import GuestServer


def main() -> None:
    server = GuestServer()
    server.start(os.getenv("ZEROCONNECT_TEST_GUEST_HOST", "127.0.0.1"), 0, "Host", 8 * 1024 * 1024)
    session = server.session
    assert session is not None
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(
                channel="chrome", headless=True,
                args=["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream"],
            )
            contexts = [
                browser.new_context(ignore_https_errors=True, viewport={"width": width, "height": height})
                for width, height in ((1280, 900), (390, 844))
            ]
            for context in contexts:
                context.route("**/*", lambda route: route.continue_() if route.request.url.startswith(server.url + "/") else route.abort())
            host, guest = [context.new_page() for context in contexts]
            errors = []
            for page in (host, guest):
                page.on("pageerror", lambda error: errors.append(str(error)))
            host.goto(f"{server.url}/#host={session.browser_host_token}&view=calls")
            guest.goto(server.url)
            guest.get_by_label("Display name").fill("Classmate")
            guest.get_by_label("Invite code").fill(session.invite)
            guest.get_by_role("button", name="Request to join").click()
            expect(guest.get_by_role("heading", name="Waiting for approval")).to_be_visible(timeout=8000)
            session.approve(True)
            expect(guest.get_by_role("heading", name="Conversation")).to_be_visible(timeout=10000)
            assert host.evaluate("window.isSecureContext") and guest.evaluate("window.isSecureContext")
            expect(host.get_by_role("heading", name="Voice & video")).to_be_visible()
            for mode in ("Voice", "Video"):
                guest.get_by_role("button", name="Chat", exact=True).click()
                host.get_by_role("button", name=f"{mode} call", exact=True).click(timeout=15000)
                expect(guest.get_by_role("button", name="Accept call", exact=True)).to_be_visible(timeout=10000)
                capture_dir = os.environ.get("ZEROCONNECT_TEST_GUEST_SCREENSHOTS")
                if mode == "Video" and capture_dir:
                    guest.screenshot(path=Path(capture_dir) / "room-incoming.png", full_page=True)
                assert guest.evaluate("!document.querySelector('video').srcObject")
                guest.get_by_role("button", name="Accept call", exact=True).click()
                expect(host.get_by_text(f"{mode} call with Classmate", exact=True)).to_be_visible(timeout=25000)
                expect(guest.get_by_text(f"{mode} call with Host", exact=True)).to_be_visible(timeout=25000)
                host.wait_for_function("() => document.querySelector('audio').srcObject?.getAudioTracks().length === 1")
                if mode == "Video":
                    host.wait_for_function("() => document.querySelector('video[aria-label=\"Remote camera\"]').videoWidth > 0")
                    if capture_dir:
                        host.screenshot(path=Path(capture_dir) / "room-video.png")
                host.get_by_role("button", name="Mute microphone").click()
                expect(host.get_by_role("button", name="Unmute microphone")).to_be_visible()
                guest.get_by_role("button", name="End call", exact=True).click()
                expect(host.get_by_text("Call ended.", exact=True)).to_be_visible(timeout=10000)
                assert host.evaluate("[...document.querySelectorAll('video,audio')].every(el => el.srcObject === null)")
                print(f"{mode}: connected, remote tracks received, mute and teardown verified.")
            assert not errors, errors
            browser.close()
    finally:
        server.stop()


if __name__ == "__main__":
    main()
