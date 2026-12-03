"""Verify the room's device setup, one-to-one and group WebRTC flows in Chrome."""

from __future__ import annotations

import os
import sys
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from zeroconnect.guest.server import GuestServer


def expect_presented_frame(page, *, sharing: bool) -> None:
    page.wait_for_function("""sharing => {
        const video = document.querySelector('[aria-label="Remote camera"]');
        if (!video.videoWidth || video.readyState < 2) return false;
        const canvas = document.createElement('canvas');
        canvas.width = canvas.height = 1;
        const ctx = canvas.getContext('2d');
        ctx.drawImage(video, 24, 18, 1, 1, 0, 0, 1, 1);
        const [r, g, b] = ctx.getImageData(0, 0, 1, 1).data;
        const matchesTestCanvas = Math.abs(r - 16) < 12 && Math.abs(g - 30) < 12 && Math.abs(b - 51) < 12;
        return matchesTestCanvas === sharing;
    }""", arg=sharing)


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
                for width, height in ((1280, 900), (390, 844), (900, 810))
            ]
            for context in contexts:
                context.route("**/*", lambda route: route.continue_() if route.request.url.startswith(server.url + "/") else route.abort())
            host, guest, second = [context.new_page() for context in contexts]
            errors = []
            for page in (host, guest, second):
                page.on("pageerror", lambda error: errors.append(str(error)))
            # Keep the actual WebRTC sender, receiver, codec and ICE flow. Supply
            # a canvas track in place of the operating system's capture picker.
            display_capture = """(() => {
                navigator.mediaDevices.getDisplayMedia = async () => {
                    const source = document.createElement('canvas');
                    source.width = 640;
                    source.height = 360;
                    const ctx = source.getContext('2d');
                    ctx.fillStyle = '#101e33';
                    ctx.fillRect(0, 0, source.width, source.height);
                    ctx.fillStyle = '#7ef6d0';
                    ctx.font = '48px system-ui';
                    ctx.fillText('Project demo', 52, 175);
                    ctx.font = '20px system-ui';
                    ctx.fillStyle = 'white';
                    ctx.fillText('Screen-sharing test surface', 53, 225);
                    const stream = source.captureStream(0);
                    const track = stream.getVideoTracks()[0];
                    const timer = setInterval(() => {
                        if (track.readyState !== 'live') clearInterval(timer);
                        else track.requestFrame();
                    }, 50);
                    return stream;
                };
            })()"""
            host.add_init_script(display_capture)
            guest.add_init_script(display_capture)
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
            capture_dir = os.environ.get("ZEROCONNECT_TEST_GUEST_SCREENSHOTS")
            host.get_by_text("Camera & microphone setup").click()
            host.get_by_role("button", name="Check camera & microphone").click()
            host.wait_for_function("() => document.querySelector('[aria-label=\"Camera preview\"]').videoWidth > 0")
            expect(host.locator("meter")).to_be_visible()
            if capture_dir:
                host.screenshot(path=Path(capture_dir) / "room-call-check.png", full_page=True)
            host.get_by_role("button", name="Stop preview").click()
            assert host.evaluate("!document.querySelector('[aria-label=\"Camera preview\"]').srcObject")
            for mode in ("Voice", "Video"):
                guest.get_by_role("button", name="Chat", exact=True).click()
                host.get_by_role("button", name=f"{mode} call", exact=True).click(timeout=15000)
                expect(guest.get_by_role("button", name="Accept call", exact=True)).to_be_visible(timeout=10000)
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
                presenter, recipient, presenter_name = (host, guest, "Host") if mode == "Video" else (guest, host, "Classmate")
                presenter.get_by_role("button", name="Share screen").click()
                caption = recipient.get_by_text(f"{presenter_name} is sharing their screen")
                expect(caption).to_be_visible(timeout=10000)
                expect_presented_frame(recipient, sharing=True)
                if mode == "Video" and capture_dir:
                    guest.screenshot(path=Path(capture_dir) / "room-presentation.png", full_page=True)
                presenter.get_by_role("button", name="Stop sharing").click()
                expect(caption).not_to_be_visible(timeout=10000)
                if mode == "Video":
                    expect_presented_frame(recipient, sharing=False)
                else:
                    expect(recipient.locator(".call-media")).not_to_be_visible(timeout=10000)
                host.get_by_role("button", name="Mute microphone").click()
                expect(host.get_by_role("button", name="Unmute microphone")).to_be_visible()
                guest.get_by_role("button", name="End call", exact=True).click()
                expect(host.get_by_text("Call ended.", exact=True)).to_be_visible(timeout=10000)
                assert host.evaluate("[...document.querySelectorAll('video,audio')].every(el => el.srcObject === null)")
                print(f"{mode}: connected, remote tracks received, mute and teardown verified.")
            invite = session.issue_invite()
            second.goto(f"{server.url}/#invite={invite}")
            second.get_by_label("Display name").fill("Teammate")
            second.get_by_role("button", name="Request to join").click()
            expect(second.get_by_role("heading", name="Waiting for approval")).to_be_visible(timeout=8000)
            session.approve(True)
            expect(second.get_by_role("heading", name="Conversation")).to_be_visible(timeout=10000)
            host.get_by_role("checkbox", name="Classmate").check(timeout=12000)
            host.get_by_role("checkbox", name="Teammate").check()
            host.get_by_role("button", name="Start group voice").click()
            for page in (guest, second):
                expect(page.get_by_role("button", name="Join group voice")).to_be_visible(timeout=10000)
                assert page.locator('audio[aria-label^="Group audio from"]').count() == 0
                page.get_by_role("button", name="Join group voice").click()
            for page in (host, guest, second):
                page.wait_for_function("""() => {
                    const tracks = [...document.querySelectorAll('audio[aria-label^="Group audio from"]')];
                    return tracks.length === 2 && tracks.every(el =>
                        el.srcObject?.getAudioTracks().length === 1 && el.currentTime > 0);
                }""", timeout=25000)
                expect(page.get_by_text("Group voice connected.", exact=True)).to_be_visible(timeout=25000)
            if capture_dir:
                host.screenshot(path=Path(capture_dir) / "room-group-voice.png", full_page=True)
            guest.get_by_role("button", name="Leave group call").click()
            expect(host.locator('audio[aria-label^="Group audio from"]')).to_have_count(1, timeout=10000)
            expect(second.locator('audio[aria-label^="Group audio from"]')).to_have_count(1, timeout=10000)
            host.get_by_role("button", name="Leave group call").click()
            expect(second.get_by_text("Group call ended.", exact=True)).to_be_visible(timeout=10000)
            print("Group voice: three browsers received both remote audio tracks and preserved audio for remaining participants.")
            counters = session.host_snapshot()["metrics"]["calls"]
            assert counters["started"] == counters["connected"] == counters["completed"] == 3
            assert counters["group_connected"] == 1
            assert not errors, errors
            browser.close()
    finally:
        server.stop()


if __name__ == "__main__":
    main()
