# Security

Homeward is an **early draft**, provided "as is" without warranty of any kind (see LICENSE).
It has only been tested against mock servers, not on real hardware. **Do not use it for security-critical
functions** (alarm systems, locks you depend on, fire safety). Always keep a mechanical or manufacturer-supported way to open doors.

## Reporting a vulnerability
Please open a private security advisory on GitHub ("Security" tab > "Report a vulnerability") or an issue without exploit details.

## Things to know
- The shared secrets (`talk_secret`, `tv_secret`) must be at least 16 random characters. Send them in the header `X-Homeward-Secret`
  where possible. The `?secret=` fallback for browsers ends up in logs and browser history: use Homeward only inside your home network,
  never expose these addresses to the internet, and do not share logs.
- The Homey app only sends actions from a fixed allow-list, but this is a client-side safeguard: the Home Assistant token you enter
  can do anything its user may do. Use a dedicated Home Assistant user without admin rights for each apartment/Homey.
- The allow-list includes `script.turn_on`, `scene.turn_on` and `lock.unlock`. Anyone who can use the Homey app can trigger them.
- UniFi certificate checks are off by default (`verify_ssl: false`) because consoles use self-signed certificates.
- The demo server is for trying things out on your own computer only. Its token is public (`demo-token`).
