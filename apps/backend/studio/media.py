"""Local-only media inspection and timeline rendering. All paths come from storage."""

import array
import json
import math
import os
import re
import selectors
import subprocess
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Literal


class MediaError(Exception):
    """A safe message for the job record. Decoder errors may include private paths."""


@dataclass(frozen=True, slots=True)
class MediaInfo:
    kind: Literal["video", "audio"]
    duration: float
    width: int | None
    height: int | None
    has_audio: bool


@dataclass(frozen=True, slots=True)
class Clip:
    path: Path
    start: float
    end: float
    has_audio: bool
    fit: Literal["cover", "contain"]
    volume: float = 1.0
    # Horizontal centre of the action (0 to 1) at source times, for tracked vertical crops.
    focus: tuple[tuple[float, float], ...] = ()


# Apply before *every* input. Playlists, concat scripts, image sequences and network
# protocols must never be opened, even when an uploaded file has a media extension.
_INPUT = [
    "-protocol_whitelist",
    "file",
    "-format_whitelist",
    "mov,mp4,m4a,3gp,3g2,mj2,matroska,webm,avi,mp3,wav,flac,ogg,aac,aiff",
    "-max_streams",
    "16",
    "-threads",
    "2",
]
_FFMPEG = ["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-y"]


def _run(args: list[str], message: str, timeout: float = 45) -> bytes:
    try:
        return subprocess.run(
            args,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            check=True,
            timeout=timeout,
        ).stdout
    except FileNotFoundError as exc:
        raise MediaError("Install FFmpeg and FFprobe on the worker.") from exc
    except (OSError, subprocess.SubprocessError) as exc:
        raise MediaError(message) from exc


def probe(path: Path) -> MediaInfo:
    """Prefer the timed video stream's duration over a longer audio track."""
    result = _run(
        [
            "ffprobe",
            "-v",
            "error",
            *_INPUT,
            "-show_entries",
            "format=duration:stream=codec_type,duration,width,height:"
            "stream_disposition=attached_pic:stream_side_data=rotation",
            "-of",
            "json",
            "-i",
            str(path.absolute()),
        ],
        "Unsupported or unreadable media. Try an MP4 video or a WAV or MP3 soundtrack.",
    )
    try:
        metadata = json.loads(result)
        streams = metadata["streams"]
        video = next(
            (
                s
                for s in streams
                if s["codec_type"] == "video" and not s.get("disposition", {}).get("attached_pic")
            ),
            None,
        )
        audio = next((s for s in streams if s["codec_type"] == "audio"), None)
        primary = video or audio
        if not primary:
            raise MediaError("No usable video or audio stream found.")
        duration = float(primary.get("duration") or metadata["format"]["duration"])
        if not math.isfinite(duration) or duration <= 0:
            raise MediaError("Media must have a positive, finite duration.")
        if video:
            width, height = int(video["width"]), int(video["height"])
            if min(width, height) < 2 or max(width, height) > 8192 or width * height > 8192 * 4320:
                raise MediaError("Unsupported frame size. Use a video up to 8K.")
            # Match the display orientation applied by FFmpeg to e.g. phone footage.
            if any(s.get("rotation", 0) % 180 == 90 for s in video.get("side_data_list", [])):
                width, height = height, width
            return MediaInfo("video", duration, width, height, audio is not None)
        return MediaInfo("audio", duration, None, None, True)
    except (KeyError, TypeError, ValueError) as exc:
        raise MediaError("Could not determine the media format or duration.") from exc


def thumbnail(path: Path, output: Path) -> None:
    _run(
        [
            *_FFMPEG,
            *_INPUT,
            "-i",
            str(path.absolute()),
            "-map",
            "0:V:0",
            "-frames:v",
            "1",
            "-vf",
            "scale=480:480:force_original_aspect_ratio=decrease",
            "-threads",
            "1",
            "-q:v",
            "3",
            "-f",
            "image2",
            "-update",
            "1",
            str(output.absolute()),
        ],
        "Could not decode the first video frame.",
    )
    if not output.is_file() or not output.stat().st_size:
        raise MediaError("The video contains no decodable frames.")


def analyze(path: Path, info: MediaInfo) -> dict[str, list[float]]:
    """Scene cut times and per-second RMS loudness in dBFS, used to pick long-form moments."""
    timeout = 60 + info.duration
    scenes: list[float] = []
    if info.kind == "video":
        out = _run(
            [
                *_FFMPEG,
                *_INPUT,
                "-i",
                str(path.absolute()),
                "-map",
                "0:V:0",
                "-vf",
                "fps=5,scale=160:-2,select='gt(scene,0.3)',metadata=print:file=pipe\\\\:1",
                "-f",
                "null",
                "-",
            ],
            "Could not detect scenes.",
            timeout,
        )
        scenes = [round(float(t), 2) for t in re.findall(rb"pts_time:([\d.]+)", out)]
    loudness: list[float] = []
    if info.has_audio:
        out = _run(
            [
                *_FFMPEG,
                *_INPUT,
                "-i",
                str(path.absolute()),
                "-map",
                "0:a:0",
                "-af",
                "aresample=8000,asetnsamples=n=8000,astats=metadata=1:reset=1,"
                "ametadata=print:key=lavfi.astats.Overall.RMS_level:file=pipe\\\\:1",
                "-f",
                "null",
                "-",
            ],
            "Could not measure loudness.",
            timeout,
        )
        # Silence reports -inf; clamp so the list stays valid JSON.
        loudness = [
            max(-90.0, min(0.0, round(float(v), 1))) for v in re.findall(rb"RMS_level=(\S+)", out)
        ]
    return {"scenes": scenes, "loudness": loudness}


def frames(path: Path, start: float, duration: float, fps: float, width: int, height: int) -> bytes:
    """Raw BGR frames, scaled to width x height, for object detection."""
    return _run(
        [
            *_FFMPEG,
            *_INPUT,
            "-ss",
            f"{start:.3f}",
            "-t",
            f"{duration:.3f}",
            "-i",
            str(path.absolute()),
            "-map",
            "0:V:0",
            "-vf",
            f"fps={fps},scale={width}:{height}",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "bgr24",
            "pipe:1",
        ],
        "Could not decode frames for reframing.",
        60 + duration * 4,
    )


def pcm(path: Path, start: float, duration: float) -> bytes:
    """Mono 16 kHz signed 16-bit audio for speech recognition."""
    return _run(
        [
            *_FFMPEG,
            *_INPUT,
            "-ss",
            f"{start:.3f}",
            "-t",
            f"{duration:.3f}",
            "-i",
            str(path.absolute()),
            "-map",
            "0:a:0",
            "-ac",
            "1",
            "-ar",
            "16000",
            "-f",
            "s16le",
            "pipe:1",
        ],
        "Could not decode the audio for transcription.",
        60 + duration,
    )


def beats(path: Path, duration: float) -> list[float]:
    """Return conservative beat markers from repeated audio onsets.

    Weak or irregular rhythms return no markers. The estimator does not guess
    downbeats, sections, or drops.
    """
    if not math.isfinite(duration) or duration <= 0:
        raise MediaError("Choose an audio track with a known duration.")
    info = probe(path)
    if info.kind != "audio":
        raise MediaError("Choose an audio track with an audio stream.")

    sample_rate = 11_000
    frame_samples = 220  # 20 ms
    raw = _run(
        [
            *_FFMPEG,
            *_INPUT,
            "-i",
            str(path.absolute()),
            "-t",
            f"{min(duration, 900.0):.3f}",
            "-map",
            "0:a:0",
            "-vn",
            "-ac",
            "1",
            "-ar",
            str(sample_rate),
            "-c:a",
            "pcm_s16le",
            "-f",
            "s16le",
            "pipe:1",
        ],
        "Could not analyze the soundtrack audio.",
    )
    if len(raw) < frame_samples * 2 * 250:
        return []
    samples = array.array("h")
    samples.frombytes(raw[: len(raw) - len(raw) % 2])
    if samples.itemsize != 2:
        raise MediaError("This worker cannot decode PCM audio samples.")

    envelope: list[float] = []
    for start in range(0, len(samples) - frame_samples + 1, frame_samples):
        frame = samples[start : start + frame_samples]
        envelope.append(math.sqrt(sum(sample * sample for sample in frame) / frame_samples))
    if len(envelope) < 250:
        return []

    # Positive log-energy change above a short local floor approximates a
    # broad-band onset envelope without adding a heavyweight DSP dependency.
    loudness = [math.log1p(level) for level in envelope]
    onset = [0.0] * len(loudness)
    for index in range(5, len(loudness)):
        floor = sum(loudness[index - offset] for offset in (2, 3, 4, 5)) / 4
        onset[index] = max(0.0, loudness[index] - floor)
    if max(onset, default=0.0) < 0.02:
        return []
    mean = sum(onset) / len(onset)
    centered = [value - mean for value in onset]
    variance = sum(value * value for value in centered) / len(centered)
    if variance < 1e-7:
        return []

    frame_rate = sample_rate / frame_samples
    min_lag = max(1, math.ceil(frame_rate * 0.30))
    max_lag = min(math.floor(frame_rate * 1.50), len(centered) // 6)
    if max_lag < min_lag:
        return []
    best_lag, best_score = 0, 0.0
    for lag in range(min_lag, max_lag + 1):
        count = len(centered) - lag
        correlation = sum(centered[i] * centered[i - lag] for i in range(lag, len(centered)))
        score = correlation / (count * variance)
        if score > best_score:
            best_lag, best_score = lag, score
    if best_lag == 0 or best_score < 0.12:
        return []
    # Prefer the faster metrical interpretation when it has substantial support;
    # accents every other beat commonly make the slower period look stronger.
    half_lag = best_lag // 2
    if half_lag >= min_lag:
        count = len(centered) - half_lag
        half_score = sum(
            centered[i] * centered[i - half_lag] for i in range(half_lag, len(centered))
        ) / (count * variance)
        if half_score >= best_score * 0.55:
            best_lag = half_lag

    phase_scores: list[float] = []
    for phase in range(best_lag):
        hits = [
            max(onset[max(0, index - 1) : min(len(onset), index + 2)])
            for index in range(phase, len(onset), best_lag)
        ]
        phase_scores.append(sum(hits) / max(1, len(hits)))
    phase = max(range(best_lag), key=phase_scores.__getitem__)
    if phase_scores[phase] < mean + math.sqrt(variance):
        return []
    return [
        round(index / frame_rate, 3)
        for index in range(phase, len(onset), best_lag)
        if index > 0 and index / frame_rate < min(duration, info.duration)
    ]


def _look(style: str) -> str | None:
    if style == "clean":
        return None
    if style == "cinematic":
        return "eq=contrast=1.08:saturation=0.92:brightness=-0.01,colorbalance=rs=-0.015:bs=0.02,vignette=PI/5"
    if style == "punchy":
        return "eq=contrast=1.14:saturation=1.22:brightness=0.01,unsharp=5:5:0.45:3:3:0"
    raise MediaError("Choose the clean, cinematic, or punchy look.")


def _track(focus: tuple[tuple[float, float], ...], offset: float) -> str:
    """Piecewise-linear centre position in clip time, as an FFmpeg expression."""
    points = [(max(0.0, s - offset), min(1.0, max(0.0, x))) for s, x in focus]
    expr = f"{points[-1][1]:.4f}"
    for (t0, x0), (t1, x1) in reversed(list(zip(points, points[1:], strict=False))):
        if t1 > t0:
            expr = f"if(lt(t,{t1:.3f}),{x0:.4f}+({x1 - x0:.4f})*(t-{t0:.3f})/{t1 - t0:.3f},{expr})"
    return f"if(lt(t,{points[0][0]:.3f}),{points[0][1]:.4f},{expr})"


def _transition(kind: str, index: int, count: int, length: float) -> str:
    """Effects inside each cut, so transitions never shift captions or beats."""
    if kind == "flash" and index:
        return "fade=t=in:st=0:d=0.12:color=white,"
    if kind == "dip":
        edges = ["fade=t=in:st=0:d=0.2"] if index else []
        if index < count - 1 and length > 0.5:
            edges.append(f"fade=t=out:st={length - 0.2:.3f}:d=0.2")
        return "".join(e + "," for e in edges)
    if kind in {"cut", "flash", "dip"}:
        return ""
    raise MediaError("Choose a cut, flash or dip transition.")


def _framing(
    fit: str, width: int, height: int, focus: tuple = (), offset: float = 0.0, tag: str = ""
) -> str:
    if fit == "cover" and focus:
        # A 9:16 slice of a wide shot loses shooters away from the crowd of players, so
        # vertical output shows a square window over a blurred copy of the same footage.
        ratio = "1" if height > width else f"({width}/{height})"
        window = (
            f"crop=w='min(iw,iw*{ratio}/dar)':h='min(ih,ih*dar/{ratio})'"
            f":x='max(0,min(iw-ow,({_track(focus, offset)})*iw-ow/2))':y='(ih-oh)/2'"
        )
        if height <= width:
            return f"{window},scale={width}:{height},setsar=1"
        return (
            f"split[bg{tag}][fg{tag}];[bg{tag}]{_framing('cover', width, height)},"
            f"boxblur=20:2[bb{tag}];[fg{tag}]{window},scale={width}:{width},setsar=1[ff{tag}];"
            f"[bb{tag}][ff{tag}]overlay=0:(H-h)/2"
        )
    if fit == "cover":
        # Crop in source pixels first to avoid scaling ultra-wide frames to huge buffers.
        ratio = f"({width}/{height})"
        return (
            f"crop=w='min(iw,iw*{ratio}/dar)':h='min(ih,ih*dar/{ratio})',"
            f"scale={width}:{height},setsar=1"
        )
    if fit == "contain":
        return (
            f"scale=w='max(2,trunc(min({width},{height}*dar)/2)*2)'"
            f":h='max(2,trunc(min({height},{width}/dar)/2)*2)',setsar=1,"
            f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:black"
        )
    raise MediaError("Choose cover or contain for each clip.")


def _ass(
    captions: list[tuple[float, float, str]],
    width: int,
    height: int,
    duration: float,
    watermark: str | None = None,
    color: str = "FFFFFF",
) -> str:
    """Bottom-centred bold captions and a corner watermark. Text never enters the filter graph."""

    def stamp(seconds: float) -> str:
        cs = round(seconds * 100)
        return f"{cs // 360000}:{cs // 6000 % 60:02}:{cs // 100 % 60:02}.{cs % 100:02}"

    def clean(text: str) -> str:
        # Braces and backslashes are ASS override syntax, never spoken words.
        safe = text.replace("\\", "/").replace("{", "(").replace("}", ")")
        return " ".join(safe.split())

    size = round(height * 0.045)
    bgr = color[4:6] + color[2:4] + color[0:2]
    lines = [
        "[Script Info]",
        "ScriptType: v4.00+",
        f"PlayResX: {width}",
        f"PlayResY: {height}",
        "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, OutlineColour, Bold, Outline, "
        "Shadow, Alignment, MarginL, MarginR, MarginV",
        f"Style: Caption,DejaVu Sans,{size},&H00{bgr},&H00000000,1,{max(2, size // 12)},"
        f"0,2,{width // 12},{width // 12},{round(height * 0.18)}",
        f"Style: Mark,DejaVu Sans,{round(size * 0.6)},&H40FFFFFF,&H80000000,1,1,"
        f"0,9,{width // 20},{width // 20},{height // 30}",
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Text",
    ]
    if watermark:
        lines.append(f"Dialogue: 1,{stamp(0)},{stamp(duration)},Mark,{clean(watermark)}")
    for start, end, text in captions:
        lines.append(f"Dialogue: 0,{stamp(start)},{stamp(end)},Caption,{clean(text)}")
    return "\n".join(lines) + "\n"


def _encode(
    args: list[str], duration: float, progress: Callable[[int], None], cwd: Path | None = None
) -> None:
    """Poll even when FFmpeg is silent so stalled jobs can be cancelled."""
    try:
        process = subprocess.Popen(
            args,
            cwd=cwd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )
    except OSError as exc:
        raise MediaError("Could not start FFmpeg on this worker.") from exc

    deadline = time.monotonic() + 300 + 20 * duration
    percent = 0
    pending = b""
    try:
        with selectors.DefaultSelector() as selector:
            assert process.stdout is not None
            selector.register(process.stdout, selectors.EVENT_READ)
            while process.poll() is None:
                if time.monotonic() > deadline:
                    raise MediaError("Rendering exceeded its time limit.")
                if selector.select(timeout=1):
                    chunk = os.read(process.stdout.fileno(), 4096)
                    if not chunk:
                        selector.unregister(process.stdout)
                    pending += chunk
                    *lines, pending = pending.split(b"\n")
                    for line in lines:
                        if line.startswith(b"out_time_us="):
                            value = line.partition(b"=")[2]
                            if value.isdigit():
                                percent = max(percent, min(99, int(int(value) / 10000 / duration)))
                progress(percent)
            if process.returncode:
                raise MediaError("Encoding failed. Check source files and available storage.")
    finally:
        if process.poll() is None:
            process.kill()
        process.wait()
        if process.stdout is not None:
            process.stdout.close()


def render(
    clips: list[Clip],
    soundtrack: Path | None,
    source_volume: float,
    music_volume: float,
    width: int,
    height: int,
    output: Path,
    progress: Callable[[int], None],
    style: Literal["clean", "cinematic", "punchy"] = "clean",
    captions: list[tuple[float, float, str]] | None = None,
    watermark: str | None = None,
    caption_color: str = "FFFFFF",
    transition: Literal["cut", "flash", "dip"] = "cut",
) -> None:
    """Encode once, verify the partial file, then atomically expose the finished MP4."""
    if not clips or not all(0 <= v <= 1 for v in (source_volume, music_volume)):
        raise MediaError("A timeline needs video clips and valid audio levels.")
    if not all(isinstance(n, int) and 2 <= n <= 4096 and n % 2 == 0 for n in (width, height)):
        raise MediaError("Output dimensions must be even and between 2 and 4096.")
    look = _look(style)

    args = [*_FFMPEG, "-progress", "pipe:1", "-nostats", "-filter_complex_threads", "2"]
    filters: list[str] = []
    duration = 0.0
    for i, clip in enumerate(clips):
        if not 0 <= clip.start < clip.end or not math.isfinite(clip.end):
            raise MediaError("Invalid clip boundaries.")
        length = clip.end - clip.start
        duration += length
        # AVI indexes can point past reference frames. Decode forward for AVI,
        # but use accurate input seeks for other containers to avoid decoding hours.
        seek = clip.start if clip.path.suffix.lower() != ".avi" else 0.0
        offset = clip.start - seek
        args.extend(_INPUT)
        if seek:
            args.extend(["-ss", f"{seek:.6f}"])
        args.extend(["-t", f"{length + offset:.6f}", "-i", str(clip.path.absolute())])
        filters.append(
            f"[{i}:V:0]trim=start={offset:.6f},setpts=PTS-STARTPTS,fps=30,"
            f"{_framing(clip.fit, width, height, clip.focus, clip.start, str(i))},"
            f"{look + ',' if look else ''}"
            f"{_transition(transition, i, len(clips), length)}"
            f"format=yuv420p[v{i}]"
        )
        audio = (
            f"[{i}:a:0]aresample=48000:first_pts=0,atrim=start={offset:.6f},asetpts=PTS-STARTPTS,apad"
            if clip.has_audio
            else "anullsrc=r=48000:cl=stereo"
        )
        filters.append(
            f"{audio},atrim=duration={length:.6f},asetpts=PTS-STARTPTS,volume={clip.volume:.6f},"
            f"aformat=sample_fmts=fltp:channel_layouts=stereo[a{i}]"
        )
    streams = "".join(f"[v{i}][a{i}]" for i in range(len(clips)))
    filters.append(f"{streams}concat=n={len(clips)}:v=1:a=1[outv][source]")
    video_out = "[outv]"
    if captions or watermark:
        # FFmpeg runs inside the stage directory, so the file name needs no escaping.
        filters.append("[outv]ass=filename=captions.ass[captioned]")
        video_out = "[captioned]"
    filters.append(f"[source]volume={source_volume:.6f}[original]")
    audio_out = "[original]"
    if soundtrack is not None:
        # An infinite input loop can keep FFmpeg 6 running after the output closes.
        # Bound repetitions by the timeline without caching the entire track in RAM.
        track = probe(soundtrack)
        if track.kind != "audio" or track.duration < 0.01:
            raise MediaError("Select a valid audio file for the soundtrack.")
        loops = max(0, math.ceil(duration / track.duration) - 1)
        args.extend([*_INPUT, "-stream_loop", str(loops), "-i", str(soundtrack.absolute())])
        filters.extend(
            [
                f"[{len(clips)}:a:0]aresample=48000,atrim=duration={duration:.6f},"
                f"asetpts=PTS-STARTPTS,volume={music_volume:.6f}[music]",
                "[original][music]amix=inputs=2:duration=first:normalize=0,"
                "alimiter=limit=0.97:level=0:latency=1[mix]",
            ]
        )
        audio_out = "[mix]"

    with tempfile.TemporaryDirectory(dir=output.parent) as stage:
        partial = Path(stage).absolute() / "render.mp4"
        if captions or watermark:
            subtitles = _ass(captions or [], width, height, duration, watermark, caption_color)
            (Path(stage) / "captions.ass").write_text(subtitles, "utf-8")
        args.extend(
            [
                "-filter_complex",
                ";".join(filters),
                "-map",
                video_out,
                "-map",
                audio_out,
                "-map_metadata",
                "-1",
                "-map_chapters",
                "-1",
                "-c:v",
                "libx264",
                "-threads",
                "2",
                "-preset",
                "veryfast",
                "-crf",
                "19",
                "-pix_fmt",
                "yuv420p",
                "-r",
                "30",
                "-c:a",
                "aac",
                "-b:a",
                "192k",
                "-ar",
                "48000",
                "-ac",
                "2",
                "-t",
                f"{duration:.6f}",
                "-movflags",
                "+faststart",
                str(partial),
            ]
        )
        _encode(args, duration, progress, cwd=Path(stage))
        info = probe(partial)
        if (
            (info.width, info.height) != (width, height)
            or not info.has_audio
            or abs(info.duration - duration) > 0.15 + len(clips) / 30
        ):
            raise MediaError("The rendered video did not match the timeline.")
        partial.replace(output)
    progress(100)
