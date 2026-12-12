"""Shared capture stream: one broker owns the card; sessions, the Xbox 360 server and the user's OBS
read from it. Uses ffmpeg test sources (lavfi) instead of a real card."""

import socket
import subprocess
import time
import urllib.request

import pytest
from PIL import Image

from ps4_goldhen_mcp import broker, capture

LAVFI_VIDEO = ["-re", "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=30"]
LAVFI_AUDIO = ["-re", "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=44100"]


def _free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


@pytest.fixture
def shared(tmp_path, monkeypatch):
    monkeypatch.setenv("PS4_CACHE_DIR", str(tmp_path / "cache"))
    port = _free_port()

    def make(**kw):
        kw.setdefault("source", LAVFI_VIDEO)
        kw.setdefault("audio_source", LAVFI_AUDIO)
        return capture.CaptureCard(out_dir=tmp_path / "captures", shared=True, port=port,
                                   broker_idle=kw.pop("idle", 120), **kw)

    yield make, port
    broker.stop(port)
    time.sleep(1)


def _streams(path):
    r = subprocess.run([capture.ffmpeg_exe(), "-hide_banner", "-i", str(path)], capture_output=True)
    text = r.stderr.decode("utf-8", "replace")
    return ("Video: h264" in text, "Audio: aac" in text, capture.media_duration(path))


def test_shared_stream_serves_everyone_at_once(shared, tmp_path):
    make, port = shared
    a, b = make(), make()  # two sessions
    a.photo()  # starts the broker
    t = time.time()
    shot = b.photo()
    assert shot["via"] == "shared stream" and time.time() - t < 1.0
    assert a.stream_url().endswith("/hdmi.ts")
    # the user's OBS: a viewer reading the stream for the whole test
    viewer = subprocess.Popen([capture.ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-t", "8",
                               "-i", a.stream_url(), "-c", "copy", "-y", str(tmp_path / "viewer.mp4")])
    started = a.start_recording(max_seconds=30)
    assert started["audio"]
    time.sleep(1)
    burst = b.burst(5, 0.1)  # works during a's recording
    assert len(burst["frames"]) == 5 and burst["times"][-1] >= 0.3
    assert len(b.burst(4, 0)["frames"]) == 4  # consecutive frames
    clip = b.record(2)  # a second recording at the same time
    assert clip["audio"]
    time.sleep(1)
    done = a.stop_recording()
    viewer.wait(timeout=30)
    for path in (done["path"], clip["path"], tmp_path / "viewer.mp4"):
        video, audio, seconds = _streams(path)
        assert video and audio and seconds and seconds > 1, path
    assert a.status()["shared_stream"]["url"].endswith("/hdmi.ts")


def test_xbox_server_clients_read_the_same_stream(shared):
    make, port = shared
    make().photo()
    # the Xbox 360 server's clients ask for /xbox.ts
    with urllib.request.urlopen(broker.base_url(port) + "/xbox.ts", timeout=10) as r:
        assert r.read(188 * 10)[0] == 0x47  # MPEG-TS sync byte


def test_reuses_a_broker_of_the_same_card_and_refuses_another_card(shared):
    make, port = shared
    # a broker already started by the other server, for the card named "USB Video"
    broker.ensure_broker({**make().broker_spec(), "video": "USB Video"}, port, idle=120)
    same = make(source=None, video="USB Video", audio="")
    assert same.photo()["via"] == "shared stream"
    other = make(source=None, video="Other Card", audio="")
    with pytest.raises(capture.CaptureError, match="PS4_CAPTURE_PORT"):
        other.photo()


def test_broker_is_single_and_stops_when_idle(shared):
    make, port = shared
    make(idle=3).photo()
    pid = broker.health(port)["pid"]
    make().photo()  # a second session reuses it
    assert broker.health(port)["pid"] == pid
    deadline = time.time() + 15
    while broker.health(port) and time.time() < deadline:
        time.sleep(0.5)
    assert broker.health(port) is None  # stopped by itself, the card is free again


def test_falls_back_to_the_card_when_the_stream_cant_start(shared):
    make, port = shared
    squatter = socket.socket()  # something else already listens on the stream's port
    squatter.bind(("127.0.0.1", port))
    squatter.listen(1)
    try:
        card = make()
        shot = card.photo()
        assert "via" not in shot and Image.open(shot["path"]).size == (640, 360)  # opened the source directly
        assert card.broker_error
    finally:
        squatter.close()
