# Troubleshooting

## No peers are visible

Confirm both devices are on the same private network and that the discovery setting is enabled. Check the diagnostics panel for the selected interface and UDP bind errors. Campus networks may block client-to-client broadcast traffic. Use the peer's private IP address and TCP port in the manual connection form.

## Secure connection fails

Confirm the address and port, then check the host firewall. Review the displayed certificate fingerprint. A changed fingerprint means the saved peer identity no longer matches and requires explicit trust review.

## File transfer is rejected

Check the configured size limit and the available destination storage. A transfer remains failed when the final SHA-256 value does not match the sender's digest.

## Port conflict

Change the network port in Settings, restart the runtime, and allow the new port through the local firewall. Use different ports when two instances run on one computer for integration testing.

## Restarting after a crash

Incomplete transfers are marked failed during startup recovery. The receiving directory is scanned only for ZeroConnect-managed temporary files.
