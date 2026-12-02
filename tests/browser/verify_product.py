"""Exercise the real browser workflow without touching a user profile."""

from contextlib import ExitStack
import socket
from hashlib import sha256
import os
from pathlib import Path
from subprocess import Popen, STDOUT, TimeoutExpired
import sys
from tempfile import TemporaryDirectory
from playwright.sync_api import sync_playwright, expect
import urllib.request
import time

root = Path(__file__).resolve().parents[2]
os.chdir(root)
routes = {"": "Overview", "peers": "Peers", "messages": "Messages", "transfers": "File Transfers",
          "analytics": "Analytics", "activity": "Activity", "diagnostics": "Diagnostics", "settings": "Settings"}

def web(page, port, route):
    page.goto(f"http://127.0.0.1:{port}/{route}")
    expect(page.get_by_role("heading", level=1, name=routes[route], exact=True)).to_be_visible(timeout=15000)
    ready = {"": "Recent activity", "peers": "Finding peers", "messages": "Write a message",
             "transfers": "Transfer history", "analytics": "Recent sessions", "activity": "Event log",
             "diagnostics": "Recent errors", "settings": "Save settings"}[route]
    if route == "messages":
        expect(page.get_by_placeholder(ready)).to_be_visible(timeout=15000)
    elif route == "settings":
        expect(page.get_by_role("button", name=ready, exact=True)).to_be_visible(timeout=15000)
    elif route != "analytics":
        expect(page.get_by_role("heading", name=ready, exact=True)).to_be_visible(timeout=15000)
    expect(page.get_by_test_id("stException")).to_have_count(0)

def available_ports(count):
    with ExitStack() as ports:
        listeners = [ports.enter_context(socket.socket()) for _ in range(count)]
        for listener in listeners:
            listener.bind(("127.0.0.1", 0))
        return [listener.getsockname()[1] for listener in listeners]


def start(stack, base, name, tcp, web_port):
    env = dict(os.environ, ZEROCONNECT_DATA_DIR=str(base/name), ZEROCONNECT_DISPLAY_NAME=name,
               ZEROCONNECT_DOWNLOAD_DIR=str(base/name/"downloads"), ZEROCONNECT_HOST="127.0.0.1", ZEROCONNECT_TCP_PORT=str(tcp), ZEROCONNECT_DISCOVERY_ENABLED="false")
    log = stack.enter_context((base/(name+".log")).open("w"))
    child = Popen([sys.executable, "-m", "streamlit", "run", "app.py", "--server.headless", "true",
                   "--server.port", str(web_port)], env=env, stdout=log, stderr=STDOUT)
    def stop():
        child.terminate()
        try:
            child.wait(timeout=10)
        except TimeoutExpired:
            child.kill()
            child.wait()
    stack.callback(stop)
    for _ in range(80):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{web_port}/_stcore/health", timeout=.2).close()
            return
        except OSError:
            time.sleep(.1)
    raise AssertionError("Streamlit failed to listen")

with ExitStack() as stack:
    base = Path(stack.enter_context(TemporaryDirectory(prefix="zc-product-")))
    a_tcp, b_tcp, a_web, b_web = available_ports(4)
    start(stack, base, "North Library", a_tcp, a_web)
    start(stack, base, "Study Desk", b_tcp, b_web)
    p = stack.enter_context(sync_playwright())
    browser = p.chromium.launch(channel="chrome", headless=True)
    stack.callback(browser.close)
    a = browser.new_page(viewport={"width":1440,"height":960})
    b = browser.new_page(viewport={"width":1280,"height":900})
    errors = []
    for page in (a,b):
        page.on("pageerror", lambda error: errors.append(str(error)))
    web(a,a_web,"peers")
    web(b,b_web,"peers")
    a.get_by_label("Peer address or connection code").fill(f"127.0.0.1:{b_tcp}")
    a.get_by_role("button", name="Connect", exact=True).click()
    for page in (a,b):
        expect(page.get_by_role("button",name="Trust fingerprint")).to_be_visible(timeout=12000)
        page.get_by_role("button",name="Trust fingerprint").click()
    for page in (a,b):
        expect(page.get_by_text("Connected", exact=True)).to_be_visible(timeout=12000)
    print("Mutual trust through the browser",flush=True)
    a.get_by_test_id("stSidebar").get_by_role("link", name="Messages", exact=True).click()
    expect(a.get_by_role("heading", level=1, name="Messages", exact=True)).to_be_visible()
    web(b,b_web,"messages")
    for page, message in ((a,"Are you ready to review the seminar notes?"),(b,"Yes, send the final copy.")):
        compose = page.get_by_placeholder("Write a message")
        compose.fill(message)
        compose.press("Enter")
    expect(b.get_by_text("Are you ready to review the seminar notes?",exact=True)).to_be_visible(timeout=12000)
    expect(a.get_by_text("Yes, send the final copy.",exact=True)).to_be_visible(timeout=12000)
    print("Bidirectional browser messaging",flush=True)
    web(a,a_web,"transfers")
    web(b,b_web,"transfers")
    source = base/"Seminar notes.txt"
    source.write_text("Peer collaboration seminar handout.\n"*300)
    def send():
        a.locator("input[type=file]").set_input_files(str(source))
        a.get_by_role("button",name="Send file",exact=True).click()
        expect(b.get_by_role("button",name="Accept",exact=True)).to_be_visible(timeout=12000)
    send()
    b.get_by_role("button",name="Reject",exact=True).click()
    expect(a.get_by_role("row").filter(has_text="Rejected").first).to_be_visible(timeout=12000)
    expect(b.get_by_role("button",name="Accept",exact=True)).to_have_count(0, timeout=10000)
    send()
    b.get_by_role("button",name="Accept",exact=True).click()
    expect(a.get_by_role("row").filter(has_text="Verified").first).to_be_visible(timeout=12000)
    stored = base/"Study Desk"/"downloads"/source.name
    assert sha256(stored.read_bytes()).digest() == sha256(source.read_bytes()).digest()
    print("Browser file rejection and verified transfer",flush=True)
    web(a,a_web,"settings")
    a.get_by_label("File size limit (MiB)", exact=True).fill("48")
    a.get_by_role("button",name="Save settings",exact=True).click()
    expect(a.get_by_text("Settings saved.",exact=True)).to_be_visible(timeout=12000)
    web(a,a_web,"settings")
    expect(a.get_by_label("File size limit (MiB)",exact=True)).to_have_value("48")
    print("Settings form save and reload",flush=True)
    for width in (1440,1024,768,390):
        a.set_viewport_size({"width":width,"height":960})
        for route, name in routes.items():
            web(a,a_web,route)
            if route == "analytics":
                expect(a.get_by_role("heading", name="Recent sessions", exact=True)).to_be_visible(timeout=12000)
                expect(a.get_by_test_id("stPlotlyChart").first).to_be_visible(timeout=12000)
            assert a.get_by_test_id("stMain").evaluate("(e) => e.scrollWidth <= e.clientWidth + 1"), (width,route)
            if width == 1440 and "--capture" in sys.argv:
                path=root/"screenshots"/f"product-{route or 'overview'}.png"
                height = a.get_by_test_id("stMain").evaluate("e => e.scrollHeight")
                a.set_viewport_size({"width":width,"height":max(960, height+40)})
                a.get_by_test_id("stAppViewContainer").screenshot(path=str(path), animations="disabled")
                a.set_viewport_size({"width":width,"height":960})
        print(f"Eight rendered routes at {width}px without main horizontal overflow",flush=True)
    assert not errors, errors
    a.close()
    b.close()
