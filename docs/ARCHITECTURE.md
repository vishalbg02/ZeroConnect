# Architecture

ZeroConnect is a single-process Streamlit application with a long-lived background runtime. The runtime owns network listeners and service state so Streamlit reruns do not create duplicate sockets.

## Components

- `app.py` creates the Streamlit shell and caches one runtime per process.
- `zeroconnect/runtime.py` coordinates lifecycle, services, database access, and runtime events.
- `zeroconnect/network/` handles discovery, listener lifecycle, peer connections, and protocol validation.
- `zeroconnect/security/` handles identity material, TLS helpers, framing, and certificate fingerprints.
- `zeroconnect/services/` exposes message, file transfer, and event operations to the UI.
- `zeroconnect/db.py` stores settings, peers, sessions, messages, transfers, and operational events in SQLite.
- `zeroconnect/ui/` contains page-level presentation components and shared design tokens.

## Runtime lifecycle

The Streamlit entry point calls a cached runtime factory. The runtime starts networking once, reports readiness through a health snapshot, and exposes an idempotent stop method. UI actions submit commands to the runtime and read persisted state or thread-safe events during reruns.

## Data flow

1. Discovery advertises only ZeroConnect metadata.
2. A peer is selected through discovery or manual input.
3. The connection layer validates the peer certificate fingerprint.
4. Validated sessions expose messaging and transfer commands.
5. Services persist status transitions and counters in SQLite.
6. UI pages render the latest persisted records without inventing metrics.
