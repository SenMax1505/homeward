# Homeward

Use Home Assistant as the single hub ("channel manager") for your home. Every device talks to Home Assistant;
Home Assistant shares them with Apple Home (built-in HomeKit Bridge) and Homey (the Homeward Homey app).
Works with any device Home Assistant supports, including devices you add later.

**Status: early draft, provided as is, no warranty, not for security-critical use (see SECURITY.md).** Tested only against mock servers (automated tests, see folders), not yet on real hardware.

## Parts
| Folder | What it does |
|---|---|
| `homey-app/` | Homey Pro app, no third-party packages. Talks only to the Home Assistant address you enter. Reads states, writes only a fixed allow-list of actions. 11 device groups, camera snapshots. Passes `homey app validate` at levels debug, publish and verified (replace the placeholder support URLs in `app.json` first). |
| `homey-app` driver "Heliotherm" | Reads a Heliotherm heat pump directly over Modbus TCP via the RCG X gateway (no Home Assistant needed). Read-only. Registers from the Heliotherm RCG X manual. |
| `homey-app` driver "Alpitronic" | Reads an Alpitronic Hypercharger directly over Modbus TCP (state, power, voltage, current, session energy, car charge level). Read-only. Registers taken from the open-source OpenEMS driver, not from the manufacturer: verify against the Alpitronic documentation. |
| `homey-app` driver "Fronius" | Reads a Fronius inverter through the local Solar API (production, grid, house consumption, battery power and charge level, energy). Read-only. Signs follow open projects; the manufacturer document could not be retrieved. |
| `homeassistant/custom_components/homeward_heating` | Local heating schedules, away mode, open-window setback, manual override until next schedule point. |
| `homeassistant/custom_components/homeward_energy` | Surplus charging for a wallbox and a DC fast charger (up to 50 kW), nine charge modes (solar only, battery only, grid only, anywhere, eco, tariff, full by time, ...), connection-limit protection, heat pump boost. |
| `homeassistant/custom_components/homeward_pool` | Pump, heating, lift floor and light. |
| `homeassistant/custom_components/homeward_doorbell` | Several bell buttons (one per apartment) at one shared door: only that apartment is notified (phone notification with camera image and "Open" / "Next door" buttons, HomePod announcement, light flash, indoor screen, Apple Home doorbell via HomeKit Bridge, Homey via the Homeward app). Optional description of the visitor through Home Assistant's built-in AI Task (e.g. a local model). Tested in simulation only. |
| `homeassistant/custom_components/homeward_intercom` | Two-way talk with the door. Apple Home: own video-doorbell accessory with camera, microphone **and speaker** (talk button), built on HAP-python and ffmpeg that ship with Home Assistant. Homey and browsers: websocket that takes phone-microphone audio. Audio goes to the door through the official UniFi Protect Integration API (talkback session). Tested with simulations, including real ffmpeg SRTP round trips; not with real devices. |
| `homeassistant/custom_components/homeward_bticino` | BTicino Classe 100X/300X door entry through the Netatmo cloud: ring event (with snapshot), door unlock, staircase light. Talking between indoor and outdoor station stays local on the BTicino bus. No official API; no app credentials are shipped, they are configured by the user. Tested in simulation only. |
| `homeassistant/custom_components/homeward_tv` | Watch the channels of a network TV receiver (SAT>IP, antenna and satellite) in any browser at home: channel list, search by number or name, HLS for Apple devices, fragmented MP4 for desktop browsers. Tested with a generated test channel and real ffmpeg. |
| `homey-app` widget "Door talk" | Camera picture, hold-to-talk with the phone microphone, open button, next door. Needs Homey 12.3+; whether the Homey app grants microphone access to widgets is not documented and must be tested on a real Homey. |
| `homeassistant/custom_components/homeward_setup` | Setup helper: sorts all devices (light, covers, heating, doors, security ...), plans one Apple Home bridge per group (under 150 devices each), creates KNX devices from an ETS group-address export (CSV) by naming rules, detects UniFi and suggests doors for the doorbell. Needs a person for pairing codes, UniFi credentials and the Homey token. |
| `homeassistant/packages/` | Example YAML: doors, doorbell with camera image and "open door" button, elevator calls, window summary, charge-mode helpers, Modbus examples. Replace everything in CAPITAL LETTERS. |

## Install
- **Home Assistant:** copy `custom_components/homeward_*` to `/config/custom_components/`, copy the wanted files from `packages/` to `/config/packages/`
  (with `homeassistant: packages: !include_dir_named packages` in `configuration.yaml`), check the configuration, restart.
- **Homey Pro:** Node.js 24+, then `npm install --global homey`, `homey login`, `homey select`, and in `homey-app`: `homey app run` (test) or `homey app install`.
  Open the app settings and enter the Home Assistant URL and a long-lived access token (best for a non-admin user).

## Safety
- The Homey app never sends anything to the internet. It only talks to your Home Assistant.
- Allowed Home Assistant actions are a fixed list; alarm panels are display-only.
- Modbus examples (heat pump, charger) override device logic: check the manufacturer documents before use.

## Tests
`homey-app`: `NODE_PATH=test/stubs node --test test/*.test.js`. `homeassistant`: `python tests/test_energy.py` (and the other `tests/test_*.py`).

## Privacy
No data is collected.

## Licence
MIT, see `LICENSE`.
