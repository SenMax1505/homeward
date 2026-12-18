<p align="center"><img src="logo/homeward-512.png" alt="Homeward" width="140"></p>

# Homeward

Use Home Assistant as the single hub ("channel manager") for your home. Every device talks to Home Assistant;
Home Assistant shares them with Apple Home (built-in HomeKit Bridge) and Homey (the Homeward Homey app).
Works with any device Home Assistant supports, including devices you add later.

**Status: early draft, provided as is, no warranty, not for security-critical use (see SECURITY.md).** Tested only against mock servers (automated tests, see folders), not yet on real hardware.

## Install (Home Assistant)
Homeward is **one** integration with several parts. Install it with HACS (add this repository as a custom repository, category "Integration") or copy the folder `custom_components/homeward` into the `custom_components` folder of your Home Assistant, then restart.
Switch on only the parts you need in your configuration (a package file per part is in `homeassistant/packages/`):

```yaml
homeward:
  doorbell: {...}   # bells, doors, phone buttons
  intercom: {...}   # talk with the door
  tv: {...}         # TV channels in the browser
  bticino: {...}    # BTicino door entry via the Netatmo cloud
  energy: {...}     # charging with surplus solar power
  heating: {...}    # heating schedules
  pool: {...}       # pool
  setup: {...}      # setup helper: sort devices, plan Apple Home bridges, KNX from an ETS export
```

### Install with HACS, step by step (Deutsch)
Homeward is not in the official HACS list, so add it once by hand:
1. Open HACS, tap the three dots at the top right.
2. Choose "Custom repositories" ("Benutzerdefinierte Repositories").
3. Repository: `https://github.com/SenMax1505/homeward`
4. Type: "Integration", then "Add" ("Hinzufügen").
5. Search for Homeward in the HACS integrations, open it, tap "Download" ("Herunterladen"), restart Home Assistant.

Then put the settings under `homeward:` in your configuration, as shown above. HACS itself is an add-on you install first (`hacs.xyz`); according to the HACS site it is built into Home Assistant from 2026.11 on.

## Parts
| Folder | What it does |
|---|---|
| `homey-app/` | Homey Pro app, no third-party packages. Talks only to the Home Assistant address you enter. Reads states, writes only a fixed allow-list of actions. 11 device groups, camera snapshots. Passes `homey app validate` at levels debug, publish and verified (replace the placeholder support URLs in `app.json` first). |
| `custom_components/homeward/heating` | Local heating schedules, away mode, open-window setback, manual override until next schedule point. |
| `custom_components/homeward/energy` | Surplus charging for a wallbox and a DC fast charger (up to 50 kW), nine charge modes (solar only, battery only, grid only, anywhere, eco, tariff, full by time, ...), connection-limit protection, heat pump boost. |
| `custom_components/homeward/pool` | Pump, heating, lift floor and light. |
| `custom_components/homeward/doorbell` | Several bell buttons (one per apartment) at one shared door: only that apartment is notified (phone notification with camera image and "Open" / "Next door" buttons, HomePod announcement, light flash, indoor screen, Apple Home doorbell via HomeKit Bridge, Homey via the Homeward app). Optional description of the visitor through Home Assistant's built-in AI Task (e.g. a local model). Tested in simulation only. |
| `custom_components/homeward/intercom` | Two-way talk with the door. Apple Home: own video-doorbell accessory with camera, microphone **and speaker** (talk button), built on HAP-python and ffmpeg that ship with Home Assistant. Homey and browsers: websocket that takes phone-microphone audio. Audio goes to the door through the official UniFi Protect Integration API (talkback session). Tested with simulations, including real ffmpeg SRTP round trips; not with real devices. |
| `custom_components/homeward/bticino` | BTicino Classe 100X/300X door entry through the Netatmo cloud: ring event (with snapshot), door unlock, staircase light. Talking between indoor and outdoor station stays local on the BTicino bus. No official API; no app credentials are shipped, they are configured by the user. Tested in simulation only. |
| `custom_components/homeward/tv` | Watch the channels of a network TV receiver (SAT>IP, antenna and satellite) in any browser at home: channel list, search by number or name, HLS for Apple devices, fragmented MP4 for desktop browsers. Tested with a generated test channel and real ffmpeg. |
| `homey-app` widget "Door talk" | Camera picture, hold-to-talk with the phone microphone, open button, next door. Needs Homey 12.3+; whether the Homey app grants microphone access to widgets is not documented and must be tested on a real Homey. |
| `custom_components/homeward/setup` | Setup helper: sorts all devices (light, covers, heating, doors, security ...), plans one Apple Home bridge per group (under 150 devices each), creates KNX devices from an ETS group-address export (CSV) by naming rules, detects UniFi and suggests doors for the doorbell. Needs a person for pairing codes, UniFi credentials and the Homey token. |
| `homeassistant/packages/` | Example YAML: doors, doorbell with camera image and "open door" button, elevator calls, window summary, charge-mode helpers, Modbus examples. Replace everything in CAPITAL LETTERS. |

### New in 1.2.0

Add only the parts you need under `homeward:` (examples in `homeassistant/packages/`):

- `app`: management page "Homeward" in Home Assistant (today, access and persons, plans, systems). Administrators only; it switches nothing by hand.
- `access`: guest codes and persons for your own UniFi Access doors, filtered access history; `see_all` optionally shows everyone.
- `heatplans`: combinable heating plans per area.
- `timers`: run a device for a while, weekly schedules.
- `sirens`: all sirens on and lights blinking on burglary, fire, carbon monoxide, gas or tamper. An addition to certified alarm and smoke detectors, not a replacement.
- `share`: labels to choose which devices a Matter bridge exposes to Apple Home, Google Home or SmartThings.
- `garden`: stops watering and mowers on rain or presence.

These parts have been tested with simulated devices only.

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
