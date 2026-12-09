"""Apple Home: eigene Türklingel mit Kamera, Mikrofon UND Lautsprecher.

Nutzt HAP-python und ffmpeg, die beide in Home Assistant fest enthalten sind
(die eingebaute HomeKit Bridge verwendet dieselben Teile). Die eingebaute HomeKit Bridge
kann keinen Ton zurück zur Tür schicken; dieser Baustein ergänzt genau das.
Nicht mit echten Geräten getestet.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Awaitable, Callable, Dict, Optional

from .talk import HAP_OPUS, iphone_to_door_cmd, door_to_iphone_cmd, pt_to_int, return_sdp

_LOGGER = logging.getLogger(__name__)


def build_accessory_class():
    """Klasse erst bei Bedarf bauen, damit die Tests ohne HAP-python laufen."""
    from pyhap.accessory import Accessory  # noqa: F401  (in Home Assistant enthalten)
    from pyhap.camera import Camera

    class HomewardDoorCamera(Camera):
        category = 18   # HomeKit-Kategorie "Video-Türklingel"

        def __init__(self, options: Dict, driver, name: str, ffmpeg: str, source: Callable[[], Awaitable[str]],
                     talkback: Callable[[], Awaitable], snapshot: Callable[[int], Awaitable[bytes]]):
            super().__init__(options, driver, name)
            self._ffmpeg = ffmpeg
            self._source = source
            self._talkback = talkback
            self._snapshot = snapshot
            self._procs: Dict = {}
            spk = self.add_preload_service("Speaker", ["Volume"])
            spk.configure_char("Mute", value=False)
            spk.configure_char("Volume", value=100)
            bell = self.add_preload_service("Doorbell")
            self._bell = bell.configure_char("ProgrammableSwitchEvent")
            self.set_primary_service(bell)

        def ring(self) -> None:
            self._bell.set_value(0)   # 0 = einmal gedrückt

        async def async_get_snapshot(self, image_size):  # von HAP-python aufgerufen
            return await self._snapshot(int(image_size.get("image-width", 640)))

        async def start_stream(self, session_info, stream_config) -> bool:
            sid = session_info["id"]
            try:
                src = await self._source()
                cfg = dict(stream_config)
                cfg["v_payload_type"] = pt_to_int(cfg.get("v_payload_type", 99))
                cfg["a_payload_type"] = pt_to_int(cfg.get("a_payload_type", 110))
                video = await asyncio.create_subprocess_exec(
                    *door_to_iphone_cmd(self._ffmpeg, src, cfg),
                    stdin=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE)
                self._procs[sid] = [video]
                # Rückweg: Stimme vom iPhone zur Tür
                if cfg.get("a_port") and cfg.get("a_srtp_key"):
                    ts = await self._talkback()
                    sdp = return_sdp(int(cfg["a_port"]), cfg["a_payload_type"], pt_to_int(cfg.get("a_codec", HAP_OPUS)),
                                     int(cfg.get("a_sample_rate", 24)), cfg["a_srtp_key"])
                    back = await asyncio.create_subprocess_exec(
                        *iphone_to_door_cmd(self._ffmpeg, ts),
                        stdin=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
                    back.stdin.write(sdp.encode())
                    await back.stdin.drain()
                    back.stdin.close()
                    self._procs[sid].append(back)
                return True
            except Exception as err:  # noqa: BLE001
                _LOGGER.error("Homeward Sprechen: Bild/Ton nicht gestartet: %s", err)
                await self.stop_stream(session_info)
                return False

        async def stop_stream(self, session_info) -> None:
            for p in self._procs.pop(session_info["id"], []):
                if p.returncode is None:
                    p.terminate()
                    try:
                        await asyncio.wait_for(p.wait(), 3)
                    except asyncio.TimeoutError:
                        p.kill()

        async def reconfigure_stream(self, session_info, stream_config) -> bool:
            return True

    return HomewardDoorCamera


CAMERA_OPTIONS = {
    "video": {
        "codec": {"profiles": [b"\x00", b"\x01", b"\x02"], "levels": [b"\x00", b"\x01", b"\x02"]},
        "resolutions": [[1920, 1080, 30], [1280, 720, 30], [640, 360, 30], [480, 270, 30], [320, 180, 30]],
    },
    "audio": {"codecs": [{"type": "OPUS", "samplerate": 24}, {"type": "OPUS", "samplerate": 16}]},
    "srtp": True,
}


def camera_options(address: str) -> Dict:
    o = {k: v for k, v in CAMERA_OPTIONS.items()}
    o["address"] = address
    return o

