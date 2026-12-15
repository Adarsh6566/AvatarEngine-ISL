# Ingesting signs from the data.gov ISL dictionary

**Status:** tooling built 2026-10-31. Nothing shipped from it yet.
**Source:** [`silentone0725/Indian_Sign_Language_Data.gov_Rencoded`](https://huggingface.co/datasets/silentone0725/Indian_Sign_Language_Data.gov_Rencoded)
(ISLRTC / Government of India, MIT, 13,665 videos). See
`docs/ISLRTC_DICTIONARY.md` for what the corpus is and how it compares to the
recorded studio footage.

---

## 1. The problem this tooling exists for

A dictionary entry is **not reliably one lexical sign**. Pulling 25 mathematics
terms and 25 idioms and measuring them:

| | |
|---|---|
| clips over 12 s | 27 of 50 |
| longest | `circle` at 89.5 s, `factor` at 84.4 s |
| bursts of signing inside one entry | up to 13 |
| already a single sign | 3 of 50 |

`factor` is a minute and a half containing eight separate stretches of signing,
because the entry **defines** the concept in ISL rather than citing a sign.
Nothing can pick the lexical sign out of that automatically: the first burst is
as likely to be a fingerspelled label, or the sign for MATH.

Two further findings from actually watching them:

- The `(Math)` entries are **lesson videos at 1280×720** — a presenter standing
  beside a whiteboard with a diagram and a burnt-in English caption, not a
  citation against a plain background. Hands are smaller in frame than the
  1920×1080 word entries measured in `docs/ISLRTC_DICTIONARY.md` §2.
- The idiom entries are 1920×1080 but mostly long, with the idiom signed once
  and then explained.

So the shape of an entry has to be inspected before it is trusted, and a person
has to choose what part of it is the sign.

## 2. The pipeline

```bash
# 0. fetch (one directory per sign, one mp4 inside)
#    See the MATH / IDIOM lists in the scratch fetch script, or any selection.

# 1. trace the signing, in VIDEO time, and propose candidate bursts
python offline/tools/propose_segments.py \
    --clips <clips-dir> --manifest <manifest.json> \
    --out <out>/suggestions.json

# 2. H.264 proxies, because the source is HEVC (see §3)
python offline/tools/make_proxies.py \
    --clips <clips-dir> --out <proxy-dir>

# 3. choose, by hand, which part of each clip is the sign
python offline/tools/segment_picker/server.py \
    --clips <proxy-dir> --suggestions <out>/suggestions.json \
    --segments <out>/segments.json
#    then open http://127.0.0.1:8777/

# 4. cut the chosen range out of the ORIGINAL (full resolution)
python offline/tools/cut_segments.py \
    --clips <clips-dir> --segments <out>/segments.json --out <out>/cuts

# 5. extract with trimming OFF -- the cut IS the trim
python -m offline.cropped.extract --source <out>/cuts \
    --cache <out>/takes --no-trim

# 6. build one canonical per sign from its single take
python -m offline.experiments.single_take --cache <out>/takes \
    --out <out>/canon --signs <slugs...>

# 7. SignLibrary fragment for a human to paste
python offline/tools/add_dictionary_signs.py \
    --report <out>/canon/single_take_report.json --manifest <manifest.json>
```

### The picker

Keyboard-driven, because 50 clips at a minute each is otherwise an afternoon:

| key | |
|---|---|
| `Space` | play / pause |
| `←` `→` | one frame; with `Shift`, 0.5 s |
| `1`–`9` | jump to and select a proposed burst |
| `I` / `O` | set in / out at the playhead |
| `W` | whole clip |
| `L` | loop the current selection |
| `X` | mark unusable — writes nothing downstream |
| `Enter` | accept and go to the next clip |

The **wrist-height trace** is drawn under the scrubber, so where the signing
happens is visible before anything is played. Proposed bursts are the green
marks along the bottom. A selection is pre-seeded on arrival — the whole clip
if the entry already looks like one sign, otherwise its longest burst — so a
well-behaved clip is one keypress.

Clips are ordered **longest first**: the entries that need a real decision come
first, and the short ones at the end are mostly `Enter`.

Every change is saved immediately, through a temp file and a lock, so closing
the tab loses nothing and the build step never reads a half-written file.

## 3. Two defects found while building this, both worth remembering

**The trimmed stream is not the video.** `offline.cropped.extract` trims to the
signing segment by default — `circle` is 89.5 s of video and 19.8 s of extracted
stream. The first version of `propose_segments.py` read the extracted takes and
reported times against them, while the picker played the full video. Every
selection would have pointed at the wrong part of the clip. The trace is now
computed on the video, in video time, which is the only clock a person sees.

**`canPlayType` lies about HEVC.** Chromium answers `"probably"` for
`hvc1`/`hev1`, loads the file to `readyState 4`, reports no error — and renders
a flat blue rectangle, because the platform decoder is not there. The feature
test cannot be trusted; the picker gets H.264 proxies instead. ffmpeg comes
from `imageio_ffmpeg`, already installed, so this adds no dependency.

The cut is still taken from the **original at full resolution**. Transcoding
preserves timing, so a time chosen on the proxy is the same instant in the
source.

## 4. Choosing better entries in the first place

Most of the work above is only needed because the entries chosen were long
ones. **File size is a good proxy for duration** — the ~700 KB entries are 3 s
citations, the 9–14 MB ones are explanations. The HuggingFace tree API reports
sizes per folder, so a future selection can filter on size before downloading
and most clips will need no picking at all.

For the 50 in this batch that would have cut the work from 50 clips to about 10.

## 5. What is not yet decided

Whether these signs should ship at all. They are **single-take** — one
performance, no averaging, so none of the noise cancellation the studio signs
get — and the corpus measured 2.34 median handshape clarity against the studio's
4.54 (`docs/ISLRTC_DICTIONARY.md` §2). Some entries may contain **no citable
lexical sign**; `factor` and `prime_number` look like pure definitions. Those
should be marked unusable rather than cut arbitrarily.
