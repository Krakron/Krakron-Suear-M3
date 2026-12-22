# Krakron Suear M3 Viewer

Watch a Suear M3 Wi-Fi inspection camera on a Windows PC. The viewer sends a start request directly to the camera and opens the live video in your browser. You can rotate the image, mirror it, switch to full screen, or save a JPEG.

**Confirmed working on a YPC BK7231U-XRH-M3 running firmware V10.** Other models and firmware versions are unverified.

## Start the viewer

You need Windows, Python 3.10 or newer, and a Wi-Fi adapter. The viewer uses the Python standard library and Windows PowerShell. There are no third-party Python packages to install.

1. Download [Krakron-Suear-M3.zip](https://github.com/Krakron/Krakron-Suear-M3/raw/refs/heads/main/Krakron-Suear-M3.zip) and choose **Extract All**.
2. Close any other camera viewer, including the Suear phone app. Power on the camera.
3. Connect the PC to the camera's **Suear-M3** Wi-Fi network. Windows may report that it has no internet access. A second network adapter can stay connected to the internet.
4. Double-click **Start Suear.cmd** in the extracted folder. Leave the command window open. If the browser does not open automatically, copy the entire address printed in that window.

Click **Stop viewer** to quit, then power off the camera. Closing the browser tab alone leaves the receiver running.

## What to check if video is missing

Allow about 30 seconds after the viewer identifies the camera. Click **Retry** after correcting a connection problem.

| What you see | What to check |
| --- | --- |
| No device replies | Confirm that the PC is connected to the camera's Wi-Fi. Check its power and close any other viewer. |
| Device replies but no video packets | The camera answered the information request. Check whether another client is connected. Keep the firewall enabled. |
| Packets arrive but there are no complete frames | Move closer to the camera. Packet loss or a different image format can prevent playback. |
| Frames arrive but the picture is blank | Try the full address from the command window in a current desktop browser. |

**Copy diagnostics** copies connection details and counters. Review the text before posting it publicly. It can include your adapter name and local IP address. It omits images, the camera serial number, the Wi-Fi network name, and the private viewer URL.

## How it works

The receiver selects a Suear network profile. If Windows cannot identify one, it checks for the original configuration of Wi-Fi 2 at `192.168.1.100`. It binds traffic to that interface so a home router using the same gateway address does not take priority.

The client requests device information over UDP 10005 and video over UDP 10006 at `192.168.1.1`. It registers a receive port and also supports the older fixed ports 22785 and 22789. A single receiver assembles JPEG fragments for all open viewer tabs.

The web server listens only on `127.0.0.1`. Frames stay in memory unless you click **Save photo**, which downloads the original JPEG. Display rotation and mirroring do not change saved images. The viewer does not change firewall rules, network routes, or camera firmware.

## Protocol references

- [Observations on video registration and JPEG fragments](https://github.com/davidyen1124/suear-mjpeg-over-adb/blob/main/PROTOCOL.md)
- [Sean Pesce's Suear Web Viewer](https://github.com/SeanPesce/Suear-Web-Viewer) and [message definitions](https://github.com/SeanPesce/Suear-Web-Viewer/blob/main/suear_struct.py)

This is an independent Windows client. The ZIP includes the tested source files and a copy of the license.

## License

Copyright (C) 2026 Krakron

Krakron Suear M3 Viewer is free software. You may redistribute it and modify it under the [GNU General Public License, version 3 only](LICENSE) (`GPL-3.0-only`), as published by the Free Software Foundation.

The software comes without any warranty, including the implied warranties of merchantability and fitness for a particular purpose. See [LICENSE](LICENSE) for the full terms.
