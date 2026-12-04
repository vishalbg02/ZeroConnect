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

### Use a Windows hotspot with a Mac host

Where network policy permits it, turn on **Settings → Network & internet → Mobile hotspot** on Windows and choose **Share over Wi-Fi**. Connect the Mac to the network shown there. Windows can stay connected to its upstream network while hosting the hotspot. [Microsoft’s hotspot setup](https://support.microsoft.com/en-us/windows/experience/connectivity-networking/use-your-windows-device-as-a-mobile-hotspot)

On the Mac, open **Use another network**, select the Mac’s new hotspot address, and select **Move workspace**. Send a fresh invite to the Windows browser. Local workspace traffic uses the hotspot link between the devices.

### Connect the Mac and Windows device directly

If campus rules allow a direct cable between your own devices and both computers have Ethernet adapters, connect them to each other. Leave Wi-Fi connected if you still need it for campus resources. [Apple’s direct Ethernet guide](https://support.apple.com/en-am/guide/mac-help/mchlp1660/mac)

1. Check the IPv4 address on each Ethernet adapter. If both adapters have an address beginning with `169.254.`, use those addresses. If neither adapter gets an address, set the **Ethernet adapters** to two unused addresses on the same private subnet, for example `192.168.77.1` on the Mac and `192.168.77.2` on Windows, each with mask `255.255.255.0` and no default gateway or DNS. Choose a subnet that your Wi-Fi and VPN do not use. [Mac TCP/IP settings](https://support.apple.com/en-ie/guide/mac-help/mh141292/27/mac/27) · [Windows TCP/IP settings](https://support.microsoft.com/en-gb/windows/experience/connectivity-networking/essential-network-settings-and-tasks-in-windows)
2. On the host, open **Use another network**, choose the Ethernet address, and select **Move workspace**. If you just connected the cable, select **Refresh network list**. Enter the address manually if no adapter picker is shown.
3. Send the connection test from **Friend can’t open the link?**. Once Windows reaches it, issue a fresh invite and approve the participant. The guest continues to use their browser.

### Isolate a Windows browser timeout

Use the address and port shown on the host dashboard. If the room uses a custom port, keep it in the link. Under **Friend can’t open the link? → Windows connection check**, copy the command into PowerShell on the Windows device. For example, a host listening at `https://192.168.1.25:8768/` uses:

```powershell
curl.exe --noproxy "*" --connect-timeout 5 --max-time 8 -o NUL -v https://192.168.1.25:8768/
```

- **Timeout before a TCP connection** means the Windows device did not reach the workspace port. Repeat from another device on the same Wi-Fi to distinguish one device’s policy from a shared network problem.
- **Certificate error after connecting** means the port is reachable. Verify the fingerprint using the host dashboard, or ask the administrator to provide a browser-trusted certificate when required.

### Managed Wi-Fi and Sophos

Sophos Wireless can isolate guests or assign devices on the same Wi-Fi name to different VLANs. Windows endpoint policies can also affect connectivity. An earlier Windows-to-Windows success shows that those devices could reach each other at that time. Use the current device pair and workspace port when reproducing the issue. [Sophos wireless settings](https://docs.sophos.com/central/customer/help/en-us/ManageYourProducts/Wireless/SSIDs/SSIDAdvanced/index.html)

After running the browser test, copy **Details for campus IT**. Include the Windows device’s Wi-Fi IPv4 address, SSID, and time of the failed attempt. Ask IT to check wireless client isolation, VLAN rules, and whether the destination TCP port is permitted. Sophos Firewall can filter its packet capture by source, destination, and port. [Sophos Firewall diagnostics](https://docs.sophos.com/nsg/Sophos-firewall/23.0/help/en-us/webhelp/onlinehelp/AdministratorHelp/Diagnostics/PacketCapture/index.html)

## The host changed networks

When the original address disappears, the host dashboard hides the unusable QR and invite. Choose **Move room to current network** if the suggested address belongs to the intended network. To set another address or permitted port, open **Use another network**. The workspace retains its contents. Moving can interrupt calls and transfers and changes the browser origin. Share current invites, remove an old membership if its name is in use, and re-share private offers with the returning participant's new entry.

## The host cannot start the workspace

Open **Network options**. Pick this computer's active Wi-Fi or Ethernet IPv4 address and an available port. For a demonstration on one computer, use `127.0.0.1` with separate browser profiles. A second physical device needs the host's reachable LAN address.

On macOS, check Local Network permission and the firewall setting for the Python process. On Windows, check inbound permission on the intended private network profile. On Linux, check the inbound TCP rule for the selected interface and port. Scope any rule to the intended participants or subnet. Leave the Streamlit management port bound to loopback.

## Files, media and updates

- **An upload paused.** Reconnect in the same tab while the workspace is open and reselect the original file. Check the file limit and host free space. Download links are time-limited. Accept the offer and request a fresh link if needed.
- **Calls are unavailable.** Both people must open the browser call interface and permit media access. Check trusted HTTPS, camera/microphone permissions and the direct media path. A reachable chat page alone does not verify that browsers can exchange WebRTC media.
- **Installing an update.** Save any workspace material you want to retain before stopping the host. Update the host code and dependencies, start the application and issue fresh invites. Participants use the host-served interface.
