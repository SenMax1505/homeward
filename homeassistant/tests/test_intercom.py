"""Simulation Homeward Sprechen: UniFi-Talkback, Ton vom Handy und vom iPhone zur Tür."""
import asyncio, math, os, shutil, socket, struct, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))
from custom_components.homeward.intercom import parse_config, secret_ok, PcmBridge
from custom_components.homeward.intercom.protect import ProtectClient
from custom_components.homeward.intercom.talk import (
    parse_session, find_camera_id, output_args, pcm_to_door_cmd, return_sdp, iphone_to_door_cmd,
    door_to_iphone_cmd, pt_to_int, TalkbackSession, HAP_OPUS, HAP_AAC_ELD)

run = lambda c: asyncio.run(c)
FFMPEG = os.environ.get("FFMPEG") or shutil.which("ffmpeg") or r"C:\Program Files\MediathekView\bin\ffmpeg.exe"


class FakeResp:
    def __init__(self, status, data): self.status, self.data = status, data
    async def __aenter__(self): return self
    async def __aexit__(self, *a): return False
    async def json(self): return self.data


class FakeHttp:
    def __init__(self, routes): self.routes, self.seen = routes, []
    def request(self, method, url, headers=None, ssl=None):
        self.seen.append((method, url, dict(headers or {})))
        for (m, suffix), (st, data) in self.routes.items():
            if m == method and url.endswith(suffix):
                return FakeResp(st, data)
        return FakeResp(404, {})


CAMS = [{"id": "abc123", "name": "Haustür"}, {"id": "def456", "name": "Einfahrt"}]


class Talk(unittest.TestCase):
    def test_parse_session(self):
        ts = parse_session({"url": "rtp://10.0.0.5:7004", "codec": "opus", "samplingRate": 24000})
        self.assertEqual((ts.codec, ts.sampling_rate, ts.url), ("opus", 24000, "rtp://10.0.0.5:7004"))
        self.assertEqual(parse_session({"url": "udp://10.0.0.5", "codec": "AAC", "samplingRate": 16000}).url, "udp://10.0.0.5:7004")
        for bad in ({}, {"url": "", "codec": "aac"}, {"url": "rtp://x:1", "codec": "mp3"}, {"url": "http://x", "codec": "aac"}):
            with self.assertRaises(ValueError):
                parse_session(bad)

    def test_find_camera(self):
        self.assertEqual(find_camera_id(CAMS, "haustür "), "abc123")
        self.assertEqual(find_camera_id(CAMS, "def456"), "def456")
        self.assertIsNone(find_camera_id(CAMS, "Garten"))

    def test_output_per_codec(self):
        a = output_args(TalkbackSession("udp://1.2.3.4:7004", "aac", 16000))
        self.assertEqual(a[-3:], ["-f", "adts", "udp://1.2.3.4:7004"])
        o = output_args(TalkbackSession("rtp://1.2.3.4:7004", "opus", 24000))
        self.assertIn("libopus", o); self.assertEqual(o[-3:], ["-f", "rtp", "rtp://1.2.3.4:7004"])
        self.assertIn("ogg", output_args(TalkbackSession("udp://1.2.3.4:7004", "vorbis", 16000)))
        self.assertEqual(output_args(TalkbackSession("udp://h:1", "aac", 16000))[output_args(TalkbackSession("udp://h:1", "aac", 16000)).index("-ac") + 1], "1")

    def test_return_sdp(self):
        s = return_sdp(54321, 110, HAP_OPUS, 24, "S0VZS0VZ")
        self.assertIn("m=audio 54321 RTP/AVP 110", s)
        self.assertIn("a=rtpmap:110 opus/48000/2", s)
        self.assertIn("inline:S0VZS0VZ", s)
        self.assertIn("MPEG4-GENERIC/16000/1", return_sdp(5000, 110, HAP_AAC_ELD, 16, "K"))
        with self.assertRaises(ValueError):
            return_sdp(1, 1, 9, 16, "K")
        self.assertEqual(iphone_to_door_cmd("ff", TalkbackSession("udp://h:7004", "aac", 16000))[4:8], ["-protocol_whitelist", "pipe,udp,rtp,file,crypto", "-f", "sdp"])

    def test_video_cmd_keeps_return_port_free(self):
        cfg = {"address": "192.168.1.50", "v_port": 50000, "v_srtp_key": "VK", "v_ssrc": 1, "a_port": 50002,
               "a_srtp_key": "AK", "a_ssrc": 2, "a_payload_type": 110}
        cmd = " ".join(door_to_iphone_cmd("ffmpeg", "rtsp://cam", cfg))
        self.assertIn("srtp://192.168.1.50:50000?rtcpport=50000&localrtcpport=50000", cmd)
        self.assertIn("srtp://192.168.1.50:50002?rtcpport=50002&pkt_size=188", cmd)
        self.assertNotIn("localrtcpport=50002", cmd)
        self.assertEqual(pt_to_int(b"\x6e"), 110)

    def test_protect_client(self):
        http = FakeHttp({("GET", "/v1/cameras"): (200, CAMS),
                         ("POST", "/v1/cameras/abc123/talkback-session"): (200, {"url": "rtp://10.0.0.5:7004", "codec": "aac", "samplingRate": 16000})})
        pc = ProtectClient(http, "10.0.0.1", "SCHLUESSEL")
        ts = run(pc.talkback("Haustür"))
        self.assertEqual(ts.codec, "aac")
        self.assertEqual(http.seen[0][2]["X-API-KEY"], "SCHLUESSEL")
        self.assertTrue(http.seen[1][1].startswith("https://10.0.0.1/proxy/protect/integration/v1/cameras/abc123"))
        run(pc.talkback("Haustür"))           # ID gemerkt: kein zweites Abrufen der Kameraliste
        self.assertEqual([s[0] for s in http.seen], ["GET", "POST", "POST"])
        with self.assertRaises(RuntimeError):
            run(pc.talkback("Garten"))
        with self.assertRaises(RuntimeError):
            run(ProtectClient(FakeHttp({("GET", "/v1/cameras"): (401, {})}), "h", "k").talkback("x"))

    def test_config(self):
        ok = {"unifi": {"host": "10.0.0.1", "api_key": "k"}, "talk_secret": "x" * 20,
              "doors": [{"key": "haustuer", "name": "Haustür", "camera": "camera.haustuer"}]}
        rt = parse_config(ok)
        self.assertEqual(rt["doors"][0]["protect_camera"], "Haustür")
        self.assertTrue(secret_ok(rt, "x" * 20)); self.assertFalse(secret_ok(rt, "falsch")); self.assertFalse(secret_ok(rt, None))
        for bad in (dict(ok, talk_secret="kurz"), dict(ok, unifi={}), dict(ok, doors=[]),
                    dict(ok, doors=ok["doors"] * 2)):
            with self.assertRaises(ValueError):
                parse_config(bad)


class FakeStdin:
    def __init__(self): self.data = b""; self.closed = False
    def write(self, b): self.data += b
    async def drain(self): pass
    def close(self): self.closed = True


class FakeProc:
    def __init__(self): self.stdin = FakeStdin(); self.returncode = None
    async def wait(self): self.returncode = 0; return 0
    def kill(self): self.returncode = -9


class FakeProtect:
    async def talkback(self, name):
        return TalkbackSession("udp://127.0.0.1:7004", "aac", 16000)


class Bridge(unittest.TestCase):
    def test_pcm_bridge_feeds_ffmpeg(self):
        started = []
        async def spawn(*cmd):
            started.append(cmd); p = FakeProc(); self.p = p; return p
        async def go():
            b = PcmBridge("ffmpeg", FakeProtect(), "Haustür", spawn=spawn)
            await b.feed(b"zu_frueh")           # vor dem Start: wird verworfen
            await b.start(); await b.feed(b"\x01\x02"); await b.feed(b""); await b.stop()
        run(go())
        self.assertIn("pipe:0", started[0]); self.assertEqual(self.p.stdin.data, b"\x01\x02"); self.assertTrue(self.p.stdin.closed)


@unittest.skipUnless(FFMPEG and os.path.exists(FFMPEG), "ffmpeg nicht vorhanden")
class RealFfmpeg(unittest.TestCase):
    """Echte Simulation: Handy-Ton (Sinus) -> ffmpeg -> UDP-Empfänger, der die UniFi-Tür spielt."""

    def _run(self, codec, rate):
        door = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        door.bind(("127.0.0.1", 0)); door.settimeout(10)
        port = door.getsockname()[1]
        scheme = "rtp" if codec == "opus" else "udp"
        ts = TalkbackSession(f"{scheme}://127.0.0.1:{port}", codec, rate)
        pcm = b"".join(struct.pack("<h", int(8000 * math.sin(2 * math.pi * 440 * i / 16000))) for i in range(16000))

        async def go():
            b = PcmBridge(FFMPEG, FakeProtect(), "x")
            b.protect = type("P", (), {"talkback": staticmethod(lambda n: asyncio.sleep(0, ts))})()
            await b.start()
            for i in range(0, len(pcm), 640):     # 20-ms-Stücke wie vom Handy
                await b.feed(pcm[i:i + 640])
            await b.stop()
        run(go())
        got = door.recv(4096)
        door.close()
        return got

    def test_aac_reaches_door(self):
        data = self._run("aac", 16000)
        self.assertEqual(data[0], 0xFF)            # ADTS-Kopf beginnt mit 0xFFF
        self.assertEqual(data[1] & 0xF0, 0xF0)

    def test_iphone_srtp_reaches_door(self):
        """iPhone simuliert: verschlüsselter Opus-Ton (SRTP) -> unser Rückweg (SDP) -> AAC an die Tür."""
        import base64, subprocess, time
        door = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        door.bind(("127.0.0.1", 0)); door.settimeout(15)
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.bind(("127.0.0.1", 0)); a_port = s.getsockname()[1]; s.close()
        key = base64.b64encode(bytes(range(30))).decode()
        ts = TalkbackSession(f"udp://127.0.0.1:{door.getsockname()[1]}", "aac", 16000)
        recv = subprocess.Popen(iphone_to_door_cmd(FFMPEG, ts), stdin=subprocess.PIPE, stderr=subprocess.DEVNULL)
        recv.stdin.write(return_sdp(a_port, 110, HAP_OPUS, 24, key).encode()); recv.stdin.close()
        time.sleep(1.5)
        pcm = b"".join(struct.pack("<h", int(8000 * math.sin(2 * math.pi * 440 * i / 24000))) for i in range(48000))
        send = subprocess.Popen([FFMPEG, "-hide_banner", "-loglevel", "error", "-re", "-f", "s16le", "-ar", "24000", "-ac", "1",
                                 "-i", "pipe:0", "-c:a", "libopus", "-b:a", "24k", "-frame_duration", "20", "-payload_type", "110", "-ssrc", "4321", "-f", "rtp",
                                 "-srtp_out_suite", "AES_CM_128_HMAC_SHA1_80", "-srtp_out_params", key,
                                 f"srtp://127.0.0.1:{a_port}?pkt_size=188"], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        send.stdin.write(pcm); send.stdin.close()
        try:
            data = door.recv(4096)
        finally:
            send.wait(10); recv.kill(); door.close()
        self.assertEqual(data[0], 0xFF)
        self.assertEqual(data[1] & 0xF0, 0xF0)

    def test_opus_reaches_door(self):
        data = self._run("opus", 24000)
        self.assertEqual(data[0] >> 6, 2)          # RTP Version 2


if __name__ == "__main__":
    unittest.main()
