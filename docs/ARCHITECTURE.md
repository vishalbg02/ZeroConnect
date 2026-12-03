# Architecture

ZeroConnect supports two modes. Direct peers each run a Streamlit process and exchange traffic over a separate TLS connection. Browser rooms run one Streamlit process on the host and serve guests through an opt-in HTTPS listener on the host's LAN address.

```mermaid
flowchart LR
    A[Local browser] --- B[Streamlit views]
    B --- C[Cached runtime]
    C --- D[(Local SQLite)]
    C --- E[Discovery and peer service]
    E <-->|Signed UDP announcements| F[Other ZeroConnect instance]
    E <-->|Direct TCP with TLS| F
    E --- G[Receive directory]
```

## Runtime boundaries

- **UI.** `app.py` owns navigation and the process-scoped resource cache. `zeroconnect/ui/` renders pages and sends commands through the runtime.
- **Runtime.** `zeroconnect/runtime.py` owns startup, shutdown, services, configuration, and the interface shared by UI sessions. The runtime keeps running across Streamlit reruns.
- **Network.** `zeroconnect/network/` owns discovery, socket listeners, peer records and connections, and message and transfer transitions.
- **Security.** `zeroconnect/security/` holds TLS settings, device identities, the authentication handshake, and bounded framing.
- **Persistence.** `zeroconnect/db.py` manages SQLite transactions, query methods, and upgrades. Read and write operations are safe to call from the UI and worker threads.
- **Metrics.** `zeroconnect/analytics.py` and the UI analytics page calculate summaries over stored outcomes, sizes, timings, and throughput.

The separate peer listener serves both initiating and receiving devices. Discovery advertises participating ZeroConnect instances and provides a candidate address. Manual connect is available when UDP broadcast is unavailable. Worker threads handle network activity independently of Streamlit page reruns.

The runtime bounds queued commands and acquires a profile lock before starting its listener. Each SQLite operation opens a scoped connection in WAL mode. File progress writes are throttled, while terminal transfer states commit immediately. TLS I/O serializes calls to the cryptographic socket and waits for readiness outside the lock.

## Peer and file lifecycle

1. The local person selects a candidate or enters a manual endpoint. TCP and TLS establish the encrypted channel.
2. The application protocol establishes the peer identity and compares it with the local trust record. New peers enter a confirmation state. Messaging and file operations are available to peers with an established session.
3. A sender advertises transfer metadata. The receiving user accepts or rejects the offer. Acceptance causes the sender to transmit bounded file chunks.
4. The receiving side validates length and SHA-256, saves the verified file, records the outcome, and acknowledges completion to the sender.
5. Overview and Analytics read actual session and transfer records. Activity presents operational events. Diagnostics presents listener, discovery, and storage state.

## Browser room

The Streamlit runtime owns the room listener. The host issues a single-use code and approves each join request before the browser can fetch room data. The HTTPS listener serves a dedicated guest interface and never exposes Streamlit administration. The listener carries authenticated call signaling. WebRTC media passes directly between the two browsers, with no cloud service or relay. The local assistant runs through the host's loopback Ollama service and receives material selected by the host. Its output is a private draft until the host shares it.

## Data ownership

Browser room messages, membership, notes, tasks, aggregate telemetry, and call signaling are scoped to the active room. File data is staged in temporary host storage. The host can export a study pack or explicitly save a local room snapshot. Snapshots copy verified room-wide files and rehydrate a new room without prior access credentials. Room data does not enter the direct-peer SQLite history.

SQLite stores settings, peer trust and last-seen information, session records, messages, transfer metadata, and operational events. Files remain in the configured download directory. Identity materials are stored separately under the device profile. Operational events exclude conversation bodies and file contents.

Settings stored in SQLite are scoped to the configured profile. Bootstrapping through the environment chooses the data location and defaults. Listener and discovery changes take effect on restart so Diagnostics can distinguish saved settings from the active listener.
