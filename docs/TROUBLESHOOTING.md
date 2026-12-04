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

If both computers have a spare Ethernet adapter and campus rules allow it, connect the adapters with an Ethernet cable. Once both adapters show an IPv4 address on the same subnet, select the host Ethernet adapter under **Change the room address or port**. The computers can keep their campus Wi-Fi up while the browser workspace uses the separate cable.

### Isolate a Windows browser timeout

Use the address and port shown on the host dashboard. If the room uses a custom port, keep it in the link. Under **Friend can’t open the link? → Windows TCP check**, copy the command into PowerShell on the Windows device. For example, a host listening at `https://192.168.1.25:8768/` uses:

```powershell
Test-NetConnection 192.168.1.25 -Port 8768
```

Wait for the final `TcpTestSucceeded` line. A missing ICMP echo reply by itself says nothing about the specific HTTPS port.

- **`TcpTestSucceeded : False`** means Windows could not open that TCP connection. If the host’s HTTPS page loads locally, ask campus IT to check client-to-client routing and policy for that address and port. Share the failed IP, port, and time, without the invite code.
- **`TcpTestSucceeded : True`** means Windows reached the TCP port. Open the full HTTPS link directly to separate a browser or certificate issue from the network path.

## The host changed networks

When the original address disappears, the host dashboard hides the unusable QR and invite. Choose **Move room to current network** if the suggested address belongs to the intended network. To set another address or permitted port, open **Friend can’t open the link? → Change the room address or port**. The workspace retains its contents. Moving can interrupt calls and transfers and changes the browser origin. Share current invites, remove an old membership if its name is in use, and re-share private offers with the returning participant's new entry.

## The host cannot start the workspace

Open **Network options**. Pick this computer's active Wi-Fi or Ethernet IPv4 address and an available port. For a demonstration on one computer, use `127.0.0.1` with separate browser profiles. A second physical device needs the host's reachable LAN address.

On macOS, check Local Network permission and the firewall setting for the Python process. On Windows, check inbound permission on the intended private network profile. On Linux, check the inbound TCP rule for the selected interface and port. Scope any rule to the intended participants or subnet. Leave the Streamlit management port bound to loopback.

## Files, media and updates

- **An upload paused.** Reconnect in the same tab while the workspace is open and reselect the original file. Check the file limit and host free space. Download links are time-limited. Accept the offer and request a fresh link if needed.
- **Calls are unavailable.** Both people must open the browser call interface and permit media access. Check trusted HTTPS, camera/microphone permissions and the direct media path. A reachable chat page alone does not verify that browsers can exchange WebRTC media.
- **Installing an update.** Save any workspace material you want to retain before stopping the host. Update the host code and dependencies, start the application and issue fresh invites. Participants use the host-served interface.
