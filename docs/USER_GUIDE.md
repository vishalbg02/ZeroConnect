# User guide

## Start each device

Follow the setup commands in the [README](../README.md) on each computer. Open the local browser URL on each device. Keep the application running on both computers during the exchange.

### Allow peer traffic on a private network

The browser uses local TCP 8501 by default. The peer listener uses TCP 8765 and discovery uses UDP 8766. Substitute your configured values where applicable.

| System | Peer-network setup |
| --- | --- |
| macOS | If prompted, allow incoming connections for your Python executable. Check **System Settings → Network → Firewall → Options** if the connection is blocked. Approve any local network permission prompt for the process that needs LAN access. |
| Windows 10/11 | Allow Python on the **Private** network profile in **Windows Defender Firewall**. Prefer inbound rules scoped to the local subnet and the configured peer TCP port and UDP discovery port. |
| Linux | Check the active firewall. If necessary, add inbound TCP and UDP rules for the configured ports on the intended local interface or subnet. |

The browser interface is a single-user local control surface. Leave it bound to `127.0.0.1`. Your partner runs their own local browser and connects to the peer listener.

## Connect and verify

1. In **Diagnostics**, expand **Identity fingerprints** to find the full identity fingerprint. Give your partner that value over an independent trusted channel, such as in person. Use the field labeled identity fingerprint for trust decisions. Diagnostics also displays the separate TLS certificate fingerprint.
2. In **Peers**, use a discovered device's **Connect** button. For a manual connection, paste the connection code shown by the other computer or enter its private IPv4 address and TCP port as `192.168.1.24:8765`. On Windows, `ipconfig` lists IPv4 addresses. On Linux, use `ip -4 address`. On macOS, open the active adapter in Network settings.
3. On both computers, compare the entire displayed fingerprint with the value received from the other user. Choose **Trust fingerprint** if it matches and the connection is expected. Choose **Reject** if it differs or the request is unexpected.
4. Wait for the peer to show as connected. A pending peer may still be waiting for the person at the other end. An established device can reconnect using the remembered fingerprint.

Discovery describes a candidate device. Your fingerprint confirmation controls trust.

## Exchange messages

Open **Messages**, select the connected peer, and send a text message. Follow the connection and delivery labels. History is stored in the local database. A send status does not indicate that the peer read the message.

## Exchange a file

1. Open **File Transfers**, select the recipient and file, then send the offer.
2. On the recipient's computer, review the filename, size, and sender. Choose **Accept** or **Reject**.
3. Wait for completion. The receiving app verifies the SHA-256 digest before recording a successful result. The received file is in the download directory configured in **Settings**. A name collision is saved under a different name.
4. To verify a received file independently, run the appropriate command with its actual path.

```bash
# macOS
shasum -a 256 '/path/to/received-file'
# Linux
sha256sum '/path/to/received-file'
```

```powershell
Get-FileHash -Algorithm SHA256 -LiteralPath 'C:\path\to\received-file'
```

Compare the value with the completed transfer record or the sender's digest. Review received material before opening it. The app never launches it automatically.

## Settings and diagnostics

Use **Settings** to save your device name, receive directory, transfer limit, discovery and listener options, and activity or notification preferences. The receive directory, file limit, and UI preferences apply while the app is running. Restart both the Python runtime and its Streamlit process after changing the device name or network settings. Use **Diagnostics** to check the actual listener after restart.

**Overview** shows the current state and summaries. **Analytics** presents trend and performance records. **Activity** presents operational events. These screens start empty while this device has no relevant records.

## Demonstrate on one computer

Open two terminals in the repository directory and activate the virtual environment in each. Give each instance a separate data directory, peer port, and browser port. Use manual loopback connection to avoid depending on broadcast.

```bash
# Terminal A, macOS or Linux
export ZEROCONNECT_APP_DIR="$(mktemp -d)"
export ZEROCONNECT_DISPLAY_NAME=Alice
export ZEROCONNECT_HOST=127.0.0.1
export ZEROCONNECT_TCP_PORT=18765
export ZEROCONNECT_DISCOVERY_ENABLED=false
python -m streamlit run app.py --server.address 127.0.0.1 --server.port 8501
```

```bash
# Terminal B, macOS or Linux
export ZEROCONNECT_APP_DIR="$(mktemp -d)"
export ZEROCONNECT_DISPLAY_NAME=Bob
export ZEROCONNECT_HOST=127.0.0.1
export ZEROCONNECT_TCP_PORT=18767
export ZEROCONNECT_DISCOVERY_ENABLED=false
python -m streamlit run app.py --server.address 127.0.0.1 --server.port 8502
```

In Windows PowerShell, assign each variable as `$env:ZEROCONNECT_TCP_PORT = '18765'` and use `.\.venv\Scripts\python.exe` in place of `python`. Set `ZEROCONNECT_APP_DIR` to a separate directory under `$env:TEMP` in each terminal. To restart either profile, run its Streamlit command again from the same terminal without changing `ZEROCONNECT_APP_DIR`.

Open `http://127.0.0.1:8501` and `http://127.0.0.1:8502`. On Alice's **Peers** page, connect manually to `127.0.0.1` on port `18767`, then compare and approve the fingerprints on both sides.
