# Security model

## Transport

Peer sessions use TLS through Python's `ssl` module with modern protocol settings and bounded socket timeouts. Plaintext fallback is disabled. Each installation has its own identity certificate and the UI exposes a concise certificate fingerprint.

## Trust on first use

An unknown peer is shown as untrusted until a user accepts its fingerprint. The fingerprint is persisted with the peer record. A different fingerprint for the same peer ID is treated as a trust failure and requires explicit review.

Trust-on-first-use protects against accidental impersonation after the first verified connection. For stronger protection against an active man-in-the-middle attacker during the first connection, users should compare fingerprints through an independent channel.

## Input validation

- Protocol versions and message types are allow-listed.
- Frame sizes and text message lengths are bounded.
- File paths are resolved below the configured download directory.
- Incoming files are never executed.
- Existing files are never overwritten without an explicit destination decision.
- Incomplete transfers are removed or marked failed.

## Privacy

Message bodies, private keys, passwords, and file contents are excluded from logs. SQLite stores local operational history. Users should protect the local database and identity files with normal operating-system account permissions.
