# Development

Start from the [host installation](../README.md#install-and-run). Install the development requirements before running checks.

```bash
python -m pip install -r requirements-dev.txt
python -m pip check
python -m pytest -o addopts='' -q
```

## Code boundaries

- `app.py` owns navigation and the cached runtime. Keep the host dashboard on loopback. Participant browsers communicate only with the workspace HTTPS listener.
- `zeroconnect/guest/` owns room state, file staging, consent, calls, snapshots, metrics and local AI. Keep host-only operations out of participant APIs.
- `zeroconnect/guest/web/` contains local HTML, CSS and JavaScript for participants. Avoid external scripts, fonts or media services when changing these screens.
- `zeroconnect/ui/` renders the host interface from runtime state. Treat approval changes, workspace closure and expired invites as normal events between reruns.
- `zeroconnect/db.py` manages profile SQLite data and schema upgrades. Use temporary profiles when exercising app startup or persistence in tests.
- `tests/` contains historical protocol regressions, current workspace tests and browser journeys. Keep local keys, real invitations, personal messages, downloaded files and profile data outside Git.

The active workspace's analytics come from its content-free event counters. For a fresh capture, create an isolated room and perform the actual activity. The browser harnesses can generate reproducible screenshots. [Testing and screenshots](TESTING.md)
