# Local media processing

The Celery worker needs FFmpeg and FFprobe on its PATH. Use FFmpeg 6 or newer with libx264 and the AAC encoder. The CPU renderer needs no API keys. Run the media checks from `apps/backend` with `uv run pytest tests/test_media.py`. They use the [bundled CC0 wildlife recording](../apps/backend/tests/fixtures/README.md), including its original sound.

## Import

Uploads are stored under server-generated names. FFprobe inspects timed streams, duration and dimensions, accounting for quarter-turn display rotation on phone recordings. Embedded cover art is ignored. FFmpeg decodes a frame for each video thumbnail. It can take longer to process footage than to upload it.

The worker accepts supported codecs in MP4/MOV/M4A, Matroska/WebM, AVI, MP3, WAV, FLAC, Ogg, raw AAC and AIFF. A matching extension alone is insufficient. Inputs are limited to local files and a list of container demuxers. Playlists, MPEG-TS and remote imports are unsupported. Each input may contain up to 16 streams and the main video must be at most 8,192 pixels on each axis and 8,192 × 4,320 pixels in total. Inspection and thumbnail extraction each have a 45-second timeout.

Source previews depend on browser codec support. If an original will not play in your browser, try an H.264 MP4 with AAC audio. Keep originals available while jobs use them. A valid header and thumbnail cannot guarantee every frame decodes.

## Export

1. Save an ordered timeline of cuts, each with source ID, start and end in seconds, and framing. Each cut must last at least 0.1 seconds. Edits support up to 50 cuts and one hour of total material.
2. The worker resolves media paths from the saved version and supplies FFmpeg with argument arrays. Each cut seeks to its source time. **Cover** crops around the center and fills the canvas. **Contain** fits the entire shot and pads empty space with black bars. The renderer applies the source display orientation and normalizes frame rate, pixel format and pixel aspect ratio before concatenation.
3. Audio is mixed in stereo at 48 kHz. Each clip has its own level from zero to one. Missing source audio is padded with silence so later cuts stay aligned. Source and soundtrack gains run from zero to one. The soundtrack starts at the beginning, repeats if shorter than the edit and is trimmed at the end. A limiter controls peaks when mixing. Prompt plans place cuts on beats detected in the soundtrack. See [Sources](SOURCES.md).
4. The optional look applies one fixed filter chain to every cut: clean is unchanged, cinematic is lower saturation with a slight vignette, and punchy is higher contrast and saturation with sharpening.
5. The worker encodes H.264 at 30 fps with AAC audio in a fast-start MP4. The default is 1080 × 1920. Output choices also include 720 × 1280, 1920 × 1080, 1080 × 1080 and 1080 × 1350. Cut points are subject to frame rounding.
6. Progress comes from encoded timestamps. The worker checks for cancellation while encoding and stops FFmpeg when interrupted. FFprobe checks dimensions, audio presence and duration before the file is moved into place. A failed or interrupted encode discards its temporary file. The job must succeed before preview or download.

Use a shorter timeline or 720 × 1280 if a job exceeds available CPU or memory. Each clip opens a decoder, so many large inputs can exhaust memory even when running one job at a time. A render has a time limit of five minutes plus twenty times the timeline duration. Check disk space and the worker log before retrying failed jobs.

## Analysis and transcription

After probing, each import records scene cuts (FFmpeg scene score above 0.3 at 5 fps on a 160-pixel-wide copy) and the RMS loudness of every second of audio. This needs one extra decode of the file. If it fails or times out, the import still succeeds, and that video can't be turned into shorts until it is uploaded again.

**Transcribe speech** on a file queues a worker job. FFmpeg decodes 10-minute chunks of mono 16 kHz audio, and [faster-whisper](https://github.com/SYSTRAN/faster-whisper) runs the multilingual `base` model on the CPU with int8 weights. The first job downloads the model (about 150 MB) into `MEDIA_ROOT/models` from Hugging Face; no account or key is needed and no audio leaves the machine. Expect several minutes of CPU time per hour of speech, depending on the processor. A word that straddles a chunk boundary can be lost.

## Captions and shorts

Captions are a list of timed lines in the timeline. **Add from transcripts** maps the words spoken inside each cut to output time, three words at a time, and you can edit or delete any line before saving. The renderer writes them to an ASS subtitle file in its scratch directory and burns them in with libass (bold white text, black outline, lower third). Braces and backslashes are shown as brackets and slashes because they are subtitle syntax. Install a font such as DejaVu Sans on the worker; the Docker image includes one.

**Make shorts** on a video longer than 30 seconds creates three 30-second vertical projects. Windows start on scene cuts or every 5 seconds, score by average loudness plus a small bonus for scene changes, and never overlap. Each project includes captions when the video has been transcribed. Review and render them like any other project.

## Auto edits from long videos

**Auto edit** on an analyzed video longer than 30 seconds queues a 30-second prompt edit of that video and renders it without review. When a chosen video is more than three times the edit's length, the planner finds sudden loudness surges (at least 6 dB above the previous five seconds, at least 8 seconds apart) and cuts from five seconds before each surge to 1.5 seconds after. That usually catches the shot, the ball going in and the reaction. These cuts are never shortened to match beats; if the last one must be shorter it loses time from the start, so the end is kept.

### Reframing

When a landscape cut goes into a vertical edit, the worker samples it at 4 fps, scaled to 1080 lines, and runs [YOLOX-S](https://github.com/Megvii-BaseDetection/YOLOX) (Apache-2.0) on 640-pixel tiles at full resolution with ONNX Runtime on the CPU. It keeps one box per person and only people standing on the court: the floor just below their feet must match the colours that fill the middle of the shot, which rules out fans in the stands and courtside. The window follows the median of those players, with a three-sample centred median (which drops one-off misdetections without delaying real moves), keyframes placed 0.15 s early so the window starts moving just before the play, and a pan limit of 1.5 frame widths a second that only stops jolts at camera cuts. Vertical output shows a square window of the game over a blurred copy of the same footage, because a full-height 9:16 slice is only a third of the court's width and loses shooters away from the other players. The result is stored per clip as source-time keyframes, so trimming a clip keeps the tracking; **Centre instead** in the editor discards it.

The ball is not tracked: a general-purpose detector mistook heads and logos for it in testing and pulled the frame away from the play. Expect about 4–5 seconds of CPU time per second of reframed footage. The first use downloads the model (36 MB) from GitHub into `MEDIA_ROOT/models` and checks its SHA-256. If detection fails, the edit falls back to centre crops and says so.

### Transitions

Transitions are drawn inside each cut, so they never shift captions or beat timing: **White flash** fades the first 0.12 s of each cut in from white, and **Dip to black** fades 0.2 s out and in at every cut. Prompt edits use a flash for punchy, a dip for cinematic and straight cuts for clean. Auto edits also add captions when the video has been transcribed.

## Beat markers

`media.beats` decodes the requested length of the soundtrack, at most 15 minutes, to mono 11 kHz PCM and builds a 20 ms onset envelope. It finds the strongest autocorrelation period between 0.3 and 1.5 seconds, preferring the half period when it is well supported, and picks the best phase. Silence, weak onsets or a low correlation return no markers rather than a guess. Tests use generated pulse tones, not music.
