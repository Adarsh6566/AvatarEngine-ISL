"""Serve the segment picker: choose, per clip, which part is the sign.

    python offline/tools/segment_picker/server.py \
        --clips "C:/Users/DELL/AppData/Local/Temp/islrtc50" \
        --suggestions offline/output/islrtc50/suggestions.json \
        --segments offline/output/islrtc50/segments.json

Then open http://127.0.0.1:8777/.

WHY A PERSON HAS TO DO THIS
---------------------------
A data.gov dictionary entry is often not one lexical sign. `factor` runs 58.7s
and contains eight separate bursts of signing, because the entry DEFINES the
concept rather than citing a sign. `propose_segments.py` can find the bursts
but cannot know which one is the sign and which is the explanation around it --
the first burst is as likely to be a fingerspelled label or the word MATH.

So the bursts are proposed and a person chooses. The clip is shown with its
wrist-height trace under the scrubber, so where the signing happens is visible
before anything is played.

Stdlib only: http.server and json, no new dependencies. Saves after every
change, so closing the tab loses nothing.
"""

from __future__ import annotations

import argparse
import json
import mimetypes
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

HERE = Path(__file__).resolve().parent
LOCK = threading.Lock()


def build_handler(clips: Path, suggestions: Path, segments: Path):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_a):           # quiet; the page is the UI
            pass

        def _send(self, code: int, body: bytes, ctype: str,
                  extra: dict | None = None) -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            # The page fetches its own origin only; no caching so a re-save is
            # always reflected.
            self.send_header("Cache-Control", "no-store")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:                                  # noqa: N802
            path = unquote(urlparse(self.path).path)
            if path in ("/", "/index.html"):
                return self._send(200, (HERE / "index.html").read_bytes(),
                                  "text/html; charset=utf-8")
            if path == "/api/state":
                sug = json.loads(suggestions.read_text(encoding="utf-8"))
                seg = (json.loads(segments.read_text(encoding="utf-8"))
                       if segments.exists() else {})
                return self._send(200, json.dumps({"clips": sug, "segments": seg})
                                  .encode("utf-8"), "application/json")
            if path.startswith("/clip/"):
                return self._video(path[len("/clip/"):])
            return self._send(404, b"not found", "text/plain")

        def _video(self, slug: str) -> None:
            """Serve one clip, honouring Range so the scrubber can seek."""
            # Resolved and checked against the clips root: a slug is data from
            # the suggestions file, and a traversal would otherwise read
            # anything on disk.
            d = (clips / slug).resolve()
            if clips.resolve() not in d.parents and d != clips.resolve():
                return self._send(403, b"outside clips root", "text/plain")
            got = sorted(d.glob("*.mp4")) if d.is_dir() else []
            if not got:
                return self._send(404, b"no clip", "text/plain")
            f = got[0]
            size = f.stat().st_size
            ctype = mimetypes.guess_type(f.name)[0] or "video/mp4"
            rng = self.headers.get("Range")
            if not rng or not rng.startswith("bytes="):
                return self._send(200, f.read_bytes(), ctype,
                                  {"Accept-Ranges": "bytes"})
            start_s, _, end_s = rng[len("bytes="):].partition("-")
            start = int(start_s or 0)
            end = int(end_s) if end_s else size - 1
            end = min(end, size - 1)
            with f.open("rb") as fh:
                fh.seek(start)
                chunk = fh.read(end - start + 1)
            self.send_response(206)
            self.send_header("Content-Type", ctype)
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            self.send_header("Content-Length", str(len(chunk)))
            self.end_headers()
            self.wfile.write(chunk)

        def do_POST(self) -> None:                                 # noqa: N802
            if unquote(urlparse(self.path).path) != "/api/segments":
                return self._send(404, b"not found", "text/plain")
            n = int(self.headers.get("Content-Length", 0))
            try:
                payload = json.loads(self.rfile.read(n) or b"{}")
            except json.JSONDecodeError as e:
                return self._send(400, str(e).encode(), "text/plain")
            # Written under a lock and through a temp file: the page saves on
            # every keystroke-sized change, and a half-written segments.json
            # would be read by the build step as truth.
            with LOCK:
                tmp = segments.with_suffix(".tmp")
                segments.parent.mkdir(parents=True, exist_ok=True)
                tmp.write_text(json.dumps(payload, indent=1), encoding="utf-8")
                tmp.replace(segments)
            return self._send(200, b'{"ok":true}', "application/json")

    return Handler


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--clips", required=True, type=Path)
    ap.add_argument("--suggestions", required=True, type=Path)
    ap.add_argument("--segments", required=True, type=Path)
    ap.add_argument("--port", type=int, default=8777)
    a = ap.parse_args()

    handler = build_handler(a.clips.resolve(), a.suggestions, a.segments)
    srv = ThreadingHTTPServer(("127.0.0.1", a.port), handler)
    print(f"segment picker on http://127.0.0.1:{a.port}/")
    print(f"  clips       {a.clips}")
    print(f"  saving to   {a.segments}")
    print("  Ctrl-C to stop")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nstopped")


if __name__ == "__main__":
    main()
