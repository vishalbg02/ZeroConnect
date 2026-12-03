# Architecture

One host runs the application. Its loopback Streamlit dashboard administers the active workspace. Participants reach a separate HTTPS listener bound to a selected local IPv4 address. Closing a browser tab leaves the host process and workspace running.

```mermaid
flowchart LR
    Admin[Host browser] --- UI[Streamlit on loopback]
    UI --- Runtime[Cached Python runtime]
    Runtime --- DB[(Profile settings in SQLite)]
    Runtime --- Room[Active workspace]
    Room --- Storage[Temporary files and optional snapshots]
    Room --- API[LAN HTTPS listener]
    API --- A[Participant browser]
    API --- B[Participant browser]
    A <-->|WebRTC media| B
```

## Runtime and data

- `app.py` and `zeroconnect/ui/` implement Shared Workspace, Overview, Analytics, Settings and Diagnostics. Streamlit's resource cache reuses the runtime across UI reruns.
- `zeroconnect/guest/addresses.py` inspects operating-system interface addresses. A local route selection or the available adapters can supply the suggested address even on networks without internet. The host can select or enter a different local address.
- `zeroconnect/guest/server.py` owns the HTTPS listener, TLS certificate, bounded request handling, connection-test window, expiry and shutdown. A move first acquires the new listener, then releases the original. Participants rejoin at the new origin.
- `zeroconnect/guest/session.py` owns invitations, admission, messages, tasks, file offers and per-recipient access. Participants use session tokens. Room files are staged on host storage under generated names.
- `calls.py` handles invitations and signaling. Browser WebRTC transports media over a direct local route. The application has no public signaling dependency, STUN server or TURN relay.
- The archive and study-pack modules copy eligible room material on the host's request. Reopened rooms get fresh membership and credentials. Old profile database records can remain on disk across upgrades.
- `metrics.py` counts events in the active workspace and groups them into five-minute windows. Analytics uses those in-memory counts. Loading a snapshot restores selected content and starts fresh activity counters.
- Local AI sends selected text to Ollama on loopback. Document extraction, lookup and optional OCR run on the host. The host reviews a draft before sharing it.

## File lifecycle

A participant selects a file and its recipients. The server enforces the workspace file and storage limits, hashes staged content and records the offer. Recipients can accept or decline independently. The server verifies stored content before serving it, and tracks downloads served. The browser controls saving the downloaded file. A server download count cannot confirm that the browser saved a copy to disk.

## Shutdown

Closing the workspace stops the listener and clears transient credentials, membership and room storage. Explicit snapshots, exported study packs and files people downloaded survive closure. The private host dashboard can start the next workspace.
