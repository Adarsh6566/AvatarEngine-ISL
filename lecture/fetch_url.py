"""Fetch a lecture from a URL so it can be transcribed like an uploaded file.

Finding recordings with a clearly framed lecturer is the practical bottleneck in
testing this pipeline, and most of what exists is streamed rather than offered
as a download. yt-dlp closes that gap for any site it supports.

It also reports what it fetched, which matters more here than usual. This
pipeline's whole purpose is to reuse a person's likeness, so who the speaker is
and under what licence their recording was published are not incidental
metadata — they are the terms under which the output may be used at all. The
licence is passed through to the caller rather than quietly discarded.
"""

from __future__ import annotations

import shutil
from dataclasses import dataclass
from pathlib import Path


def ffmpeg_path() -> str | None:
    """ffmpeg, from PATH or from the imageio-ffmpeg wheel.

    It is needed because sites now serve video and audio as SEPARATE streams
    that have to be spliced back together — YouTube in particular has all but
    stopped offering the combined "progressive" formats that need no splicing,
    so asking only for those gets "Requested format is not available" rather
    than a lower-quality file.

    imageio-ffmpeg ships a binary in the virtualenv, so this works without a
    system-wide install; a real ffmpeg on PATH is preferred when present.
    """
    found = shutil.which("ffmpeg")
    if found:
        return found
    try:
        import imageio_ffmpeg

        path = imageio_ffmpeg.get_ffmpeg_exe()
        return path if Path(path).exists() else None
    except Exception:
        return None


def _format_for(max_height: int, can_merge: bool) -> str:
    """What to ask yt-dlp for, given whether streams can be spliced.

    Without ffmpeg the only option is a single file already carrying both
    tracks, which many sites no longer offer — hence the plain `best` at the
    end, which may arrive silent. Transcription of a silent file yields no
    segments, which is at least a legible outcome rather than a crash.
    """
    if can_merge:
        return (
            f"bestvideo[height<={max_height}]+bestaudio/"
            f"best[height<={max_height}]/best"
        )
    # vcodec/acodec != none is what makes this a single file with both tracks.
    return (
        f"best[height<={max_height}][vcodec!=none][acodec!=none]/"
        f"best[vcodec!=none][acodec!=none]/best"
    )


@dataclass(frozen=True)
class FetchedVideo:
    path: Path
    title: str
    duration: float
    uploader: str
    license: str | None
    webpage_url: str
    extractor: str

    def to_dict(self) -> dict:
        return {
            "title": self.title,
            "duration": round(self.duration, 2),
            "uploader": self.uploader,
            "license": self.license,
            "webpage_url": self.webpage_url,
            "source": self.extractor,
        }


class FetchError(RuntimeError):
    pass


def fetch(url: str, dest_dir: Path, max_height: int = 480, max_duration: float = 3600.0) -> FetchedVideo:
    """Download `url` into `dest_dir` and describe what came back.

    Capped at 480p, which is a reliability setting more than a speed one. The
    download is where this fails: YouTube drops connections partway, and on a
    222s lecture the video stream is ~7MB against ~3.4MB of audio, so most of
    the exposure to that is video nobody needs at full size. The pipeline wants
    audio plus a frame clear enough to find a person; 480p gives both, and there
    is less of it to interrupt.

    `max_duration` is a guard, not a preference. Whisper is roughly a tenth of
    real time, so an unnoticed three-hour stream would sit transcribing for
    twenty minutes with nothing to show; better to refuse it and say why.
    """
    try:
        from yt_dlp import YoutubeDL
    except ImportError as e:  # pragma: no cover
        raise FetchError("yt-dlp is not installed (pip install yt-dlp)") from e

    dest_dir.mkdir(parents=True, exist_ok=True)

    ffmpeg = ffmpeg_path()
    options: dict = {
        "format": _format_for(max_height, ffmpeg is not None),
        "outtmpl": str(dest_dir / "%(id)s.%(ext)s"),
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "restrictfilenames": True,
    }
    if ffmpeg:
        # yt-dlp looks for ffmpeg on PATH; the wheel's copy is not there.
        options["ffmpeg_location"] = ffmpeg

    # Long downloads get their connection dropped partway
    # (ConnectionResetError 10054) often enough that a single attempt is not
    # dependable — the same URL that fails will usually succeed on a retry.
    #
    # http_chunk_size is what actually helps: it splits the download into
    # separate ranged requests, so a reset costs one chunk rather than the whole
    # file, and the retry resumes instead of starting over.
    options.update(
        {
            "retries": 5,
            "fragment_retries": 5,
            "file_access_retries": 3,
            "socket_timeout": 30,
            "http_chunk_size": 5 * 1024 * 1024,
            "continuedl": True,
        }
    )

    with YoutubeDL(options) as ydl:
        try:
            # Probe first so an over-long video is refused before it is fetched,
            # not after.
            info = ydl.extract_info(url, download=False)
        except Exception as e:
            # "Unsupported URL" means yt-dlp has no reader for the site at all
            # (Frame.io review links, Google Drive previews, most file-sharing
            # pages): they serve an app, not a video. Say what to do instead of
            # passing yt-dlp's message through.
            if "Unsupported URL" in str(e):
                raise FetchError(
                    "This site can't be read from a link (it shows a web page, not a video). "
                    "Download the video from the site, then use “Choose video…”."
                ) from e
            raise FetchError(f"could not read {url}: {e}") from e

        if info is None:
            raise FetchError(f"nothing found at {url}")
        if info.get("_type") == "playlist":
            raise FetchError("that URL is a playlist; give a single video")

        duration = float(info.get("duration") or 0.0)
        if duration > max_duration:
            raise FetchError(
                f"video is {duration / 60:.0f} minutes, over the {max_duration / 60:.0f} minute limit"
            )

        try:
            info = ydl.extract_info(url, download=True)
        except Exception as e:
            # A dropped connection is the common failure and it is not the
            # user's fault, so say what happened and what to do rather than
            # printing a socket error. This is intermittent: the same URL that
            # fails here usually succeeds on the next attempt.
            text = str(e)
            if any(s in text.lower() for s in ("reset", "aborted", "timed out", "10054")):
                raise FetchError(
                    "the site dropped the connection partway through the download "
                    "(this is intermittent — trying again usually works, or use "
                    "Choose video… with a local file)"
                ) from e
            raise FetchError(f"download failed: {e}") from e

        path = Path(ydl.prepare_filename(info))
        if not path.exists():
            # Merging video and audio can change the extension from what the
            # template predicted.
            candidates = sorted(dest_dir.glob(f"{info.get('id', '*')}.*"))
            if not candidates:
                raise FetchError("download reported success but produced no file")
            path = candidates[0]

    return FetchedVideo(
        path=path,
        title=info.get("title") or path.stem,
        duration=float(info.get("duration") or 0.0),
        uploader=info.get("uploader") or info.get("channel") or "unknown",
        license=info.get("license"),
        webpage_url=info.get("webpage_url") or url,
        extractor=info.get("extractor_key") or "unknown",
    )
