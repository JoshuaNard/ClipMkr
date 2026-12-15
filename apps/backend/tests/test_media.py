"""Exercise actual FFmpeg processing of the licensed footage in fixtures/."""

import json
import os
import subprocess
from pathlib import Path

import pytest

from studio.media import Clip, MediaError, probe, render, thumbnail

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def footage() -> Path:
    return Path(os.environ.get("STUDIO_TEST_VIDEO", FIXTURES / "crows.mp4"))


def test_probe_and_thumbnail(footage: Path, tmp_path: Path) -> None:
    info = probe(footage)
    assert info.kind == "video"
    assert info.width and info.height
    assert info.duration >= 1.5
    poster = tmp_path / "poster.jpg"
    thumbnail(footage, poster)
    assert poster.read_bytes().startswith(b"\xff\xd8\xff")


def test_display_dimensions_for_phone_rotation(tmp_path: Path) -> None:
    rotated = tmp_path / "rotated.mp4"
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-display_rotation",
            "90",
            "-i",
            str(FIXTURES / "crows.mp4"),
            "-c",
            "copy",
            str(rotated),
        ],
        check=True,
    )
    info = probe(rotated)
    assert (info.width, info.height) == (384, 356)


@pytest.mark.parametrize("payload", [b"not a video", b"#EXTM3U\n#EXTINF:4,\nfile:///tmp/a.ts\n"])
def test_invalid_media(tmp_path: Path, payload: bytes) -> None:
    path = tmp_path / "video.mp4"
    path.write_bytes(payload)
    with pytest.raises(MediaError):
        probe(path)


def test_render_timeline(footage: Path, tmp_path: Path) -> None:
    """Join out-of-order cuts, including a silent source, and loop short audio."""
    silent = tmp_path / "without audio.mp4"
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-i",
            str(footage),
            "-an",
            "-t",
            "1",
            "-c:v",
            "copy",
            str(silent),
        ],
        check=True,
    )
    assert not probe(silent).has_audio
    music = tmp_path / "music.wav"
    subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(footage), "-vn", "-t", "0.5", str(music)],
        check=True,
    )
    assert probe(music).kind == "audio"
    output = tmp_path / "joined.mp4"
    progress = []
    render(
        [Clip(footage, 0.7, 1.5, True, "cover"), Clip(silent, 0.1, 0.7, False, "contain")],
        music,
        0.6,
        0.4,
        360,
        640,
        output,
        progress.append,
    )
    assert progress == sorted(progress)
    assert progress[-1] == 100
    info = probe(output)
    assert (info.width, info.height, info.has_audio) == (360, 640, True)
    assert info.duration == pytest.approx(1.4, abs=0.08)
    metadata = subprocess.check_output(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "stream=codec_name,pix_fmt,r_frame_rate",
            "-of",
            "json",
            str(output),
        ]
    )
    video, audio = json.loads(metadata)["streams"]
    assert video == {"codec_name": "h264", "pix_fmt": "yuv420p", "r_frame_rate": "30/1"}
    assert audio["codec_name"] == "aac"
    subprocess.run(
        ["ffmpeg", "-v", "error", "-xerror", "-i", str(output), "-f", "null", "-"], check=True
    )
    # Only the looped track can contribute sound after the second (silent) cut.
    tail = subprocess.check_output(
        ["ffmpeg", "-v", "error", "-ss", "1.12", "-i", str(output), "-vn", "-f", "s16le", "-"]
    )
    assert any(tail)
    if "STUDIO_TEST_VIDEO" not in os.environ:
        # This fixture fills the top of the cover frame. The following fitted
        # shot should instead have black bars at the top and bottom.
        for timestamp, letterboxed in [("0.4", False), ("1.2", True)]:
            top = subprocess.check_output(
                [
                    "ffmpeg",
                    "-v",
                    "error",
                    "-ss",
                    timestamp,
                    "-i",
                    str(output),
                    "-vf",
                    "crop=360:20:0:0,format=gray",
                    "-frames:v",
                    "1",
                    "-f",
                    "rawvideo",
                    "-",
                ]
            )
            assert (max(top) < 10) == letterboxed


def test_no_soundtrack(footage: Path, tmp_path: Path) -> None:
    output = tmp_path / "portrait.mp4"
    render([Clip(footage, 0, 0.5, True, "cover")], None, 1, 0, 1080, 1920, output, lambda _: None)
    info = probe(output)
    assert (info.width, info.height, info.has_audio) == (1080, 1920, True)
    assert info.duration == pytest.approx(0.5, abs=0.04)


def test_trim_avi_footage(footage: Path, tmp_path: Path) -> None:
    source = tmp_path / "clip.avi"
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-i",
            str(footage),
            "-t",
            "1.5",
            "-c:v",
            "libx264",
            "-c:a",
            "aac",
            str(source),
        ],
        check=True,
    )
    output = tmp_path / "joined.mp4"
    render(
        [Clip(source, 0.1, 1.1, True, "cover"), Clip(footage, 0.2, 0.8, True, "contain")],
        None,
        1,
        0,
        180,
        320,
        output,
        lambda _: None,
    )
    assert probe(output).duration == pytest.approx(1.6, abs=0.08)


def test_cancel_preserves_existing_file(footage: Path, tmp_path: Path) -> None:
    def cancel(_percent: int) -> None:
        raise InterruptedError

    output = tmp_path / "existing.mp4"
    output.write_bytes(b"original")
    with pytest.raises(InterruptedError):
        render([Clip(footage, 0, 1, False, "cover")], None, 1, 0, 360, 640, output, cancel)
    assert output.read_bytes() == b"original"
    assert list(tmp_path.iterdir()) == [output]


def test_invalid_cut_is_rejected_before_encoding(tmp_path: Path) -> None:
    with pytest.raises(MediaError, match="boundaries"):
        render(
            [Clip(tmp_path / "video.mp4", 1, 0, False, "cover")],
            None,
            1,
            0,
            360,
            640,
            tmp_path / "render.mp4",
            lambda _: None,
        )
