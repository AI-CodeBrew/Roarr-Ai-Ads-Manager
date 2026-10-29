"""Video helpers on ffmpeg: duration, joining segments, and frames for review.

ffmpeg comes from `imageio-ffmpeg` (a bundled static binary, so nothing to install on the machine)
or the system PATH. Everything runs in a temporary folder and returns bytes.
"""

import asyncio
import re
import shutil
import tempfile
from pathlib import Path

_DURATION = re.compile(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)")
_AUDIO = re.compile(r"Stream #\d+:\d+.*Audio:")


class MediaError(RuntimeError):
    pass


def ffmpeg_exe() -> str:
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:  # noqa: BLE001 - fall back to the system binary
        found = shutil.which("ffmpeg")
        if not found:
            raise MediaError("ffmpeg isn't available (pip install imageio-ffmpeg)") from None
        return found


async def _run(*args: str, check: bool = True) -> tuple[int, str]:
    proc = await asyncio.create_subprocess_exec(
        ffmpeg_exe(), "-hide_banner", *args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
    )
    _, err = await proc.communicate()
    text = err.decode(errors="replace")
    if check and proc.returncode != 0:
        raise MediaError(f"ffmpeg failed: {text.strip()[-800:]}")
    return proc.returncode or 0, text


async def _info(path: Path) -> tuple[float, bool]:
    """(duration in seconds, has an audio stream) from ffmpeg's own probe output."""
    _, text = await _run("-i", str(path), check=False)
    m = _DURATION.search(text)
    if not m:
        raise MediaError("couldn't read the video's duration")
    h, mnt, s = m.groups()
    return int(h) * 3600 + int(mnt) * 60 + float(s), bool(_AUDIO.search(text))


async def duration(data: bytes) -> float:
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "in.mp4"
        path.write_bytes(data)
        return (await _info(path))[0]


async def join(clips: list[bytes]) -> bytes:
    """Join clips end to end into one MP4 (H.264 + AAC). Re-encodes so clips with slightly different
    encodings still join cleanly; drops audio only if some clip has none."""
    if not clips:
        raise MediaError("nothing to join")
    if len(clips) == 1:
        return clips[0]
    with tempfile.TemporaryDirectory() as tmp:
        paths = []
        for i, data in enumerate(clips):
            p = Path(tmp) / f"clip{i}.mp4"
            p.write_bytes(data)
            paths.append(p)
        infos = [await _info(p) for p in paths]
        audio = all(has_audio for _, has_audio in infos)
        n = len(paths)
        # Segments of one plan share aspect and resolution; reset timestamps and pixel format so they concat.
        prep = "".join(f"[{i}:v:0]setpts=PTS-STARTPTS,format=yuv420p[v{i}];" for i in range(n))
        streams = "".join(f"[v{i}]" + (f"[{i}:a:0]" if audio else "") for i in range(n))
        graph = f"{prep}{streams}concat=n={n}:v=1:a={1 if audio else 0}[v]" + ("[a]" if audio else "")
        out = Path(tmp) / "joined.mp4"
        args = [arg for p in paths for arg in ("-i", str(p))]
        args += ["-filter_complex", graph, "-map", "[v]"]
        if audio:
            args += ["-map", "[a]", "-c:a", "aac", "-b:a", "192k"]
        args += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p"]
        args += ["-movflags", "+faststart", "-y", str(out)]
        await _run(*args)
        return out.read_bytes()


async def frames(data: bytes, count: int = 4, width: int = 768) -> list[bytes]:
    """`count` JPEG frames spread across the video (not the very first or last frame)."""
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "in.mp4"
        path.write_bytes(data)
        length, _ = await _info(path)
        out: list[bytes] = []
        for i in range(count):
            at = length * (i + 1) / (count + 1)
            jpg = Path(tmp) / f"f{i}.jpg"
            await _run(
                "-ss", f"{at:.2f}", "-i", str(path), "-frames:v", "1", "-vf", f"scale={width}:-2", "-q:v", "3",
                "-y", str(jpg),
            )  # fmt: skip
            if jpg.exists():
                out.append(jpg.read_bytes())
        return out
