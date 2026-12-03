# User guide

## Start the host

Only the host runs ZeroConnect. Guests do not install Python, Streamlit, or ZeroConnect. Keep the host process running while the room is in use.

## Settings and diagnostics

Use **Settings** to save the host display name and per-file limit for the next workspace. Use **Diagnostics** to check the workspace listener and local storage.

**Overview** shows the current state and saved rooms. **Analytics** presents live workspace participation, file, task, and call activity. These screens start empty until you start a workspace.

## Host a Shared Workspace

The host runs ZeroConnect locally. Every participant only needs a browser. Use a Wi-Fi network, hotspot, or wired LAN that lets devices communicate. An internet connection is unnecessary.

Open **Shared Workspace** and check the suggested local IPv4 address against your Wi-Fi settings. If there is no default route or a VPN selected the wrong interface, enter the Wi-Fi IPv4 address manually. Click **Start workspace**. Let a guest scan the QR or copy the invite link and send it privately. Both fill in the code automatically. To recognize an invite at a glance, enter an optional prefix such as `STUDY-GROUP` and select **Create invite**. The generated ending keeps the code hard to guess. If the guest needs to type the code, open **Join manually** to copy the address and full code.

Workspace HTTPS uses TCP 8767 by default and listens on the address selected by the host. Change the port under **Network options** if it is occupied. If the guest browser shows a certificate warning, compare its SHA-256 fingerprint with the host's **Verify the local HTTPS certificate** panel before continuing. The guest enters their name and selects **Request to join**. The host reviews the request in **Shared Workspace**.

Create a different code for each participant. A room supports up to eight pending or approved participants at once. The host can approve, decline, or remove each person individually. Refreshing the same browser tab retains access while the workspace is open. An expired code or a removed participant needs a new invite.

Use **Inbox** to find new chat, pending offers, and assigned tasks. Add a due date when creating a task. The host can pin an agenda or decision. Search by keyword, author, or date to find earlier material.

In **People & invite → Save or export**, save a local snapshot with an optional recent transcript. After closing the room, pick the snapshot under **Saved rooms** and host again with fresh invites. Historical guest assignments retain the name, while access is tied to the new guests. To share a portable copy, prepare and download a study pack, extract it, and open `index.html`. You can include up to 32 MiB of verified room-wide attachments. Private offers stay out of snapshots and study packs.

Files can be up to 100 MiB, subject to the host's configured limit and room storage budget. Send to everyone or to selected people. Each recipient reviews the offer independently. If a browser upload is interrupted, select the original file again in the same tab to continue from the byte offset stored by the host. Resume works while the room and upload still exist. The browser may resume a download from the same download link during its 15-minute lifetime. Ending the room clears the temporary room. Saved copies, downloaded files, and exports stay on the device.

### Place a voice or video call

In **Shared Workspace**, select **Open voice & video**. Keep this link private since it signs in as the host. Guests select **Voice & video** in the browser room navigation. Choose an online participant and select **Voice call** or **Video call**. An incoming call opens the call panel automatically. The recipient accepts before their microphone or camera is requested.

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
