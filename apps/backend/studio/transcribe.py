"""Local speech recognition. The model runs on the worker CPU; audio never leaves the machine."""

from collections.abc import Callable
from functools import cache
from pathlib import Path
from typing import Any

import numpy as np

from . import media, storage

# shortcut: fixed 10-minute chunks can split a word at the boundary; overlap chunks if it shows.
CHUNK = 600.0


@cache
def _model() -> Any:
    from faster_whisper import WhisperModel

    # The first use downloads the model (about 150 MB) into the media root. No account needed.
    return WhisperModel(
        "base", device="cpu", compute_type="int8", download_root=str(storage.root() / "models")
    )


def transcribe(path: Path, duration: float, progress: Callable[[int], None]) -> dict[str, Any]:
    model = _model()
    segments: list[dict[str, Any]] = []
    language = None
    start = 0.0
    while start < duration:
        raw = media.pcm(path, start, min(CHUNK, duration - start))
        audio = np.frombuffer(raw[: len(raw) - len(raw) % 2], np.int16).astype(np.float32) / 32768
        if audio.size:
            parts, info = model.transcribe(audio, word_timestamps=True, vad_filter=True)
            language = language or info.language
            for part in parts:
                segments.append(
                    {
                        "start": round(start + part.start, 2),
                        "end": round(start + part.end, 2),
                        "text": part.text.strip(),
                        "words": [
                            [round(start + w.start, 2), round(start + w.end, 2), w.word.strip()]
                            for w in part.words or []
                        ],
                    }
                )
        start += CHUNK
        progress(min(99, int(start / duration * 100)))
    return {"language": language, "segments": segments}
