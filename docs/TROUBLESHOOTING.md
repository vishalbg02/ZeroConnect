# Troubleshooting

## Guest room stops working after switching networks

The guest QR links to the host’s current IPv4 address. If that address disappears, **Guest Session** warns that the old QR cannot reach the room. Select **Move room to current network**, then share the updated QR and verify its certificate fingerprint. If returning guests no longer have browser access on the new address, remove their old entry and invite them again.

If the updated address works on the host but another device on the college Wi-Fi times out, test with both devices on that Wi-Fi and ask campus IT whether the network permits direct connections to the host on TCP 8767. Internet access alone does not establish device-to-device reachability. If the guest sees a certificate warning, the device reached the listener. Check the fingerprint before continuing, and use a browser-trusted certificate for calls.

## Peers do not appear

Check that both devices use the same private IPv4 network and have discovery enabled. Use **Diagnostics** to check the UDP discovery status and port. On campus or guest Wi-Fi, access points may suppress broadcasts or isolate clients. Try a manual connection to the other computer's private IPv4 address and active TCP port. When manual connection is also blocked, try another private LAN or hotspot.

## Manual connection fails

Confirm the second app has initialized by opening its browser URL. Check its active TCP port in **Diagnostics** and allow that port through the host firewall on the intended private network. Use the current private IPv4 address rather than a public address. When running two instances on the same host, check that each has its own data directory and peer and browser ports.

## A peer is waiting for approval

Open **Peers** on both devices. Compare the full fingerprint shown on each pending request with the value independently shared from the other device's **Diagnostics**, then choose **Trust fingerprint**. Both peers must approve first contact for messages and files to become available.

## An identity fingerprint changed

Disconnect and confirm that the address, TCP port, and other device are correct. Compare the new fingerprint through a trusted independent channel before taking further action. A different data profile or re-created identity key can legitimately produce a different fingerprint. The existing local trust record should be preserved until you can verify the change.

## The browser or listener port is in use

Streamlit's browser port and the peer TCP port are separate. Change the browser port with `--server.port 8502`. To change the peer port, free the configured port or use a profile with an available bootstrap port, update **Settings**, and restart. Saved profile settings have priority over the bootstrap environment for supported preferences.

## A transfer does not complete

Check that both peers are connected and that the recipient accepted the offer. Check the recipient's size limit, writable download directory, and available storage. The download directory needs a filesystem that supports hard links, such as APFS, NTFS, or ext4. Try a download directory on the internal drive if an external drive rejects the final save. An interrupted transfer or failed integrity check should appear in transfer history. Re-offer the file after resolving the cause. The receiver preserves pre-existing files by choosing another filename on collision.

## After updating the application

Install the same release on both computers. Peer protocol version 2 is incompatible with version 1. Existing local profile data and identity material remain available to the updated app. Back up the data directory before upgrading a profile you need to retain. Backups created with an earlier release can retain legacy operational payloads.
