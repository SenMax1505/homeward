"""Homeward Fernsehen: Senderliste lesen (M3U vom Netzwerk-Empfänger, z. B. SAT>IP), ohne Home Assistant testbar."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import List, Optional
from urllib.parse import urlparse

_ATTR = re.compile(r'([a-zA-Z0-9_-]+)="([^"]*)"')


@dataclass
class Channel:
    number: int
    name: str
    url: str
    group: str = ""
    logo: str = ""


def parse_m3u(text: str, allowed_hosts: Optional[List[str]] = None) -> List[Channel]:
    """Liest eine M3U-Liste. Nur Adressen der erlaubten Empfänger werden übernommen."""
    out: List[Channel] = []
    name, group, logo, num = None, "", "", None
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("#EXTINF"):
            attrs = dict(_ATTR.findall(line))
            name = line.rsplit(",", 1)[-1].strip() if "," in line else attrs.get("tvg-name", "")
            group = attrs.get("group-title", "")
            logo = attrs.get("tvg-logo", "")
            num = attrs.get("tvg-chno")
            continue
        if line.startswith("#"):
            continue
        u = urlparse(line)
        if u.scheme not in ("http", "https", "rtsp", "rtp", "udp"):
            name = None
            continue
        if allowed_hosts is not None and u.hostname not in allowed_hosts:
            name = None
            continue
        number = int(num) if num and str(num).isdigit() else len(out) + 1
        out.append(Channel(number=number, name=name or f"Sender {number}", url=line, group=group, logo=logo))
        name, group, logo, num = None, "", "", None
    used = set()
    for c in out:                      # doppelte Nummern auflösen
        while c.number in used:
            c.number += 1000
        used.add(c.number)
    return sorted(out, key=lambda c: c.number)


def find_channel(channels: List[Channel], query: str) -> Optional[Channel]:
    """Sender über Nummer ("97") oder Name ("KiKA", "rai 1") finden."""
    q = (query or "").strip().lower()
    if not q:
        return None
    if q.isdigit():
        n = int(q)
        return next((c for c in channels if c.number == n), None)
    norm = lambda s: re.sub(r"[^a-z0-9]", "", s.lower())
    nq = norm(q)
    for c in channels:
        if norm(c.name) == nq:
            return c
    starts = [c for c in channels if norm(c.name).startswith(nq)]
    if starts:
        return min(starts, key=lambda c: len(c.name))
    return next((c for c in channels if nq in norm(c.name)), None)


def mp4_cmd(ffmpeg: str, source: str) -> List[str]:
    """Sender als fortlaufendes MP4 auf die Standardausgabe (für Browser am Computer, ohne Zusatz-Programm)."""
    return [ffmpeg, "-hide_banner", "-loglevel", "error", "-fflags", "+genpts", "-i", source,
            "-map", "0:v:0", "-map", "0:a:0?",
            "-c:v", "libx264", "-preset", "veryfast", "-tune", "zerolatency", "-g", "50",
            "-c:a", "aac", "-ac", "2", "-b:a", "128k",
            "-f", "mp4", "-movflags", "frag_keyframe+empty_moov+default_base_moof", "pipe:1"]


def hls_cmd(ffmpeg: str, source: str, out_dir: str, copy_video: bool = True) -> List[str]:
    """Sender in kleine Stücke (HLS) umwandeln, die jeder Browser und jedes iPhone abspielt."""
    v = ["-c:v", "copy"] if copy_video else ["-c:v", "libx264", "-preset", "veryfast", "-tune", "zerolatency"]
    return [ffmpeg, "-hide_banner", "-loglevel", "error", "-fflags", "+genpts", "-i", source,
            "-map", "0:v:0", "-map", "0:a:0?"] + v + [
            "-c:a", "aac", "-ac", "2", "-b:a", "128k",
            "-f", "hls", "-hls_time", "2", "-hls_list_size", "6",
            "-hls_flags", "delete_segments+omit_endlist", f"{out_dir}/index.m3u8"]
