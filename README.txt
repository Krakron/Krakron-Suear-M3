KRAKRON  /  SUEAR M3
Windows viewer 1.0

First run

1. Close the old viewer and the Suear phone app. Turn the camera on.
2. Connect Wi-Fi 2 to the camera's Suear-M3 network. Your other adapter
   can stay connected to the internet.
3. Right-click the ZIP and choose Extract All. Open the extracted folder
   and double-click Start Suear.cmd. Leave the command window open.
4. A browser tab opens automatically. Allow about 30 seconds after the
   camera is identified. If the browser does not open, copy the entire
   address from the command window into Edge, Chrome or Brave.

If nothing appears

- If the viewer asks for Wi-Fi, check the camera power and connection,
  then press Retry. The adapter lookup runs again.
- If you see the model but no video, wait for the connection check to
  finish. Click Copy diagnostics and paste that text into the chat.
  This includes the adapter name, local address, model, firmware, battery,
  port numbers and counters. It excludes photos, the serial number, network
  name, and the private browser address. You can review the text first.
- A device reply confirms the camera answered. An acknowledgment alone
  does not show that the camera sent video. The packet count tracks data
  delivered to this program. A count of zero cannot tell us whether the
  camera stayed silent, sent to a different port or met a network filter.
- Keep the firewall on. The viewer does not edit your firewall or routes.
- If the command window shows a Python error, keep just that error text.
  Omit the private browser address from anything you share.

Controls and privacy

Rotate and Mirror change the display. Save photo downloads the original
JPEG without rotation or mirroring. Esc exits full screen. Use Stop viewer
or close the command window to quit. Closing a tab alone leaves the viewer
running. Turn off the camera when you finish. Some camera firmware may
keep sending after the viewer closes.

The viewer uses the Python installation on your PC (3.10 or later) and
Windows PowerShell. It needs no additional packages, administrator access
or copy of the old viewer. Keep the extracted files together. The viewer
uses a temporary 127.0.0.1 address and a new private path each time. It
keeps frames in memory and makes no cloud requests or automatic recordings.

How this version works

Windows identifies a Suear connection by network profile or falls back to
the previously confirmed Wi-Fi 2 address 192.168.1.100. The receiver binds
the outgoing interface and local address. It checks the model on UDP 10005
before requesting video on UDP 10006. It tries registration with its own
receive port and also listens on the older ports 22785 and 22789 when free.
A single receiver shares the most recent complete JPEG with each open tab.
This client does not modify camera settings or firmware.

Tested with simulated UDP camera traffic and FFmpeg, including packet
loss, reordering, and streaming to two clients. Live video confirmed on
Windows with a YPC BK7231U-XRH-M3 running firmware V10.

Protocol references

https://github.com/davidyen1124/suear-mjpeg-over-adb/blob/main/PROTOCOL.md
https://github.com/SeanPesce/Suear-Web-Viewer/blob/main/suear_mirror.py
https://github.com/SeanPesce/Suear-Web-Viewer/blob/main/suear_struct.py

License

Copyright (C) 2026 Krakron

Krakron Suear M3 Viewer is free software. You may redistribute it and
modify it under the GNU General Public License, version 3 only
(GPL-3.0-only), as published by the Free Software Foundation.

The software comes without any warranty, including the implied warranties
of merchantability and fitness for a particular purpose. See the included
LICENSE file for the full terms.
