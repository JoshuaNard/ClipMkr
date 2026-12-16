"""Find where the action is, so landscape footage can be reframed for vertical video.

YOLOX-S (Apache-2.0, COCO classes) runs on the worker CPU. Frames never leave the machine.
"""

import hashlib
import urllib.request
from functools import cache
from pathlib import Path
from typing import Any

import numpy as np

from . import media, storage

MODEL_URL = "https://github.com/Megvii-BaseDetection/YOLOX/releases/download/0.1.1rc0/yolox_s.onnx"
MODEL_SHA256 = "c5c2d13e59ae883e6af3b45daea64af4833a4951c92d116ec270d9ddbe998063"
PERSON = 0
SIZE = 640
FPS = 4.0
# Fastest pan, in frame widths a second: a fast break crosses the court in under a second.
PAN = 1.5
# The frame starts moving this long before the play does.
LEAD = 0.15


def _grid() -> tuple[np.ndarray, np.ndarray]:
    grids, strides = [], []
    for stride in (8, 16, 32):
        n = SIZE // stride
        yv, xv = np.meshgrid(np.arange(n), np.arange(n), indexing="ij")
        grids.append(np.stack((xv, yv), 2).reshape(-1, 2))
        strides.append(np.full((n * n, 1), stride))
    return np.concatenate(grids), np.concatenate(strides)


@cache
def _session() -> Any:
    import onnxruntime as ort

    ort.disable_telemetry_events()
    path = storage.root() / "models" / "yolox_s.onnx"
    if not path.is_file():
        path.parent.mkdir(exist_ok=True)
        partial = path.with_suffix(".part")
        with urllib.request.urlopen(MODEL_URL, timeout=60) as response, partial.open("wb") as f:
            while chunk := response.read(1 << 20):
                f.write(chunk)
        partial.replace(path)
    with path.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != MODEL_SHA256:
            path.unlink()
            raise media.MediaError("The detection model download was corrupt. Try again.")
    options = ort.SessionOptions()
    options.intra_op_num_threads = 4
    return ort.InferenceSession(str(path), options, providers=["CPUExecutionProvider"])


def _floor(frame: np.ndarray) -> np.ndarray:
    """Colour bins (3 bits a channel) that cover the court in the middle of a wide shot."""
    h, w = frame.shape[:2]
    band = frame[int(0.55 * h) : int(0.8 * h), int(0.25 * w) : int(0.75 * w)].astype(int) >> 5
    bins = np.bincount((band[..., 0] * 64 + band[..., 1] * 8 + band[..., 2]).ravel(), minlength=512)
    return bins >= 0.05 * bins.sum()


def detect(frame: np.ndarray) -> list[tuple[float, float]]:
    """Players standing on the court, as (x centre, height), one per person.

    Full-resolution 640-pixel tiles keep distant players large enough to detect. Fans are
    excluded because the floor just below their feet is not the court's colour.
    """
    session = _session()
    grid, stride = _grid()
    height, width = frame.shape[:2]
    floor = _floor(frame)
    xs = sorted({*range(0, max(1, width - SIZE), SIZE), max(0, width - SIZE)})
    ys = sorted({0, max(0, height - SIZE)})
    found: list[tuple[float, float, float, float]] = []
    for y0 in ys:
        for x0 in xs:
            tile = np.full((SIZE, SIZE, 3), 114, np.uint8)
            crop = frame[y0 : y0 + SIZE, x0 : x0 + SIZE]
            tile[: crop.shape[0], : crop.shape[1]] = crop
            blob = tile.transpose(2, 0, 1)[None].astype(np.float32)
            out = session.run(None, {session.get_inputs()[0].name: blob})[0][0]
            centre = (out[:, :2] + grid) * stride + (x0, y0)
            size = np.exp(out[:, 2:4]) * stride
            score = out[:, 4] * out[:, 5 + PERSON]
            for i in np.flatnonzero(score > 0.5):
                cx, cy, h = float(centre[i, 0]), float(centre[i, 1]), float(size[i, 1])
                fx, fy = int(min(width - 1, max(0, cx))), int(min(height - 1, cy + h / 2 + 3))
                b, g, r = (int(c) >> 5 for c in frame[fy, fx])
                if 0.08 * height < h < 0.45 * height and floor[b * 64 + g * 8 + r]:
                    found.append((float(score[i]), cx, cy, h))
    # Each player fires many overlapping boxes; keep the strongest one per person.
    people: list[tuple[float, float, float, float]] = []
    for s, cx, cy, h in sorted(found, reverse=True):
        if all(abs(cx - x) > h / 3 or abs(cy - y) > h / 3 for _, x, y, _ in people):
            people.append((s, cx, cy, h))
    return [(cx, h) for _, cx, _, h in people]


def track(detections: list[list[tuple[float, float]]], width: int) -> list[float]:
    """Smoothed horizontal centre (0 to 1) per frame: the middle of the players on court.

    The ball is not tracked: a general detector mistakes heads and logos for it.
    """
    raw: list[float] = []
    for people in detections:
        raw.append(
            float(np.median([x for x, _ in people])) / width
            if people
            else (raw[-1] if raw else 0.5)
        )
    # A centred median drops one-off misdetections without smearing real moves, so a
    # switch of play lands on time; the pan limit only stops jolts at camera cuts.
    smooth = [float(np.median(raw[max(0, i - 1) : i + 2])) for i in range(len(raw))]
    step = PAN / FPS
    for i in range(1, len(smooth)):
        smooth[i] = smooth[i - 1] + max(-step, min(step, smooth[i] - smooth[i - 1]))
    return smooth


def focus(
    path: Path, start: float, end: float, width: int, height: int
) -> list[tuple[float, float]]:
    """Keyframes of (source seconds, centre x) following the action within [start, end]."""
    scale = 1080 / height
    w, h = round(width * scale / 2) * 2, 1080
    raw = media.frames(path, start, end - start, FPS, w, h)
    count = len(raw) // (w * h * 3)
    frames = np.frombuffer(raw[: count * w * h * 3], np.uint8).reshape(count, h, w, 3)
    centres = track([detect(frame) for frame in frames], w)
    return [
        (round(max(start, start + i / FPS - LEAD), 3), round(x, 4)) for i, x in enumerate(centres)
    ]
