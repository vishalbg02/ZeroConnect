# ZeroConnect

**A local collaboration and file exchange platform for CHRIST University students**

## Abstract

ZeroConnect lets students chat, share files, coordinate tasks, and make browser calls over a local network. One student runs the Python application. Classmates open a QR invite or link in their browsers and request admission. Once the host has installed the software, the workspace can operate without internet access as long as the devices can reach each other on the local network.

## Introduction and problem statement

Students often need to share coursework when internet access or cloud storage is unavailable. Installing an application on every device also slows down workshops, lab sessions, and group meetings. ZeroConnect gives the host a single place to manage access and gives classmates a browser-based way to participate.

## Objectives

- Let one student host and admit others individually through a browser.
- Protect workspace traffic on the local network and check the integrity of files before download.
- Support chat, notes, tasks, file offers, calls, and optional local document assistance.
- Show activity based on real events and help the host diagnose failed connections.

## Proposed system

1. Both devices join a local Wi-Fi network, Ethernet LAN, or hotspot that allows them to communicate. The host runs `python -m streamlit run app.py`.
2. In **Shared Workspace**, the host starts the workspace and shares an individual QR invite or full HTTPS link. The link fills in the code automatically. An optional group prefix keeps the invite recognizable while retaining a random ending.
3. The participant enters a name and requests access. The host checks the request and approves it. Each code can be used once and expires after ten minutes.
4. The group can chat, create notes and tasks, or send file offers. The recipient decides whether to accept a file. The host can save an optional snapshot or export a study pack. [Demonstration guide](README.md#invite-a-classmate)

## Methodology

The project separates the host interface, workspace server, and browser interface. Automated tests check individual rules such as invite expiry and file integrity. Integration tests exercise real HTTPS connections on the same computer. Browser checks cover complete user journeys, and physical-device trials test whether a second computer can reach the workspace on a particular network.

## Architecture and implementation

```mermaid
flowchart LR
    H[Host browser] --> D[Streamlit dashboard]
    D --> R[Python workspace runtime]
    R --> S[(SQLite host settings)]
    R --> F[Working files and optional snapshots]
    P[Participant browser] -->|Local HTTPS| A[Workspace server]
    A --> R
```

### How Streamlit is used

Streamlit builds the host dashboard from Python. It runs at `127.0.0.1:8501`, an address that only the host computer can use. The dashboard opens on **Shared Workspace** and also provides **Overview**, **Analytics**, **Settings**, and **Diagnostics**. `st.Page` and `st.navigation` define those pages. [Host entry point](app.py) · [Streamlit navigation documentation](https://docs.streamlit.io/develop/api-reference/navigation/st.navigation)

Streamlit can rerun the Python page when the host uses a control. `st.cache_resource` keeps one workspace runtime available across those reruns. `st.fragment` refreshes parts of the dashboard, such as join requests and live counts. The background HTTPS listener continues serving participants independently of dashboard refreshes. [Resource caching](https://docs.streamlit.io/develop/api-reference/caching-and-state/st.cache_resource) · [Fragments](https://docs.streamlit.io/develop/api-reference/execution-flow/st.fragment)

### How the browsers communicate

Participants connect to the host’s selected local IPv4 address on TCP port `8767` by default. The workspace server uses Python’s `http.server`, `ssl`, and `threading` to serve its HTML, CSS, JavaScript, and HTTPS API. Chat and file requests go through this server. Calls use the server to exchange setup information, then browsers exchange voice, video, or screen-sharing media directly through WebRTC. The app uses no public STUN or TURN service for call setup or relaying. [Architecture](docs/ARCHITECTURE.md)

### Libraries and tools

| Technology | Role in the project |
| --- | --- |
| Python | Runs the host application. Standard modules provide HTTPS, threading, local files, and SHA-256 hashing. |
| Streamlit | Builds the host dashboard, navigation, controls, and live status displays. |
| Pandas, NumPy, and Plotly | Pandas organizes activity counts into tables. Plotly renders charts. NumPy supports the data libraries. |
| SQLite via `sqlite3` | Stores host profile settings in a local database. |
| Cryptography | Creates the temporary HTTPS certificate and computes its fingerprint for identity checks. |
| psutil | Lists local network adapters and IPv4 addresses so the host can choose the correct connection. |
| qrcode and Pillow | Generate the invite QR image displayed in the host dashboard. |
| python-dotenv | Loads optional host configuration from a local `.env` file. |
| pypdf | Extracts text from PDF files selected for the document library. |
| HTML, CSS, JavaScript, and WebRTC | Provide the participant interface and browser voice, video, and screen sharing. |
| Ollama, Poppler, and Tesseract | Optional host tools. Ollama runs an installed local model. Poppler and Tesseract make text extraction from scanned PDFs possible. |
| pytest, pytest-cov, and Playwright | Support automated tests, optional coverage measurement, and browser checks. |

The Python dependency files list the supported package versions. Prepare the Python packages and any optional model before going offline. [Runtime dependencies](requirements.txt) · [Development dependencies](requirements-dev.txt) · [Offline setup](README.md#install-on-an-offline-host)

### Data, security, and analytics

- **Access.** The workspace uses HTTPS with TLS 1.2 or newer. The host can verify the certificate fingerprint with participants through a trusted channel. A temporary room token grants access only after host approval. The host can revoke it and can read the workspace’s chat and files.
- **Files.** The server limits file and request sizes, sanitizes file names, stages uploaded bytes on the host, and calculates a SHA-256 digest. It checks the stored bytes against the digest before serving an accepted download. A served download records server activity. The participant’s browser controls saving to disk.
- **Storage.** Host settings persist in SQLite. An open workspace keeps membership and activity in memory and holds working files in temporary storage. A snapshot can keep room-wide files, notes, tasks, and optional recent chat. Private offers, access credentials, and live counters are excluded. A restored room issues fresh invites.
- **Analytics.** Live counts come from recorded joins, messages, tasks, downloads, and calls. The host can chart this activity and export aggregate counts as CSV.
- **Local document assistance.** The host can select excerpts from workspace documents and use an installed Ollama model to draft answers or study material. The host reviews the draft and sources before sharing it. [Security](docs/SECURITY.md) · [User guide](docs/USER_GUIDE.md)

## Results

| Check | Observed result |
| --- | --- |
| Automated suite for this submission | **63 tests passed** on macOS with Python 3.14.5. Tests cover invites, admission, file integrity, snapshots, connection checks, and listener moves. |
| Earlier browser checks | Chrome exercised the five host pages at four viewport widths. Participant workflows ran on one Mac with external browser requests blocked. Voice, video, group voice, and screen sharing used controlled media inputs. |
| Earlier offline installation | A fresh Python environment installed the runtime packages from a local wheelhouse with package indexes disabled. |
| Physical Windows and Mac trial | Windows opened the workspace through the Windows Mobile Hotspot, joined after host approval, and sent a message that appeared on the Mac. The host later reported that the workspace also worked on their Wi-Fi. |
| Earlier managed campus Wi-Fi trial | The Mac served the page locally. The Windows connection timed out on multiple ports before HTTPS started. The campus rule responsible for the failed attempt remains unconfirmed. |

The repository includes real screenshots of the host and participant flow and commands for reproducing the browser checks. The CI configuration covers macOS, Windows, and Ubuntu with Python 3.11 and 3.13. [Screenshots](README.md#screenshots) · [Testing](docs/TESTING.md) · [CI configuration](.github/workflows/tests.yml)

## Limitations

Participants need a local network path to the host. Managed Wi-Fi can isolate devices even when they connect to the same network name. When a host changes networks, the workspace can move to the new local address and retain its contents, but participants need fresh links. Browser calls also need trusted HTTPS, device permissions, and a direct media path. [Troubleshooting](docs/TROUBLESHOOTING.md)

The host controls workspace data. Temporary membership, activity counts, and incomplete transfers expire when a workspace closes. Offline AI requires a model already installed on the host and its responses need human review.

## Conclusion and future scope

ZeroConnect supports browser collaboration from one host installation over a reachable local network. The physical-device trial verified browser joining and chat, while automated and browser tests exercised file exchange, session handling, and calls. Further evaluation could measure file delivery and call quality on more phone browsers, physical devices, and campus network segments.
