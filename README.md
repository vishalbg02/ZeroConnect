# ZeroConnect

Secure peer-to-peer collaboration and file exchange for CHRIST University students. Each participating computer runs its own Streamlit application and exchanges messages and files directly with trusted peers on a reachable local network.

Students can exchange coursework and coordinate on a shared network without uploading files to a central service. The project demonstrates local peer discovery, explicit verification of device identities, direct file exchange with SHA-256 verification, and useful analytics from actual connection and transfer records.

## Features

- **Peer discovery.** Find participating IPv4 devices through signed UDP announcements, or enter a peer's IPv4 address and TCP port.
- **Peer trust.** Compare each device's SHA-256 identity fingerprint over a separate trusted channel, then confirm the fingerprint in Peers.
- **Messages.** Exchange text over a live TLS session and read local conversation history.
- **File transfers.** Offer a file, accept or reject it, track progress, and view verified results. The receiver preserves existing files when names collide.
- **Operational views.** Overview, Analytics, and Activity use local records. Diagnostics and Settings show the device, listener, discovery, storage, and preferences.

## Install and run

Use Python 3.11 or newer with TLS 1.3 support. Run the commands from the repository directory.

### macOS and Linux

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m streamlit run app.py --server.address 127.0.0.1
```

### Windows 10 or 11

Use PowerShell. Calling the virtual environment's interpreter directly works even when PowerShell restricts activation scripts.

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m streamlit run app.py --server.address 127.0.0.1
```

Open `http://127.0.0.1:8501` on each computer. The browser interface stays on that computer. The separate peer listener accepts LAN connections on TCP 8765 and optional discovery uses UDP 8766 by default. Press Ctrl+C in the terminal to stop the app.

For custom defaults, copy [.env.example](.env.example) to `.env` before first use. The default data directory is `~/.zeroconnect/data` and its `downloads` subdirectory stores received files. Preferences saved in Settings take precedence over bootstrap values for the selected data directory.

## Try it with two computers

1. Start the app on each computer. Give the devices distinct names, and restart if you change a name in Settings.
2. On each computer, open **Diagnostics** and share the device's full identity fingerprint with the other user through a channel you already trust.
3. On the first computer, open **Peers** and select **Connect** on the second device. If discovery is unavailable, enter the second computer's connection code or private IPv4 address and TCP listening port under manual connection.
4. Compare the fingerprint on each pending peer card with the fingerprint shared by the other user. Select **Trust fingerprint** on each computer. Use **Reject** if the fingerprints differ or the request was unexpected.
5. Open **Messages** and exchange a message. Open **File Transfers**, choose the peer, select a file, and send it. On the second computer, accept the incoming request.
6. Check the transfer result and SHA-256 digest on the receiving computer. Open **Overview**, **Analytics**, or **Activity** to see the records created by the exchange.

For firewall setup, file locations, and an independent hash check, see the [user guide](docs/USER_GUIDE.md) and [troubleshooting](docs/TROUBLESHOOTING.md).

## How the application works

The local browser renders a Streamlit UI. One cached Python runtime per process owns the TCP peer listener, UDP discovery, and connection and transfer workers. Python's `ssl` supplies TLS, Cryptography supplies device identity keys and signatures, and SQLite stores local configuration and activity. Pandas and Plotly support the analytics presentation.

Overview uses peer/session state and persisted results. Analytics reads recorded transfer sizes, outcomes, timings, and throughput along with connection history. Rejected, failed, and completed exchanges are distinct outcomes. Fresh installations show empty states until the relevant activity exists.

```text
app.py               Streamlit entry point
zeroconnect/         Runtime, database, networking, security, services, and UI
tests/               Unit and local integration tests
docs/                User, development, architecture, security, and test guides
screenshots/         Screens captured from the running application
ACADEMIC_REPORT.md   Academic project report
CHANGELOG.md         Changes and upgrade notes
```

## Verification

Install the development dependencies and run the suite from the repository root.

```bash
python -m pip install -r requirements-dev.txt
python -m pytest -o addopts='' -q
```

The [testing guide](docs/TESTING.md) describes automated coverage, the separate-process workflow, responsive browser checks, and platform verification. See [development setup](docs/DEVELOPMENT.md) for contributor commands.

## Screenshots

![Overview with a connected peer and two recorded file exchanges](screenshots/product-overview.png)

Captured from two running local instances after exchanging messages and files.

- [Peers](screenshots/product-peers.png) and [Messages](screenshots/product-messages.png)
- [File Transfers](screenshots/product-transfers.png) and [Analytics](screenshots/product-analytics.png)
- [Activity](screenshots/product-activity.png), [Diagnostics](screenshots/product-diagnostics.png), and [Settings](screenshots/product-settings.png)

## Limitations

Both peers need a live route to one another. A campus or guest network can block broadcast discovery and TCP connections between clients. Manual addressing helps when only broadcast is blocked. A private hotspot or another permissive LAN can be used for a demonstration.

This release supports direct IPv4 connections. Both devices need protocol version 2. After upgrading from 0.1.0, compare and confirm fingerprints again because the original version could save an unconfirmed discovery fingerprint. Message and file history are retained. Protect the local account and disk, which hold those records and received files. [Security model](docs/SECURITY.md)

Windows and Linux are compatibility targets. The two-instance verification was conducted on macOS over loopback. Group communication, offline delivery, internet relay, and resumable transfers are outside this release.

See the [academic report](ACADEMIC_REPORT.md) and [changelog](CHANGELOG.md).
