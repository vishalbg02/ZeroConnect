# Development guide

## Set up Python and run tests

Follow the platform-specific environment setup in the [README](../README.md). Run the following with the virtual environment's Python.

```bash
python -m pip install -r requirements-dev.txt
python -m pip check
python -m compileall -q app.py zeroconnect tests
python -m pytest -o addopts='' -q
```

The unit tests can run separately with `python -m pytest tests/unit`. Run `python -m pytest tests/integration` for isolated local runtimes. Most integration tests disable broadcast and assign separate ephemeral TCP ports.

## Responsibilities

- `app.py` and `zeroconnect/ui/` own Streamlit state, routes, the visual system, and browser widgets.
- `zeroconnect/runtime.py` exposes the operations that page code should call. Keep the cached runtime independent of a Streamlit session.
- `zeroconnect/network/` owns sockets, discovery, peer lifecycle, and protocol interactions.
- `zeroconnect/security/` owns identity material, TLS settings, and framed session primitives.
- `zeroconnect/db.py` owns persistence and schema upgrades. `zeroconnect/analytics.py` provides reusable calculations over recorded data.
- `tests/` covers boundaries and workflow behavior. Use temporary profiles and real loopback sockets where the path matters.

## Configuration

The environment and optional `.env` file supply bootstrap configuration. SQLite stores accepted settings for the selected profile. Overrides in SQLite win on the next startup for supported settings. The active network listener keeps its startup configuration until restart. Keep identity directories, databases, and browser ports separate when running multiple devices locally.

When changing a default setting or protocol version, update `.env.example` and the relevant user instructions. Add regression coverage for persistence and upgrades. The protocol is versioned independently of the application's presentation. Install the same release on both peers when testing.

## Manual browser verification

Use the [testing guide](TESTING.md) for empty-data screens, actual two-peer runs, browser-width checks, and evidence capture. If a browser control accepts untrusted peer text, render that text through native safe widgets or escape it before inserting it into app-owned HTML.

Keep test identities, actual chat content, files, databases, and local configuration out of the commit. Screenshots should come from the actual running app and contain no personal data.
