# Security model

The host computer is trusted. It serves the participant interface over HTTPS and controls admission, file storage and shared material. Participants do not need accounts or installed software. The local Streamlit dashboard at `127.0.0.1` grants administrative access to whoever can use it.

## Joining and trust

The host generates a certificate for the selected IPv4 address, or loads a configured certificate and key. The workspace listener requires TLS 1.2 or newer and negotiates HTTP/1.1 over that channel. With the temporary self-signed certificate, compare its SHA-256 fingerprint with the value on the host over an independent channel. For a managed deployment, use a certificate trusted by participant devices with the host IPv4 address in its subject alternative names. Keep the private key on the host.

The full invite includes a random one-use code in a URL fragment. The browser extracts it, fills the join form, and clears the fragment from the address bar. A recognizable prefix retains a random ending. Codes expire after ten minutes. A person who holds a valid code can request admission. The host approves or declines the displayed name. That name is self-reported. Confirm who is joining before approving.

Participants then use a session token. Removing a participant ends their access. The host call link carries a privileged token and should stay private. An invitation and the short-lived connection test are different links. The test grants no room access and requires explicit confirmation to register its HTTPS result.

## Content and files

The host can read messages and room files. The local account and disk protect stored data. Private offers limit application visibility to their sender and selected recipients. File size, request size, total storage, and member counts are bounded. The host stages files under generated names, sanitizes offered filenames and verifies the stored SHA-256 digest before serving downloads. Received files are never automatically executed.

The workspace closes after two hours or when ended by the host. Browser downloads and exported study packs may remain on participants’ devices. Explicit snapshots retain room-wide material and optional recent chat, excluding private offers, access credentials, call signaling and download receipts. Keep the profile and private keys out of source control.

## Media and AI

The server handles authenticated call signaling. WebRTC carries media between participants after call acceptance. Camera, microphone and screen capture require browser permission. An untrusted certificate can prevent those permissions.

Ollama runs on host loopback with an installed model. Disable its cloud functionality for offline use. Documents are untrusted input. Check the generated draft and its cited excerpts before sharing it. Only the host can publish a draft to the workspace.
