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
| `tests/integration` | Independent local runtimes, manual TLS connection, first-contact approval or rejection, reconnection, messaging, file acceptance and rejection, duplicate filenames, digest verification, disconnect cleanup, file limits, restart persistence, preferences, activity migration, port conflicts, and shutdown |

The local integration suite covers actual TCP sockets and separate profiles. Most tests bind loopback and disable discovery to make peer timing independent of LAN behavior. Discovery parsing and identity checks have dedicated tests. Verify broadcast on the intended LAN separately.

## Functional verification in a browser

The browser workflow uses two Streamlit processes, separate temporary profiles, and the installed Chrome browser. Install Playwright from the project's virtual environment.

```bash
python -m pip install playwright
python tests/browser/verify_product.py
```

Pass `--capture` to replace the eight `screenshots/product-*.png` captures with screenshots from that run.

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

Use the browser's responsive mode at 1440 px, 1024 px, 768 px, and 390 px widths. At each width, open all eight pages. Verify that navigation is reachable, text and controls remain legible, long fingerprints and filenames wrap or scroll in their panels, and no page creates a horizontal scrollbar. On the narrow view, open the collapsed menu and check that trust and transfer acceptance actions remain reachable by keyboard.

Capture real browser screenshots after checking the resulting screenshots for readability. Use sample names, filenames, and conversations generated during the actual run.

## Platform checklist

The local submission environment is macOS. On Windows and Linux, run the automated suite and two-process loopback workflow before testing across devices. Verify TLS support with `python -c "import ssl; print(ssl.OPENSSL_VERSION, ssl.HAS_TLSv1_3)"`. Confirm local firewall permissions, test both IPv4 manual connection and LAN discovery, and check that a same-name file receives a new path.

Refer to the verification record in the [academic report](../ACADEMIC_REPORT.md) for executed checks. These instructions also cover environments and networks outside that recorded run.
