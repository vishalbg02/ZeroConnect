# Testing guide

Run the automated suite with:

```bash
pytest -q
```

The unit suite covers configuration validation, SQLite persistence, identity and fingerprint helpers, protocol framing, message validation, safe file paths, SHA-256 integrity, and analytics calculations.

The integration suite starts independent runtimes with ephemeral ports. It verifies connection setup, message exchange, file transfer acceptance, hash verification, metrics persistence, reconnect, and shutdown. Network discovery tests may be skipped when the host network does not deliver broadcast packets. Manual connection remains the supported fallback.

The two-runtime integration test uses manual loopback connection because two processes on one macOS host cannot reliably share the same UDP discovery bind port. Discovery parsing and signature validation are covered by unit tests. Cross-device broadcast behavior remains dependent on the local network and firewall.

Before submission, run an application smoke test with:

```bash
streamlit run app.py
```

Then verify the Peers, Messages, File transfers, Analytics, and Settings pages load without exceptions.

The current macOS verification completed with 16 passing automated tests. The Streamlit smoke test started successfully and loaded the Overview navigation shell in a browser.
