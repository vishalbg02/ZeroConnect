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

## Host a browser guest

The host runs ZeroConnect locally. The guest only needs a browser. Use a Wi-Fi network, hotspot, or wired LAN that lets devices communicate. An internet connection is unnecessary.

Open **Guest Session** and check the suggested local IPv4 address against your Wi-Fi settings. If there is no default route or a VPN selected the wrong interface, enter the Wi-Fi IPv4 address manually. Click **Host a session**. Let a guest scan the QR or copy the invite link and send it privately. Both fill in the code automatically. To recognize an invite at a glance, enter an optional prefix such as `STUDY-GROUP` and select **Create invite**. The generated ending keeps the code hard to guess. If the guest needs to type the code, open **Join manually** to copy the address and full code.

Guest HTTPS uses TCP 8767 by default and listens on the address selected by the host. Change the port under **Network options** if it is occupied. If the guest browser shows a certificate warning, compare its SHA-256 fingerprint with the host's **Verify the local HTTPS certificate** panel before continuing. The guest enters their name and selects **Request to join**. The host reviews the request in **Guest Session**.

Create a different code for each guest. A room supports up to eight pending or approved guests at once. The host can approve, decline, or remove guests individually. Refreshing the same browser tab retains the guest session while the room is open. An expired code or a removed guest needs a new invite.

Use **Inbox** to find new chat, pending offers, and assigned tasks. Add a due date when creating a task. The host can pin an agenda or decision. Search by keyword, author, or date to find earlier material.

In **People & invite → Save or export**, save a local snapshot with an optional recent transcript. After closing the room, pick the snapshot under **Saved rooms** and host again with fresh invites. Historical guest assignments retain the name, while access is tied to the new guests. To share a portable copy, prepare and download a study pack, extract it, and open `index.html`. You can include up to 32 MiB of verified room-wide attachments. Private offers stay out of snapshots and study packs.

Files can be up to 100 MiB, subject to the host's configured limit and room storage budget. Send to everyone or to selected people. Each recipient reviews the offer independently. If a browser upload is interrupted, select the original file again in the same tab to continue from the byte offset stored by the host. Resume works while the room and upload still exist. The browser may resume a download from the same download link during its 15-minute lifetime. Ending the room clears the temporary room. Saved copies, downloaded files, and exports stay on the device.

### Place a voice or video call

On the host dashboard, select **Open voice & video**. Keep this link private since it signs in as the host. Guests select **Voice & video** in the browser room navigation. Choose an online participant and select **Voice call** or **Video call**. An incoming call opens the call panel automatically. The recipient accepts before their microphone or camera is requested.

Use **Camera & microphone setup** to check the local devices. During an active one-to-one voice or video call on a supporting desktop browser, select **Share screen**, choose a surface in the browser picker, and select **Stop sharing** when done. For group voice, select two or three other participants and choose **Start group voice**. Every guest accepts independently.

Browser calls require a trusted HTTPS context. If a browser limits access to the camera or microphone after a certificate exception, use a certificate trusted by both devices that includes the host's LAN IPv4 address. Set `ZEROCONNECT_GUEST_CERT` and `ZEROCONNECT_GUEST_KEY` to those PEM file paths before starting ZeroConnect. Compare the session certificate fingerprint with the host through a separate trusted channel. On a private LAN, check that the devices can reach each other and that browser media connections are permitted by their firewalls.

### Use the offline assistant

Install [Ollama](https://ollama.com/download) on the host and download the desired model before going offline, for example with `ollama pull gemma4:e4b`. Restart the Ollama server in local-only mode. On macOS or Linux, use `OLLAMA_NO_CLOUD=1 ollama serve`. On Windows PowerShell, set `$env:OLLAMA_NO_CLOUD = '1'`, then run `ollama serve`. If the desktop app already started Ollama, stop that instance before launching the command.

The host selects a local model and the room material to use. Use notes or selected conversation for summaries, tasks, and flashcards. For document Q&A, accept incoming files before selecting them and add the question. Text PDFs use page references. TXT, Markdown, and CSV use line references. The assistant reads up to 30 pages of a PDF and uses a limited set of relevant excerpts, so a missing answer may require a narrower selection. The host checks the cited excerpts and decides whether to share the draft as a room note.

Choose **Room document library** to index accepted or host-owned files locally. Scanned PDFs require optional Poppler (`pdftoppm`) and Tesseract with English language data on the host. OCR is opt-in and processes up to six scanned pages within the first 30 pages. Re-index documents when reopening the room.

To install ZeroConnect itself without connectivity, prepare the repository and a wheelhouse on a connected computer with the same operating system, architecture, and Python version.

```bash
python -m pip download -r requirements.txt --dest wheelhouse
```

Copy the repository and wheelhouse to the offline host, activate its virtual environment, then install from disk.

```bash
python -m pip install --no-index --find-links=wheelhouse -r requirements.txt
```
