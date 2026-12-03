# Troubleshooting

## A participant cannot open the workspace

Share the full HTTPS invite from **Shared Workspace → People & invite**. The dashboard address beginning with `127.0.0.1` belongs to the host. On a phone, keep Wi-Fi connected if the operating system offers to switch to cellular because the network has no internet.

On the host, open **Friend can’t open the link? → Create connection test link**. Have the other person open the link and press **Confirm connection**. The test lasts five minutes and grants no workspace access.

| What happened | What to check |
| --- | --- |
| A different device confirmed the test | Send that participant a fresh individual invite, then approve their request. |
| A certificate warning appeared | A TLS server responded. Compare the full certificate fingerprint with the host’s value before continuing. |
| A TCP arrival or TLS handshake was observed | Some traffic reached the listener. Only the confirmation using the test link establishes that the testing browser got the page. |
| Brave or Chrome timed out and the host observed no arrival | Compare the complete address and port. Check both devices’ network choice, VPN/proxy settings and the host's inbound firewall rule. Ask campus IT whether that participant can reach the host on TCP 8767 or the configured port. |
| The join page opens but the invite fails | The code may be expired or used. Select **Create invite** and share the new link privately. |

The same Wi-Fi name can serve separate networks or enforce client isolation. Offline collaboration requires a permitted route to the host. An approved lab LAN, local router or hotspot allowing local traffic can provide that route with internet disconnected.

## The host changed networks

When the original address disappears, choose **Move room to current network** if the suggested address belongs to the intended network. To set another address or permitted port, open **Friend can’t open the link? → Change the room address or port**. The workspace retains its contents. Moving can interrupt calls and transfers and changes the browser origin. Share current invites, remove an old membership if its name is in use, and re-share private offers with the returning participant's new entry.

## The host cannot start the workspace

Open **Network options**. Pick this computer's active Wi-Fi or Ethernet IPv4 address and an available port. For a demonstration on one computer, use `127.0.0.1` with separate browser profiles. A second physical device needs the host's reachable LAN address.

On macOS, check Local Network permission and the firewall setting for the Python process. On Windows, check inbound permission on the intended private network profile. On Linux, check the inbound TCP rule for the selected interface and port. Scope any rule to the intended participants or subnet. Leave the Streamlit management port bound to loopback.

## Files, media and updates

- **An upload paused.** Reconnect in the same tab while the workspace is open and reselect the original file. Check the file limit and host free space. Download links are time-limited. Accept the offer and request a fresh link if needed.
- **Calls are unavailable.** Both people must open the browser call interface and permit media access. Check trusted HTTPS, camera/microphone permissions and the direct media path. A reachable chat page alone does not verify that browsers can exchange WebRTC media.
- **Installing an update.** Save any workspace material you want to retain before stopping the host. Update the host code and dependencies, start the application and issue fresh invites. Participants use the host-served interface.
