"""Homeward Sprechen: reine Hilfen ohne Home Assistant (testbar).

Weg der Stimme zur Tür (offizielle UniFi-Protect-Schnittstelle "Integration API"):
  1. POST /proxy/protect/integration/v1/cameras/{id}/talkback-session (Kopfzeile X-API-KEY)
  2. Antwort: url (rtp://... oder udp://...), codec (aac | opus | vorbis), samplingRate, bitsPerSample
  3. ffmpeg wandelt den Ton (vom iPhone oder vom Handy-Mikrofon) und schickt ihn an diese url.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional
from urllib.parse import urlparse

TALKBACK_PATH = "/proxy/protect/integration/v1/cameras/{camera_id}/talkback-session"
CAMERAS_PATH = "/proxy/protect/integration/v1/cameras"
DEFAULT_TALKBACK_PORT = 7004

# Ausgabe je Codec, wie UniFi sie erwartet: (ffmpeg-Encoder, Container)
CODECS = {
    "aac": ("aac", "adts"),
    "opus": ("libopus", "rtp"),
    "vorbis": ("libvorbis", "ogg"),
}

# HomeKit-Audiocodes (HAP): 2 = AAC-ELD, 3 = Opus
HAP_OPUS = 3
HAP_AAC_ELD = 2


@dataclass
class TalkbackSession:
    url: str
    codec: str
    sampling_rate: int
    bits_per_sample: int = 16


def parse_session(data: Dict) -> TalkbackSession:
    if not isinstance(data, dict):
        raise ValueError("Antwort von UniFi ist leer")
    url = str(data.get("url") or "")
    codec = str(data.get("codec") or "").lower()
    if not url:
        raise ValueError("UniFi liefert keine Adresse für den Ton")
    if codec not in CODECS:
        raise ValueError(f"Ton-Format '{codec}' wird nicht unterstützt")
    u = urlparse(url)
    if u.scheme not in ("rtp", "udp"):
        raise ValueError(f"Unerwartete Adresse: {url}")
    if not u.port:
        url = f"{u.scheme}://{u.hostname}:{DEFAULT_TALKBACK_PORT}"
    rate = int(data.get("samplingRate") or 16000)
    return TalkbackSession(url=url, codec=codec, sampling_rate=rate, bits_per_sample=int(data.get("bitsPerSample") or 16))


def find_camera_id(cameras: List[Dict], name_or_id: str) -> Optional[str]:
    """Kamera über ihre UniFi-ID oder ihren Namen finden (Groß-/Kleinschreibung egal)."""
    for c in cameras or []:
        if str(c.get("id")) == name_or_id:
            return str(c["id"])
    low = name_or_id.strip().lower()
    for c in cameras or []:
        if str(c.get("name", "")).strip().lower() == low:
            return str(c["id"])
    return None


def output_args(ts: TalkbackSession) -> List[str]:
    enc, fmt = CODECS[ts.codec]
    args = ["-vn", "-c:a", enc, "-ar", str(ts.sampling_rate), "-ac", "1"]
    if ts.codec == "aac":
        args += ["-b:a", "32k"]
    if ts.codec == "opus":
        args += ["-application", "voip", "-b:a", "24k"]
    return args + ["-f", fmt, ts.url]


def pcm_to_door_cmd(ffmpeg: str, ts: TalkbackSession, in_rate: int = 16000) -> List[str]:
    """Handy-Mikrofon (rohes PCM 16 Bit, mono) über die Standardeingabe -> Tür."""
    return [ffmpeg, "-hide_banner", "-loglevel", "error", "-f", "s16le", "-ar", str(in_rate), "-ac", "1",
            "-i", "pipe:0"] + output_args(ts)


def return_sdp(a_port: int, a_pt: int, a_codec: int, a_sample_rate_khz: int, a_srtp_key: str) -> str:
    """Beschreibung des Tons, den das iPhone zurückschickt (Taste "Sprechen" in Apple Home)."""
    if a_codec == HAP_OPUS:
        rtpmap = f"a=rtpmap:{a_pt} opus/48000/2"
        fmtp = ""
    elif a_codec == HAP_AAC_ELD:
        rate = a_sample_rate_khz * 1000
        rtpmap = f"a=rtpmap:{a_pt} MPEG4-GENERIC/{rate}/1"
        fmtp = (f"a=fmtp:{a_pt} profile-level-id=1;mode=AAC-hbr;sizelength=13;indexlength=3;"
                "indexdeltalength=3;config=F8F0212C00BC00\r\n")
    else:
        raise ValueError("Unbekannter Ton-Codec von Apple Home")
    return ("v=0\r\n"
            "o=- 0 0 IN IP4 127.0.0.1\r\n"
            "s=Homeward Sprechen\r\n"
            "c=IN IP4 0.0.0.0\r\n"
            "t=0 0\r\n"
            f"m=audio {a_port} RTP/AVP {a_pt}\r\n"
            "b=AS:24\r\n"
            f"{rtpmap}\r\n"
            f"{fmtp}"
            f"a=crypto:1 AES_CM_128_HMAC_SHA1_80 inline:{a_srtp_key}\r\n")


def iphone_to_door_cmd(ffmpeg: str, ts: TalkbackSession) -> List[str]:
    """Ton vom iPhone (SRTP, Beschreibung über Standardeingabe) -> Tür."""
    return [ffmpeg, "-hide_banner", "-loglevel", "error",
            "-protocol_whitelist", "pipe,udp,rtp,file,crypto", "-f", "sdp", "-i", "pipe:0"] + output_args(ts)


def door_to_iphone_cmd(ffmpeg: str, source: str, cfg: Dict) -> List[str]:
    """Bild und Ton der Türkamera -> iPhone (wie die HomeKit Bridge von Home Assistant)."""
    addr = cfg["address"]
    cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-rtsp_transport", "tcp", "-i", source,
           "-map", "0:v:0", "-an", "-c:v", "libx264", "-preset", "ultrafast", "-tune", "zerolatency",
           "-pix_fmt", "yuvj420p", "-profile:v", "high", "-r", str(cfg.get("fps", 30)),
           "-vf", f"scale={cfg.get('width', 1280)}:{cfg.get('height', 720)}",
           "-b:v", f"{cfg.get('v_max_bitrate', 299)}k", "-bufsize", f"{cfg.get('v_max_bitrate', 299)}k",
           "-maxrate", f"{cfg.get('v_max_bitrate', 299)}k",
           "-payload_type", str(cfg.get("v_payload_type", 99)), "-ssrc", str(cfg["v_ssrc"]),
           "-f", "rtp", "-srtp_out_suite", "AES_CM_128_HMAC_SHA1_80", "-srtp_out_params", cfg["v_srtp_key"],
           f"srtp://{addr}:{cfg['v_port']}?rtcpport={cfg['v_port']}&localrtcpport={cfg['v_port']}&pkt_size=1316"]
    if cfg.get("a_port"):
        cmd += ["-map", "0:a:0?", "-vn", "-c:a", "libopus", "-application", "lowdelay",
                "-ac", "1", "-ar", f"{cfg.get('a_sample_rate', 24)}k", "-b:a", f"{cfg.get('a_max_bitrate', 24)}k",
                "-payload_type", str(cfg.get("a_payload_type", 110)), "-ssrc", str(cfg["a_ssrc"]),
                "-f", "rtp", "-srtp_out_suite", "AES_CM_128_HMAC_SHA1_80", "-srtp_out_params", cfg["a_srtp_key"],
                # kein localrtcpport: diesen Anschluss braucht der Rückweg (iPhone -> Tür)
                f"srtp://{addr}:{cfg['a_port']}?rtcpport={cfg['a_port']}&pkt_size=188"]
    return cmd


def pt_to_int(v) -> int:
    """HAP liefert Payload-Typ manchmal als Bytes."""
    if isinstance(v, (bytes, bytearray)):
        return v[0]
    return int(v)
