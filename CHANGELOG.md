# Changelog

## Unreleased

- Show the live HTTPS endpoint and a Windows TCP diagnostic using the exact configured port. Hide invites while the host address is no longer active.
- Made Shared Workspace the single product workflow. The host serves the participant browser locally, with no cloud relay, external asset, or internet requirement.
- Added interface selection for offline or multi-adapter networks, a five-minute connection test, controlled listener moves, and refreshed host and participant language.
- Added workspace-only screenshots, offline wheelhouse instructions, and cross-device campus-network troubleshooting.

- Detect stale room addresses after a Wi-Fi change and move the guest listener without losing room content.
- Show guest reachability, certificate, and network troubleshooting in the host dashboard.

## 1.2.0

- Added guided hosting, a microphone and camera check, one-to-one screen sharing, and small-group voice.
- Added opt-in local room snapshots, room inboxes, private file offers, due dates, and portable study packs.
- Added a local document library with OCR and source previews.
- Added live room analytics, direct-peer timing charts, CSV exports, and a cross-platform test matrix.

## 1.1.1

- Added custom invite prefixes and join QR codes and links that fill in the one-use code.
- Moved voice and video to the host room header and a dedicated guest screen that opens for incoming calls.
- Reworked browser room navigation for small screens and refreshed the README walkthrough and screenshots.

## 1.1.0

- Added browser-only LAN rooms with QR links, single-use invites, and host approval.
- Added group chat, shared notes and tasks, room search, and ZIP export.
- Added per-recipient file approval, resumable browser transfers, and SHA-256 digests.
- Added one-to-one WebRTC voice and video calls over the local network.
- Added an optional host-local Ollama assistant with document citations and review before publication.

## 1.0.0

- Expanded the Streamlit workspace to eight pages, including Activity and Diagnostics.
- Clarified first-contact peer trust, remembered device fingerprints, and states that require confirmation from the other user.
- Updated message and file-transfer workflows, recorded outcomes, and exposed live runtime and storage diagnostics.
- Added persisted settings behavior and redacted message bodies from legacy activity payloads. Conversation history remains in the local message store.
- Expanded loopback workflow tests and added user and developer guides.

Peer protocol version 2 requires the updated application on both participating devices. Existing local profiles remain usable. Review [troubleshooting](docs/TROUBLESHOOTING.md) for upgrade and network issues.

The database upgrade clears trust flags created by 0.1.0 because that version could record a discovery fingerprint without explicit confirmation. Verify previously known devices again after the upgrade.

## 0.1.0

- Added local peer discovery, TLS-protected communication, explicit peer trust, direct messaging, SHA-256-verified file exchange, SQLite history, and operational analytics.
