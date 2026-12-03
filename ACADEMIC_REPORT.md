# ZeroConnect

**A local collaboration and file exchange platform for CHRIST University students**

## Abstract

ZeroConnect lets a study group chat, make calls and exchange coursework on a local network. One student runs the host application. Classmates open a temporary HTTPS invite in a browser and request admission. The workspace can operate on an offline LAN, including a hotspot with a reachable host.

## Introduction and problem statement

Student teams often have a usable local connection when shared internet or cloud storage is unavailable. Requiring each participant to install software adds friction, particularly for phones and lab computers. The practical problem is to admit a group through a browser, protect traffic on the LAN, and make file delivery and connection failures understandable.

## Objectives

Provide individual invitations and host approval, recipient-controlled file exchange, chat, tasks, calls and optional offline document assistance. Use measured activity for analytics. Give the host evidence that a second device reached the workspace when a campus network behaves differently from a private hotspot.

## Proposed system

The host opens **Shared Workspace** in a local dashboard and starts the listener on a chosen network interface. The invitation carries a one-use code. After host approval, each browser receives access to shared material and its authorized file offers. A voice or video call uses local signaling and an accepted WebRTC connection between browsers.

## Methodology

Separate the host dashboard, workspace API, in-memory session state, temporary file storage, optional durable snapshots and participant web interface. Test backend transitions under automated workloads, then exercise complete workflows in isolated browser contexts. Record physical network reachability separately from loopback and browser test results.

## Architecture and implementation

Python and Streamlit provide the local dashboard. A background HTTPS listener uses TLS and a certificate matching the selected address. Bounded file uploads are hashed on the host, and stored bytes are checked before serving a download. SQLite holds host profile settings. Activity counters feed Plotly charts. The optional document assistant retrieves local text excerpts and uses an installed Ollama model on loopback. The host reviews drafts before sharing them. [Architecture](docs/ARCHITECTURE.md)

## Results

A host can open a workspace, issue an invitation and approve a browser participant. The submission includes captures from running workspaces showing admission, conversations, offered files, analytics and calls. The reproducible browser checks also exercise saved-room restoration, file acceptance and call media using simulated devices. [Screenshots](README.md#screenshots) · [Test methods](docs/TESTING.md)

On macOS with Python 3.14.5, 62 automated tests passed. Chrome checked all five dashboard pages at four viewport widths. The participant workflow passed against both loopback and the Mac’s local IPv4 address with external browser requests blocked. Voice, video, screen sharing with a test canvas, and three-person group voice passed in separate Chrome contexts on the same Mac. A fresh Python environment also installed the runtime dependencies from a local wheelhouse with package indexes disabled.

During a reported campus trial, the host could serve the HTTPS page locally while the participant's browser timed out. The participant also reported a timeout on the port used by an earlier desktop implementation. The temporary alternate-port listener recorded the local check and no connection from another address. This establishes a failed campus attempt. Isolating the responsible network or endpoint policy requires evidence from the participant’s path.

## Limitations

All participants need a permitted route to the host. Calls additionally need trusted HTTPS, browser permissions and a direct media path. The host can access workspace data on its computer. A saved snapshot contains selected durable material. Temporary membership, activity counters and ongoing transfers do not survive closing the workspace.

## Conclusion and future scope

One host installation can support a study group on browsers using a reachable offline LAN. The next validation step is a physical matrix covering campus network segments, phone browsers and operating-system permission prompts, including real calls and file downloads on each intended network.
