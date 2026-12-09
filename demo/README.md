# Homeward demo

A tiny imitation of Home Assistant with fake devices (lights, blinds, lock, doorbell, camera, sensors, heating, alarm display, vacuum, scripts).
Use it to try the Homey app before you own real devices. No third-party packages.

1. `node demo/demo-server.js` (or double-click `Demo starten.bat` on Windows). It prints the address.
2. Install the Homey app (`homey app run` in `homey-app`).
3. In the Homey app settings enter `http://<IP of the PC>:8123` and the token `demo-token`, press "Test connection".
4. Add devices through the Homeward device groups. Open `http://<IP>:8123/` in a browser to ring the doorbell or toggle the window.

The demo only answers on your local network. Do not expose it to the internet.
