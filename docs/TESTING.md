# Testing guide

## Automated tests

Run these commands from the repository root after creating and activating the virtual environment.

```bash
python -m pip install -r requirements-dev.txt
python -m pip check
python -m compileall -q app.py zeroconnect tests
python -m pytest -o addopts='' -q
```

| Suite | Scope |
| --- | --- |
| `tests/unit` | Configuration, SQLite operations, analytics, identity, framing, and message and transfer validation |
| `tests/integration` | Independent local runtimes, manual TLS connection, approval and rejection, reconnect, messaging, verified transfers, restart and shutdown, plus group admission and removal, task assignment, transcript export, resumable room uploads, Range downloads, and private call signaling |

The local integration suite covers actual TCP sockets and separate profiles. Most tests bind loopback and disable discovery to make peer timing independent of LAN behavior. Discovery parsing and identity checks have dedicated tests. Verify broadcast on the intended LAN separately.

## Functional verification in a browser

The browser workflow uses two Streamlit processes, separate temporary profiles, and the installed Chrome browser. Install Playwright from the project's virtual environment.

```bash
python -m pip install playwright
python tests/browser/verify_product.py
```

Pass `--capture` to replace the eight `screenshots/product-*.png` captures with screenshots from that run.

To verify browser-only guest mode, run `python tests/browser/verify_guest.py`. It uses one Streamlit process and two Chrome contexts, blocks external requests, and checks approval, bidirectional chat and file downloads, notes, room search, same-tab reload, mobile layout, and room shutdown. Set `ZEROCONNECT_TEST_GUEST_HOST` to a private IPv4 address on the test computer to bind the guest listener to that interface. The integration suite independently checks the guest HTTPS certificate fingerprint.

Run `python tests/browser/verify_room_calls.py` to exercise device preview, voice, video, screen sharing, and three-person group voice in Chrome. The screen test sends a controlled canvas through the production WebRTC path. The hardware check still needs physical browsers, a native screen picker, trusted HTTPS, and the intended LAN.

GitHub Actions runs the automated suite on macOS, Windows, and Linux. The guest browser harness also covers a saved-room restart, private offers, the inbox, the study-pack download, and the live room chart.

For a room demo, approve two guests on a reachable LAN. Assign a task to one guest, confirm it on their device, and export a ZIP with and without the transcript. Start an upload, disconnect briefly, reconnect in the same tab, and reselect the original file. Verify the final digest.

To verify offline AI, install the model first, then disconnect internet access while keeping the LAN active. Select a one-page text PDF with a known deadline and ask for that date. Open the cited page to confirm the answer. Ask for a fact missing from the material and check that the assistant reports insufficient evidence. Confirm a draft appears in the guest room only after the host shares it.

1. Launch two independent Streamlit processes as described in the [user guide](USER_GUIDE.md#demonstrate-on-one-computer).
2. Open each browser URL. Check that Overview and Analytics show appropriate empty states before any exchange.
3. Connect from one device using manual IPv4. Compare each full fingerprint. Test a rejection first, then connect again and confirm on both sides.
4. Send a message in each direction. Disconnect and reconnect and confirm that history remains visible.
5. Offer a file and reject it on the receiving end. Offer it again and accept it. Verify the file's hash with an independent tool.
6. Repeat with the same name. Confirm that the existing local copy is byte-for-byte unchanged and the second copy receives a distinct filename.
7. Open Overview, Analytics, Activity, and Diagnostics. Check that successful and rejected transfers are represented by their actual outcomes.
8. Save one live setting and one network setting. Confirm the live setting takes effect. Restart and verify that the listening port now matches the saved port.
9. Restart both profiles. Confirm history, transfer records, and trust remain available. Stop both instances and confirm the peer ports can be reused.

## Responsive checks

Use the browser's responsive mode at 1440 px, 1024 px, 768 px, and 390 px widths. Check the dashboard and browser room. Verify that navigation is reachable, text and controls remain legible, long fingerprints and filenames wrap or scroll in their panels, and no page creates a horizontal scrollbar. On the narrow view, open the collapsed menu and check that trust and transfer acceptance actions remain reachable by keyboard.

Capture real browser screenshots after checking the resulting screenshots for readability. Use sample names, filenames, and conversations generated during the actual run.

## Platform checklist

The local submission environment is macOS. On Windows and Linux, run the automated suite and two-process loopback workflow before testing across devices. Verify TLS support with `python -c "import ssl; print(ssl.OPENSSL_VERSION, ssl.HAS_TLSv1_3)"`. Confirm local firewall permissions, test both IPv4 manual connection and LAN discovery, and check that a same-name file receives a new path.

Refer to the verification record in the [academic report](../ACADEMIC_REPORT.md) for executed checks. These instructions also cover environments and networks outside that recorded run.
