# ZeroConnect

ZeroConnect is a local-first peer collaboration and file exchange platform for CHRIST University students. Each participating computer runs its own Streamlit instance. Devices discover one another on the local network or connect through a manual address, then exchange authenticated messages and files over a direct connection.

## MVP capabilities

- Local ZeroConnect peer discovery with manual IP fallback
- Device identity and certificate fingerprint trust-on-first-use
- TLS-protected peer sessions with bounded protocol frames
- Authenticated messaging with local history
- Direct file transfer with accept or reject controls
- SHA-256 verification before a received file is marked complete
- SQLite-backed transfer records and operational metrics
- Overview, peers, messages, transfers, analytics, and settings pages

## Installation

Python 3.11 or newer is recommended.

```bash
python3 -m venv .venv
source .venv/bin/activate       # macOS and Linux
# .venv\\Scripts\\activate      # Windows PowerShell
python -m pip install -r requirements-dev.txt
```

Copy `.env.example` to `.env` when custom ports or directories are required. The default local database and download directory are created on first start.

## Run

```bash
streamlit run app.py
```

Open the URL shown by Streamlit. Run the same command on a second device connected to the same local network. The Peers page will show participating ZeroConnect instances when UDP discovery is available. Use the manual connection form when the network blocks broadcast traffic.

## Demonstrate a file exchange

1. Start ZeroConnect on two computers.
2. On the first device, open **Peers** and connect to the second device.
3. Verify the displayed certificate fingerprint on the receiving device and trust it.
4. Open **Messages** and exchange a short message.
5. Open **File transfers**, choose the connected peer and a file, then send it.
6. Accept the request on the receiving device.
7. Confirm the completed status and SHA-256 value in transfer history.
8. Return to **Overview** or **Analytics** to inspect the persisted transfer metrics.

## Platform notes

### macOS

Allow incoming connections for Python or the terminal process when macOS asks. If discovery is unavailable, allow the configured TCP and UDP ports in the firewall and use the manual connection form.

### Windows

Allow Python through Windows Defender Firewall on private networks. Use the device's private IPv4 address and the configured TCP port for manual connection.

### Linux

Allow the configured TCP and UDP ports in the active firewall profile. For example, a local `ufw` rule may be needed for the selected private-network interface.

Campus Wi-Fi can isolate clients even when devices use the same SSID. ZeroConnect reports discovery failures and provides manual connection as a fallback. Internet-wide connectivity and relay services are outside this MVP.

## Tests

```bash
pytest -q
```

The test suite covers configuration, persistence, protocol validation, cryptographic helpers, file safety, analytics, and local two-peer integration paths where supported by the environment.

The submission environment completed 16 tests successfully on macOS. A Streamlit smoke test loaded the application and its six navigation sections.

The two-runtime integration path uses manual loopback connection. UDP discovery is signed and validated, while cross-device broadcast behavior depends on the network and firewall configuration.

## Project structure

```text
app.py                 Streamlit entry point
zeroconnect/           Runtime, database, networking, security, services, and UI
tests/                 Unit and integration tests
docs/                  Architecture, security, testing, and troubleshooting notes
ACADEMIC_REPORT.md     Concise academic project report
```

## Screenshots

The redesigned interface was captured from the running Streamlit application.

![ZeroConnect overview](screenshots/redesign-overview.png)

- [Overview dashboard](screenshots/redesign-overview.png)
- [Peers workspace](screenshots/redesign-peers.png)
- [Settings workspace](screenshots/redesign-settings.png)

## Security boundary

Peer traffic is protected by TLS using per-installation identity material and certificate fingerprints. Unknown identities require explicit trust. A changed certificate fingerprint is reported as a trust failure. The application does not silently fall back to plaintext. Trust-on-first-use requires the user to compare a fingerprint through an independent channel when protection against an active local-network attacker is important.

Private keys, message bodies, and file contents are excluded from application logs. The local SQLite database contains operational history and should be protected with the host account's filesystem permissions.

## Limitations and future scope

The current release targets direct local-network communication. It does not provide NAT traversal, a central account system, group messaging, resumable transfers, or offline delivery. These can be added after the direct secure workflow is validated.
