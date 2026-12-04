from types import SimpleNamespace

from streamlit.testing.v1 import AppTest

from zeroconnect.guest.server import GuestServer
from zeroconnect.guest.session import GuestSession


def test_stale_address_hides_invite_until_workspace_is_reachable(monkeypatch):
    guest = GuestServer()
    session = GuestSession("Host", 4096)
    guest.session = session
    guest.url = "https://192.168.1.5:8768"
    assigned = False
    monkeypatch.setattr(guest, "address_status", lambda: ("192.168.1.5", assigned))
    monkeypatch.setattr("zeroconnect.ui.guest.suggested_address", lambda: "192.168.1.6")
    app = AppTest.from_string(
        "import streamlit as st\n"
        "from zeroconnect.ui.guest import render\n"
        "render(st.session_state['runtime'])"
    )
    app.session_state["runtime"] = SimpleNamespace(guest=guest)
    try:
        app.run()
        assert not app.exception
        assert any("no longer active" in warning.value for warning in app.warning)
        assert not any(button.label == "Create invite" for button in app.button)
        assert not app.get("image")
        assert app.get("link_button")[0].proto.disabled

        assigned = True
        app.run()
        assert not app.exception
        assert any(button.label == "Create invite" for button in app.button)
        assert app.get("image")
        assert not app.get("link_button")[0].proto.disabled
    finally:
        session.close()
