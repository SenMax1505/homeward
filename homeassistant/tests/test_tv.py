"""Simulation Homeward Fernsehen: Senderliste, Suche, Umwandlung mit echtem ffmpeg."""
import asyncio, os, shutil, subprocess, sys, tempfile, time, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))
from custom_components.homeward.tv import parse_config, secret_ok, StreamManager
from custom_components.homeward.tv.playlist import parse_m3u, find_channel, hls_cmd, mp4_cmd, Channel

FFMPEG = os.environ.get("FFMPEG") or shutil.which("ffmpeg") or r"C:\Program Files\MediathekView\bin\ffmpeg.exe"
M3U = """#EXTM3U
#EXTINF:-1 tvg-chno="1" group-title="Antenne",Rai 1 HD
http://192.168.10.5:8080/stream?src=1&freq=578
#EXTINF:-1 tvg-chno="97" group-title="Antenne",KiKA
rtsp://192.168.10.5/?freq=11953&pol=h
#EXTINF:-1 tvg-chno="2",Rai 2
http://boese.example.com/x
#EXTINF:-1,ORF 1
http://192.168.10.5:8080/stream?src=1&freq=11302
#EXTINF:-1 tvg-chno="97",Doppelt
http://192.168.10.5:8080/stream?d
"""
run = lambda c: asyncio.run(c)


class Playlist(unittest.TestCase):
    def test_parse(self):
        ch = parse_m3u(M3U, ["192.168.10.5"])
        names = [c.name for c in ch]
        self.assertIn("KiKA", names)
        self.assertNotIn("Rai 2", names)                      # fremde Adresse wird nicht übernommen
        self.assertEqual(next(c for c in ch if c.name == "KiKA").number, 97)
        self.assertEqual(len({c.number for c in ch}), len(ch))   # keine doppelten Nummern
        self.assertEqual(ch[0].group, "Antenne")

    def test_find(self):
        ch = parse_m3u(M3U, ["192.168.10.5"])
        self.assertEqual(find_channel(ch, "97").name, "KiKA")
        self.assertEqual(find_channel(ch, "kika").number, 97)
        self.assertEqual(find_channel(ch, "rai 1").name, "Rai 1 HD")
        self.assertEqual(find_channel(ch, "orf").name, "ORF 1")
        self.assertIsNone(find_channel(ch, "555"))
        self.assertIsNone(find_channel(ch, ""))

    def test_config(self):
        rt = parse_config({"tv_secret": "y" * 20, "playlists": ["http://192.168.10.5/channellist.lua?select=m3u"]})
        self.assertEqual(rt["hosts"], ["192.168.10.5"])
        self.assertTrue(secret_ok(rt, "y" * 20)); self.assertFalse(secret_ok(rt, "x"))
        for bad in ({"tv_secret": "kurz", "playlists": ["http://a"]}, {"tv_secret": "y" * 20}):
            with self.assertRaises(ValueError):
                parse_config(bad)


class FakeProc:
    def __init__(self): self.returncode = None
    def terminate(self): self.returncode = 0
    def kill(self): self.returncode = -9
    async def wait(self): return self.returncode


class Manager(unittest.TestCase):
    def test_limit_and_cleanup(self):
        started = []
        async def spawn(*cmd): started.append(cmd); return FakeProc()
        async def go():
            m = StreamManager("ffmpeg", 2, True, spawn=spawn, base_dir=tempfile.mkdtemp())
            a, b, c = Channel(1, "A", "http://x/1"), Channel(2, "B", "http://x/2"), Channel(3, "C", "http://x/3")
            await m.ensure(a, now=0); await m.ensure(b, now=1); await m.ensure(a, now=2)
            self.assertEqual(len(started), 2)                 # A läuft schon: nicht neu gestartet
            await m.ensure(c, now=3)                          # Grenze 2: ältester (B) wird beendet
            self.assertEqual(sorted(m.running), [1, 3])
            await m.cleanup(now=100, idle=60)
            self.assertEqual(m.running, {})
        run(go())


@unittest.skipUnless(FFMPEG and os.path.exists(FFMPEG), "ffmpeg nicht vorhanden")
class RealFfmpeg(unittest.TestCase):
    """Ein Test-Sender (Testbild mit Ton, MPEG-TS wie vom Empfänger) wird für den Browser umgewandelt."""

    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp()
        cls.src = os.path.join(cls.dir, "sender.ts")
        subprocess.run([FFMPEG, "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=25",
                        "-f", "lavfi", "-i", "sine=frequency=440", "-t", "8", "-c:v", "libx264", "-g", "25", "-c:a", "mp2",
                        "-f", "mpegts", cls.src], check=True)

    def test_hls_segments(self):
        out = os.path.join(self.dir, "hls"); os.makedirs(out)
        p = subprocess.Popen(hls_cmd(FFMPEG, self.src, out.replace("\\", "/")), stderr=subprocess.PIPE)
        p.wait(60)
        m3u8 = open(os.path.join(out, "index.m3u8"), encoding="utf-8").read()
        self.assertIn("#EXTM3U", m3u8)
        self.assertTrue(any(f.endswith(".ts") for f in os.listdir(out)))

    def test_mp4_for_browser(self):
        p = subprocess.run(mp4_cmd(FFMPEG, self.src), capture_output=True, timeout=120)
        data = p.stdout
        self.assertGreater(len(data), 10000)
        self.assertEqual(data[4:8], b"ftyp")                # gültiges MP4
        self.assertIn(b"moof", data[:400000])               # in Stücken, kann live laufen


if __name__ == "__main__":
    unittest.main()
