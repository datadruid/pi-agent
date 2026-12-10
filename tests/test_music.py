import json
import socket
import threading
import time

from pi_agent.hardware import build_devices
from pi_agent.hardware.music import Music, Ncspot, NowPlaying
from pi_agent.tools import DeviceTools


class FakeNcspot:
    """A Unix socket that behaves like ncspot's IPC: status on connect, status after each change."""

    def __init__(self, path):
        self.path = path
        self.playing = True
        self.track = 0
        self.log = []
        self.srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.srv.bind(str(path))
        self.srv.listen(4)
        threading.Thread(target=self._serve, daemon=True).start()

    def status(self):
        mode = {"Playing": {"secs_since_epoch": 1}} if self.playing else {"Paused": {"secs": 3}}
        return json.dumps({"mode": mode, "playable": {
            "title": f"Song {self.track}", "artists": ["Caroline Polachek"], "album": "Pang"}})

    def _serve(self):
        while True:
            try:
                conn, _ = self.srv.accept()
            except OSError:
                return
            with conn:
                f = conn.makefile("rwb")
                f.write(self.status().encode() + b"\n")
                f.flush()
                line = f.readline().decode().strip()
                if not line:
                    continue
                self.log.append(line)
                if line == "playpause":
                    self.playing = not self.playing
                elif line == "next":
                    self.track += 1
                    self.playing = True
                elif line.startswith("vol"):
                    continue  # volume changes push no status
                f.write(self.status().encode() + b"\n")
                f.flush()

    def close(self):
        self.srv.close()


def test_parse_status():
    n = NowPlaying.parse('{"mode":{"Paused":{"secs":25}},"playable":{"title":"Hit Me","artists":["A","B"],"album":"X"}}')
    assert n.state == "paused" and not n.playing and n.artist == "A, B"
    assert NowPlaying.parse('{"mode":"Stopped","playable":null}').describe() == "Nothing is playing."


def test_music_actions_and_hold(tmp_path):
    fake = FakeNcspot(tmp_path / "ncspot.sock")
    try:
        music = Music(Ncspot(tmp_path / "ncspot.sock"))
        assert "Song 0 by Caroline Polachek" in music.do("now_playing")
        assert music.do("pause") == "Paused." and not fake.playing
        assert "Song 0" in music.do("play") and fake.playing
        assert "Song 1" in music.do("next")
        music.do("quieter")
        assert fake.log[-1] == "voldown 10"

        # a turn: music pauses for the mic and the reply, then carries on
        music.hold()
        assert not fake.playing
        music.release()
        assert fake.playing

        # "next song" asked mid-turn waits until the reply is over
        music.hold()
        music.do("next")
        assert not fake.playing and fake.track == 1
        music.release()
        assert fake.playing and fake.track == 2

        # "pause the music" mid-turn keeps it paused afterwards
        music.hold()
        music.do("pause")
        music.release()
        assert not fake.playing

        # nothing playing at the start: nothing starts afterwards
        music.hold()
        music.release()
        assert not fake.playing
    finally:
        fake.close()


def test_music_tool_only_when_enabled(tmp_path):
    devices = build_devices("mock")
    assert "music" not in [d["name"] for d in DeviceTools(devices).definitions]
    devices.music = Music(Ncspot(tmp_path / "missing.sock"))
    tools = DeviceTools(devices)
    assert "music" in [d["name"] for d in tools.definitions]
    out, err = tools.run("music", {"action": "next"})
    assert not err and "isn't running" in out


def test_now_playing_on_the_touch_screen():
    from pi_agent.ui import portrait
    from pi_agent.ui.screens import UIState

    s = UIState(screen="home", music_title="Hit Me Where It Hurts", music_artist="Caroline Polachek",
                music_playing=True, music_on=True)
    portrait.render_overlay(s)
    assert portrait.hit(s, 160, portrait.NOW_Y + 5) == ("music", "toggle")
    m = UIState(screen="menu", music_title="x", music_playing=False, music_on=True)
    assert portrait.hit(UIState(screen="menu"), portrait.W / 2, portrait.MUSIC_BTN_Y) is None  # no music set up
    portrait.render_overlay(m)
    for kind, cx in portrait.MUSIC_BTNS:
        assert portrait.hit(m, cx, portrait.MUSIC_BTN_Y) == ("music", kind)


def test_music_updates_dont_keep_the_screen_awake():
    from pi_agent.ui.display import Display

    d = Display(None, style="entity", fps=30, layout="portrait")
    try:
        before = d._idle_since
        time.sleep(0.05)
        d.music("Song", "Artist", True)
        d.battery(50)
        assert d._idle_since == before and d.state.music_title == "Song"
    finally:
        d.close()


class FakeWeb:
    def __init__(self):
        from pi_agent.hardware.music import Item
        self.Item = Item

    def available(self):
        return True

    def my_playlists(self):
        return [self.Item("playlist", "Detectorists", "spotify:playlist:det", "Dev")]

    def find(self, query, kind="any"):
        from pi_agent.hardware.music import SpotifyWeb
        return SpotifyWeb.find(self, query, kind)

    def get(self, path, **params):
        assert path == "/search"
        return {"artists": {"items": [{"name": "Jungle", "uri": "spotify:artist:jun"}]},
                "tracks": {"items": [{"name": "Back On 74", "uri": "spotify:track:b74",
                                      "artists": [{"name": "Jungle"}]}]}}


def test_play_by_name_and_wait_for_the_reply(tmp_path):
    fake = FakeNcspot(tmp_path / "ncspot.sock")
    opened = []
    try:
        def opener(uri):
            opened.append(uri)
            fake.playing = True

        music = Music(Ncspot(tmp_path / "ncspot.sock"), web=FakeWeb(), opener=opener)
        assert music.play("detectorists playlist") == "Playing the playlist Detectorists."
        assert opened == ["spotify:playlist:det"]
        assert music.play("jungle") == "Playing Jungle."  # exact artist name beats the top track
        assert music.play("74", "track").startswith("Playing Back On 74")
        music.hold()
        assert music.play("jungle").startswith("Will play")
        assert opened[-1] == "spotify:track:b74"
        music.release()
        assert opened[-1] == "spotify:artist:jun"

        # Spotify refuses the track: say so instead of claiming it plays
        music._open = opened.append
        fake.playing = False
        music.START_WAIT = 0.6
        assert "wouldn't start" in music.play("jungle")
    finally:
        fake.close()


def test_token_is_refreshed_and_written_back(tmp_path, monkeypatch):
    import io
    import pi_agent.hardware.music as m

    f = tmp_path / "rspotify_token.json"
    f.write_text(json.dumps({"access_token": "old", "refresh_token": "r1", "expires_in": 3600,
                             "expires_at": "2020-01-01T00:00:00.123456789Z", "scopes": ["streaming"]}))
    sent = {}

    def fake_urlopen(req, timeout=0):
        sent["body"] = req.data.decode()
        return io.BytesIO(json.dumps({"access_token": "new", "refresh_token": "r2", "expires_in": 3600}).encode())

    monkeypatch.setattr(m.urllib.request, "urlopen", fake_urlopen)
    web = m.SpotifyWeb(f)
    assert web._token() == "new"
    assert "refresh_token=r1" in sent["body"] and m.NCSPOT_WEB_CLIENT_ID in sent["body"]
    saved = json.loads(f.read_text())
    assert saved["refresh_token"] == "r2" and saved["scopes"] == ["streaming"]
    assert web._token() == "new"  # fresh now: no second refresh
    assert (f.stat().st_mode & 0o777) == 0o600


def test_playlists_screen_on_touch():
    from pi_agent.ui import portrait
    from pi_agent.ui.screens import UIState

    m = UIState(screen="menu", music_on=True)
    assert portrait.hit(m, 260, portrait.MUSIC_TOP + 15) == ("library",)
    lib = UIState(screen="library", library=[("Detectorists", "spotify:playlist:det"), ("Run", "spotify:playlist:r")])
    portrait.render_overlay(lib)
    portrait.render_overlay(UIState(screen="library", library=None))
    y = portrait.LIB_TOP + portrait.LIB_ROW * 1 + 10
    assert portrait.hit(lib, 100, y) == ("play_uri", "spotify:playlist:r", "Run")


def test_touch_only_build_has_no_buttons(monkeypatch):
    from pi_agent.hardware.buttons import Buttons

    monkeypatch.setenv("PI_AGENT_BUTTONS", "off")
    b = Buttons()  # must not touch GPIO
    b.on_talk(lambda: None, lambda: None)
    b.on("menu", lambda: None)


def test_bluetooth_list_and_connect():
    from pi_agent.hardware.bluetooth import Bluetooth
    from pi_agent.ui import portrait
    from pi_agent.ui.screens import UIState

    infos = {
        "AA:AA:AA:AA:AA:01": "Name: Buds\nIcon: audio-headset\nPaired: yes\nConnected: no\n",
        "AA:AA:AA:AA:AA:02": "Name: Phone\nIcon: phone\nPaired: no\nConnected: no\n",
        "AA:AA:AA:AA:AA:03": "Name: Speaker\nIcon: audio-card\nPaired: no\nConnected: no\n",
    }
    calls = []

    def run(args, timeout=15):
        calls.append(args)
        if args[0] == "devices":
            return "\n".join(f"Device {m} x" for m in infos)
        if args[0] == "info":
            return infos[args[1]]
        if "pair" in args:
            infos[args[-1]] = infos[args[-1]].replace("Paired: no", "Paired: yes")
            return "Pairing successful"
        if args[0] == "connect":
            return "Connection successful"
        return ""

    bt = Bluetooth(run=run)
    devs = bt.devices()
    assert [(d.name, d.state) for d in devs] == [("Buds", "paired"), ("Speaker", "new")]
    assert bt.connect("AA:AA:AA:AA:AA:03") == "Connected to Speaker."
    assert ["trust", "AA:AA:AA:AA:AA:03"] in calls
    s = UIState(screen="bluetooth", bt_devices=[(d.name, d.mac, d.state) for d in devs])
    portrait.render_overlay(s)
    assert portrait.hit(s, 100, portrait.BT_TOP + 10) == ("bt", "AA:AA:AA:AA:AA:01", "paired", "Buds")
    assert portrait.hit(UIState(screen="menu"), 230, portrait.TILE_TOP + portrait.TILE_H + 30) == ("bluetooth",)
