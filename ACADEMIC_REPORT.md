# ZeroConnect

## Abstract

ZeroConnect is a local-first peer collaboration and file exchange platform for students. Each participating device runs a browser-based Streamlit application with a background networking runtime. Devices discover one another on a local network, authenticate peer identities, exchange messages, and transfer files directly while persisting operational records in SQLite.

## Introduction

Students often need to exchange coursework and coordinate in spaces where cloud services are inconvenient or restricted. ZeroConnect explores a direct peer workflow that keeps transfer data on participating devices and presents a simple operational dashboard.

## Problem statement

Common file-sharing tools require accounts, internet access, or third-party storage. A local peer workflow must still handle discovery, authentication, input validation, transfer integrity, persistence, and usability.

## Objectives

- Discover participating peers on a local network.
- Establish authenticated encrypted sessions.
- Exchange messages and files directly.
- Verify file integrity with SHA-256.
- Persist real operational metrics.
- Provide a polished browser-based interface.

## Proposed system

The system uses Streamlit for presentation, a long-lived Python runtime for network operations, SQLite for local persistence, and Python TLS plus certificate fingerprints for authenticated transport. The UI renders real records from the runtime and database.

## Methodology

The implementation separates UI, services, networking, security, storage, and analytics. Unit tests cover deterministic helpers. Integration tests use two independent local runtimes to exercise connection, messaging, file transfer, persistence, and shutdown paths.

## Architecture

The Streamlit process owns one cached runtime. The runtime starts discovery and a TCP listener in the background. Peer commands are validated, recorded, and dispatched to the network layer. Transfer completion requires matching SHA-256 values before a record is marked successful.

## Technology stack

Python, Streamlit, SQLite, Pandas, NumPy, Plotly, Cryptography, asyncio, sockets, and Pytest.

## Implementation

The application includes six navigation areas covering overview metrics, peers, messages, transfers, analytics, and settings. Persistent records include peers, sessions, messages, transfers, and operational events.

## Testing and results

The automated suite completed with 16 passing tests in the macOS submission environment. This includes unit coverage for configuration, persistence, protocol validation, identity helpers, file safety, analytics, messaging, and transfer validation, plus two-runtime integration coverage for secure connection, messaging, reconnect, file acceptance, SHA-256 verification, and persistence. A Streamlit smoke test also started the application successfully and loaded the six navigation sections in a browser.

## Limitations

The MVP targets direct local-network communication. It does not provide internet NAT traversal, a relay service, group messaging, offline delivery, or resumable transfers. Cross-platform instructions are provided, while direct execution verification depends on the available operating systems.

## Conclusion

ZeroConnect demonstrates a focused local peer workflow that combines authenticated communication, integrity-checked file transfer, operational persistence, and a professional browser interface.

## Future scope

Future work can add resumable transfers, group sessions, stronger out-of-band identity verification, optional relays, and broader platform automation.
