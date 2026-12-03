# Testing

## Automated checks

From an activated virtual environment in the repository root:

```bash
python -m pip install -r requirements-dev.txt
python -m pip check
python -m compileall -q app.py zeroconnect tests
python -m pytest -o addopts='' -q
```

Tests exercise actual loopback HTTPS, invalid and expired invitations, host approval, access revocation, file integrity, saved-room restoration, temporary connection checks and listener moves. Unit coverage includes local AI input handling and metrics. Historical native transport tests remain as regression coverage. They exercise a different transport from the browser workspace.

## Browser checks

Install Playwright in the same environment and have Chrome installed on the host. Run each command from the repository root.

```bash
python -m pip install playwright
python tests/browser/verify_product.py
python tests/browser/verify_guest.py
python tests/browser/verify_room_calls.py
```

| Script | What it exercises |
| --- | --- |
| `verify_product.py` | Five host routes across 1440, 1024, 768 and 390 CSS pixels, old workspace bookmark, settings persistence and startup while native ports are occupied. |
| `verify_guest.py` | Isolated host profile and browser participants, external browser requests blocked, prefilled invite, approval, chat, public and private file offers, accepted downloads, inbox, tasks, export, analytics and reopening a saved room. |
| `verify_room_calls.py` | Browser media negotiation, remote tracks, mute and teardown, three-person group voice and screen sharing with a controlled canvas source. |

Pass `--capture` to the host script for desktop page captures. Set `ZEROCONNECT_TEST_GUEST_SCREENSHOTS` to an existing directory for participant and call captures. Use a disposable profile and room. After the test closes the room, its temporary test invites are invalid.

## Physical demonstration

1. Connect a host and a second device to a LAN that permits local traffic. Disconnect the internet uplink while keeping the LAN active. Open the dashboard on the host and start the workspace.
2. Have the second device scan its invite. Verify the HTTPS identity, request admission and approve it on the host. Exchange a message and accept a file. Compare the downloaded file’s SHA-256 with the host's value.
3. Open the connection-test link on the second device. Confirm on that device and check the host result. Opening the link on the host is a separate self-test.
4. Verify a voice or video call using real hardware and trusted HTTPS. Check browser permissions and the network's media path separately.
5. Save the workspace, close it, restart the host and reopen the snapshot. Confirm that former participants need fresh invitations.

GitHub Actions defines Python 3.11 and 3.13 jobs on macOS, Windows and Ubuntu. A browser test with simulated media or two profiles on one computer does not establish cross-device campus reachability. Record the OS, browser, network and result when testing on physical devices. [CI matrix](../.github/workflows/tests.yml)
