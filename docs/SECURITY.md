# Security model

ZeroConnect assumes each computer's local account and operating system are trusted. Peers on the LAN are potentially untrusted. The app protects peer transport and checks incoming content against application limits.

## Device identity and transport

A device creates a persistent Ed25519 identity and self-signed TLS certificate in its local profile. The full trust fingerprint shown to users is the SHA-256 digest of the raw Ed25519 public key. It identifies the key across ordinary restarts.

Peer sockets use TLS 1.3 through Python's `ssl` module and negotiate `zeroconnect/2` with ALPN. On the client, the server certificate must match the certificate presented in the identity exchange. Both peers sign their fresh handshake values and the TLS channel binding with their identity keys. This binds the peer identity proofs to the current TLS connection. Session tickets are disabled.

Discovery announcements are signed, and a valid signature establishes consistency with the advertised key. Trust comes from comparing the peer's full fingerprint and explicitly confirming it, or from a matching remembered pin. Supplying the full fingerprint in the manual connection form counts as local confirmation after the connection verifies it.

## First contact and identity changes

Compare the other user's full fingerprint over a channel you already trust, such as in person. Confirm the matching identity on each device. Both ends signal readiness after local confirmation or a match with a previously confirmed pin. The initial network address and discovery name can be misleading. A changed key for a known peer or trusted endpoint preserves the existing pin and is reported as a trust failure. Expect a changed fingerprint when the other device moves to a profile with a different key.

The upgrade clears trust flags from version 0.1.0 because that version could save an announcement fingerprint without a confirmation. Device keys and communication history remain in place.

Peers exchange application content only once both ends are ready. The protocol bounds frames, text to 4,096 characters, and file chunks to 64 KiB. Pending trust and inactive transfers have a 120-second timeout. Established sessions send a heartbeat every 15 seconds and close after 45 seconds without valid traffic. There is no plaintext fallback.

## Transfer handling

The receiver decides whether to accept a file. The sender's filename is untrusted and is converted to a safe local name. The receiver writes to a unique partial file in the download directory, checks the offered size and SHA-256, then publishes the verified data using a hard link that cannot overwrite an existing destination. The sender records completion after it receives the verification acknowledgement. The download filesystem must support hard links. Files are never executed by the application.

## Local privacy

TLS protects peer traffic in transit. The local Streamlit browser uses a loopback connection and shares the local application's permissions. Keep the Streamlit HTTP listener on loopback unless you deliberately put it behind an authenticated control surface.

The device profile contains private identity material and local records. SQLite conversation history and received files can contain readable user data. Protect the account and disk, and keep the profile, credentials, files, databases, and logs out of source control. Operational activity and logs exclude message bodies and transferred content. Upgrading removes legacy message bodies from the live activity records. Backups and copies created by earlier versions can still contain them.

## Browser guests

The host can opt in to a separate HTTPS listener on one private IPv4 address. It serves only the guest workspace and its session API. A fresh self-signed certificate is scoped to the selected address. Verify its fingerprint with the host before using the invite. An invite expires after ten minutes and can be used once. The QR and share link carry the code in a URL fragment. The browser removes the fragment from the address bar after reading it. Share each QR or link privately. An optional custom prefix retains the same randomly generated suffix. The host approves the join before the guest can read or write messages and files.

Guest exchange is separate from the native peer protocol. Approved members can read shared room content. Private file offers are visible through the app only to the sender and chosen recipients. The host computer still stores their bytes. Each recipient approves a download independently. The host checks the file digest before streaming, and links expire after 15 minutes or become unusable when the recipient is removed. The temporary room closes after two hours or on host shutdown or revocation. Explicit snapshots retain room-wide material on the host disk and exclude private offers, credentials, call data, and download receipts. Keep the guest listener on the intended LAN and protect the host profile and exported copies.

The host browser link grants host-level room access. Share only the regular guest link or QR plus an individual guest code. WebRTC signaling is visible only to the two call participants through authenticated room endpoints. The browsers carry media directly on the LAN after the recipient accepts. The guest listener supports a custom trusted TLS certificate for browsers that require it for media permissions.

The assistant connects to Ollama on loopback and runs on material selected by the host. Keep Ollama's cloud features disabled. Documents are untrusted input, so the assistant generates a draft without access to application tools. Source references point to the excerpts provided to the model. The host should check whether the excerpt supports the answer before sharing. Exporting a transcript or publishing a draft deliberately makes that content available to the selected recipients.

Peer discovery exposes presence metadata on the LAN when enabled. Disable it if your environment requires manual connection or reduced visibility. The application authenticates device keys, and identity verification is the responsibility of the people comparing fingerprints.
