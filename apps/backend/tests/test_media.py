"""Exercise actual FFmpeg processing of the licensed footage in fixtures/."""

import json
import math
import os
import struct
import subprocess
import wave
from pathlib import Path

import pytest

from studio.media import Clip, MediaError, analyze, beats, probe, render, thumbnail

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


def make_pulsed_audio(path: Path, pulse_period: float | None) -> None:
    """Create a repeatable DSP signal for detector tests, never a content fixture."""
    rate, duration = 11_000, 6.0
    frames = bytearray()
    for index in range(int(rate * duration)):
        seconds = index / rate
        sample = int(500 * math.sin(2 * math.pi * 440 * seconds))
        if pulse_period and seconds >= 0.1 and (seconds - 0.1) % pulse_period < 0.05:
            sample += int(22_000 * math.sin(2 * math.pi * 1200 * seconds))
        frames.extend(struct.pack("<h", max(-32768, min(32767, sample))))
    with wave.open(str(path), "wb") as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(rate)
        output.writeframes(frames)


def test_detect_repeated_beat_markers(tmp_path: Path) -> None:
    track = tmp_path / "pulses.wav"
    make_pulsed_audio(track, 0.5)
    markers = beats(track, 6.0)
    assert len(markers) >= 8
    assert all(
        b - a == pytest.approx(0.5, abs=0.04) for a, b in zip(markers, markers[1:], strict=False)
    )


def test_beat_detection_returns_no_markers_for_silence(tmp_path: Path) -> None:
    track = tmp_path / "silence.wav"
    make_pulsed_audio(track, None)
    assert beats(track, 6.0) == []


@pytest.mark.parametrize("style", ["clean", "cinematic", "punchy"])
def test_supported_render_looks(footage: Path, tmp_path: Path, style: str) -> None:
    output = tmp_path / f"{style}.mp4"
    render(
        [Clip(footage, 0, 0.5, True, "cover")],
        None,
        1,
        0,
        180,
        320,
        output,
        lambda _: None,
        style=style,
    )
    assert probe(output).duration == pytest.approx(0.5, abs=0.05)


def test_unknown_render_look_is_rejected(footage: Path, tmp_path: Path) -> None:
    with pytest.raises(MediaError, match="clean, cinematic, or punchy"):
        render(
            [Clip(footage, 0, 0.5, True, "cover")],
            None,
            1,
            0,
            180,
            320,
            tmp_path / "bad-look.mp4",
            lambda _: None,
            style="neon",
        )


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


def test_analyze_finds_scene_cut_and_loudness(footage: Path, tmp_path: Path) -> None:
    cut = tmp_path / "cut.mp4"
    # Generated colour fields, a detector signal rather than content.
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=red:s=160x120:d=1",
            "-f",
            "lavfi",
            "-i",
            "color=blue:s=160x120:d=1",
            "-filter_complex",
            "[0][1]concat=n=2",
            str(cut),
        ],
        check=True,
    )
    assert analyze(cut, probe(cut)) == {"scenes": [pytest.approx(1, abs=0.25)], "loudness": []}
    result = analyze(footage, probe(footage))
    assert result["scenes"] == [] and len(result["loudness"]) == 3
    assert all(-90 <= level <= 0 for level in result["loudness"])


def frame(path: Path) -> bytes:
    return subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-ss",
            "0.3",
            "-i",
            str(path),
            "-frames:v",
            "1",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "gray",
            "-",
        ],
        check=True,
        capture_output=True,
    ).stdout


def test_render_burns_in_captions(footage: Path, tmp_path: Path) -> None:
    def make(name: str, captions: list | None) -> Path:
        output = tmp_path / name
        render(
            [Clip(footage, 0, 1, True, "cover", 0.0)],
            None,
            1,
            0,
            180,
            320,
            output,
            lambda _: None,
            captions=captions,
        )
        return output

    plain = make("plain.mp4", None)
    text = make("text.mp4", [(0.0, 1.0, "Crows {\\b0} say \\N 'caw'")])
    assert probe(text).duration == pytest.approx(1, abs=0.05)
    assert frame(plain) != frame(text)


def halves(tmp_path: Path) -> Path:
    """A generated landscape frame: red on the left half, blue on the right."""
    video = tmp_path / "halves.mp4"
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=red:s=320x180:d=2",
            "-f",
            "lavfi",
            "-i",
            "color=blue:s=320x180:d=2",
            "-filter_complex",
            "[0][1]hstack",
            "-pix_fmt",
            "yuv420p",
            str(video),
        ],
        check=True,
    )
    return video


def rgb(path: Path, at: float) -> tuple[int, int, int]:
    pixel = subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-ss",
            str(at),
            "-i",
            str(path),
            "-frames:v",
            "1",
            "-vf",
            "scale=1:1",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "-",
        ],
        check=True,
        capture_output=True,
    ).stdout
    return pixel[0], pixel[1], pixel[2]


def test_cover_crop_follows_focus(tmp_path: Path) -> None:
    video = halves(tmp_path)
    output = tmp_path / "tracked.mp4"
    # Pan from the red half to the blue half over the cut.
    render(
        [Clip(video, 0.5, 1.5, False, "cover", 1, ((0.5, 0.1), (1.5, 0.9)))],
        None,
        1,
        0,
        320,
        180,
        output,
        lambda _: None,
    )
    start, end = rgb(output, 0.05), rgb(output, 0.95)
    assert start[0] > 200 and start[2] < 60
    assert end[2] > 200 and end[0] < 60


def test_transitions_mark_each_cut(footage: Path, tmp_path: Path) -> None:
    def make(kind: str) -> Path:
        output = tmp_path / f"{kind}.mp4"
        clips = [Clip(footage, 0, 1, True, "cover"), Clip(footage, 1, 2, True, "cover")]
        render(clips, None, 1, 0, 180, 320, output, lambda _: None, transition=kind)
        return output

    cut, flash, dip = make("cut"), make("flash"), make("dip")
    assert probe(flash).duration == pytest.approx(2, abs=0.05)
    assert sum(rgb(flash, 1.02)) > sum(rgb(cut, 1.02)) + 100
    assert sum(rgb(dip, 1.02)) < sum(rgb(cut, 1.02)) - 60
    with pytest.raises(MediaError, match="cut, flash or dip"):
        render(
            [Clip(footage, 0, 1, True, "cover")],
            None,
            1,
            0,
            180,
            320,
            tmp_path / "x.mp4",
            lambda _: None,
            transition="spin",
        )


def test_vertical_tracking_shows_a_square_window_over_blur(tmp_path: Path) -> None:
    video = halves(tmp_path)  # 640x180: red left half, blue right half
    output = tmp_path / "vertical.mp4"
    render(
        [Clip(video, 0.5, 1.5, False, "cover", 1, ((0.5, 0.1), (1.5, 0.9)))],
        None,
        1,
        0,
        180,
        320,
        output,
        lambda _: None,
    )

    def middle(at: float) -> bytes:
        return subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-ss",
                str(at),
                "-i",
                str(output),
                "-frames:v",
                "1",
                "-vf",
                "crop=20:20:80:150,scale=1:1",
                "-f",
                "rawvideo",
                "-pix_fmt",
                "rgb24",
                "-",
            ],
            check=True,
            capture_output=True,
        ).stdout

    assert probe(output).width == 180 and probe(output).height == 320
    start, end = middle(0.05), middle(0.95)
    assert start[0] > 200 and start[2] < 60
    assert end[2] > 200 and end[0] < 60
