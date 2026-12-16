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
PERSON, BALL = 0, 32
SIZE = 640
FPS = 3.0
# Below this the detector mistakes heads and logos for the ball.
BALL_SCORE = 0.45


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


def detect(frame: np.ndarray) -> tuple[list[tuple[float, float, float]], float | None]:
    """On-court player centres (x, y, height) and the ball's x if confidently found.

    Full-resolution 640-pixel tiles keep a broadcast basketball large enough to detect.
    """
    session = _session()
    grid, stride = _grid()
    height, width = frame.shape[:2]
    xs = sorted({*range(0, max(1, width - SIZE), SIZE), max(0, width - SIZE)})
    ys = sorted({0, max(0, height - SIZE)})
    people: list[tuple[float, float, float]] = []
    ball, ball_score = None, BALL_SCORE
    for y0 in ys:
        for x0 in xs:
            tile = np.full((SIZE, SIZE, 3), 114, np.uint8)
            crop = frame[y0 : y0 + SIZE, x0 : x0 + SIZE]
            tile[: crop.shape[0], : crop.shape[1]] = crop
            blob = tile.transpose(2, 0, 1)[None].astype(np.float32)
            out = session.run(None, {session.get_inputs()[0].name: blob})[0][0]
            centre = (out[:, :2] + grid) * stride + (x0, y0)
            size = np.exp(out[:, 2:4]) * stride
            person = out[:, 4] * out[:, 5 + PERSON]
            for i in np.flatnonzero(person > 0.5):
                cx, cy, h = float(centre[i, 0]), float(centre[i, 1]), float(size[i, 1])
                # Players are mid-sized and below the upper stands.
                if 0.08 * height < h < 0.45 * height and cy > 0.3 * height:
                    people.append((cx, cy, h))
            i = int(np.argmax(out[:, 4] * out[:, 5 + BALL]))
            score = float(out[i, 4] * out[i, 5 + BALL])
            if score > ball_score:
                ball, ball_score = float(centre[i, 0]), score
    return people, ball


def track(
    detections: list[tuple[list[tuple[float, float, float]], float | None]], width: int
) -> list[float]:
    """Smoothed horizontal centre (0 to 1) per frame: the ball when its path is plausible,
    otherwise the middle of the players, otherwise the previous position."""
    raw: list[float] = []
    last_ball: float | None = None
    for people, ball in detections:
        previous = raw[-1] if raw else 0.5
        if ball is not None and (last_ball is None or abs(ball - last_ball) < 0.25 * width):
            target = ball / width
            last_ball = ball
        elif people:
            target = float(np.median([p[0] for p in people])) / width
            last_ball = None
        else:
            target = previous
        raw.append(target)
    # A centred moving average, then a pan speed limit, keeps the virtual camera steady.
    smooth = [float(np.mean(raw[max(0, i - 2) : i + 3])) for i in range(len(raw))]
    for i in range(1, len(smooth)):
        step = smooth[i] - smooth[i - 1]
        smooth[i] = smooth[i - 1] + max(-0.12, min(0.12, step))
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
    return [(round(start + i / FPS, 3), round(x, 4)) for i, x in enumerate(centres)]
