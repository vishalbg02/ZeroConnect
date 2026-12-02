# ZeroConnect

**Secure peer-to-peer collaboration and file exchange for CHRIST University students**

## Abstract

ZeroConnect lets students exchange messages and files directly between participating computers on a local network. A browser interface controls a local Python runtime on each device. Device fingerprints establish peer trust, TLS protects the connection, and SHA-256 verifies received files. Local SQLite records support operational analytics and troubleshooting.

## Introduction

Students routinely exchange coursework, reports, and presentation materials. A direct local network can support that exchange when internet access or external storage is inconvenient. A usable implementation still needs to identify peers, verify their identity, request recipient consent, and make exchange failures understandable.

## Problem statement

A student should be able to locate another participating computer and exchange a file without a central storage account. The system must protect traffic in transit, require trust decisions for unknown device keys, and distinguish verified delivery from failed or rejected offers.

## Objectives

- Discover participating devices and support manual IPv4 connection.
- Require verified device identity before messaging and file exchange.
- Let the receiver accept or decline a file offer.
- Verify the received file's exact size and SHA-256 digest.
- Preserve local history and calculate metrics from actual events.
- Provide a browser workspace and practical diagnostics for a two-device demonstration.

## Proposed system

Each computer runs Streamlit and a background peer runtime in the same process. Discovery supplies candidate addresses on the LAN. A direct TLS connection carries messages and file data, with application-level verification of the peer key. Users compare full fingerprints at first contact. Later connections can use the identity saved in the local profile.

A browser room provides a second way to collaborate. One computer hosts the application and approves guests who join from a browser. Participants share messages, notes, tasks, and files. Voice and video use a direct WebRTC connection where the network permits it. An optional local Ollama model can answer document questions from selected excerpts and include source references.

## Methodology

The system separates the browser interface, identity and transport, networking, transfer handling, and local persistence. Tests exercise both deterministic helpers and independent local runtimes. Loopback makes the peer workflow reproducible under test while keeping LAN broadcast and firewall behavior as separate verification concerns.

## Architecture and technology

Python provides thread management and IPv4 sockets. Streamlit renders the interface. The standard `ssl` module provides TLS 1.3 and Cryptography manages per-device Ed25519 identity. SQLite maintains local preferences, peer trust, messages, sessions, transfer records, and operational events. Pandas, NumPy, and Plotly support analysis and presentation. Pytest runs unit and integration tests. [Architecture](docs/ARCHITECTURE.md)

## Implementation

The workspace provides Overview, Peers, Messages, File Transfers, Analytics, Activity, Diagnostics, and Settings. The sender offers a file with metadata. The recipient accepts or rejects it, and a successful exchange records the received size, digest, and timing. Existing files survive filename collisions. Metrics use recorded outcomes and measured timings. Fresh profiles show empty states.

## Testing and results

The automated suite checks configuration, identity, protocol framing, input validation, persistence, and analytics. The loopback tests cover direct TLS sessions, message exchange, file verification, rejection, name collisions, restart, and shutdown. See the [testing guide](docs/TESTING.md) for reproduction steps, browser checks, and platform instructions.

On macOS 27.2.1 (Apple Silicon, Python 3.14.5), the automated suite passed 34 tests in four consecutive runs. Two independent Streamlit processes completed manual connection, two-sided fingerprint approval, bilateral messaging, file rejection, verified file acceptance, and a settings save and reload. An independent SHA-256 calculation matched the original and received copies. All eight pages rendered at 1440, 1024, 768, and 390 CSS pixels without main-content horizontal overflow. Two discovery listeners on the same Mac received each other's signed announcements using the default broadcast address. Cross-device LAN discovery remains unverified.

The 1.1.0 verification passed 41 automated tests and repeated the direct-peer browser workflow. Chrome also exercised browser room approval, two-way chat and file exchange, and upload recovery after a reload. Two Chrome contexts on the same Mac used the private LAN interface to complete voice and video calls with simulated media devices. A locally installed Ollama model answered a document question and returned the corresponding page citation.

## Limitations

The system needs a reachable network path between devices. Broadcast discovery depends on local firewall and access point policy. First-contact identity verification depends on the users independently comparing the fingerprints. The local account can read conversation history and received files.

Windows and Linux are compatibility targets. Their real-device behavior should be verified with the provided checklist. Group messaging and resumable browser transfers are available within a live room. The system requires the room host to remain reachable and provides neither offline delivery nor an internet relay. Call participants need browsers that trust the HTTPS certificate and permit access to their media devices.

## Conclusion

The project demonstrates a direct student collaboration workflow that combines verified device trust, encrypted peer communication, receiver-approved file transfer, integrity checks, and evidence from local records.

## Future scope

Future work can expand physical-device and operating-system testing, simplify first-contact verification, and investigate transfer resume across room restarts and privacy-preserving local history.
