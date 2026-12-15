import { FACE_INDEX, FACE_NAMES } from './FaceDriver';

/**
 * A captured facial performance: the signer's own face, frame by frame.
 *
 * Produced by `offline/face/capture.py` from the same recordings the motion
 * came from, which is the point — the expression a sign is given is the one its
 * signer actually made, at the frame they made it, rather than one inferred
 * afterwards from the English words.
 *
 * Only 8 of the 25 shipped signs have one. The other 17 are the
 * greetings/pronouns corpus, whose recordings no longer exist on this machine,
 * so there is nothing to capture and never will be; those fall back to the
 * generated grammar in `nonManual.ts`.
 *
 * The file is already resampled to its sign's canonical frame count, so the
 * same playback cursor that drives the skeleton drives the face — no second
 * clock, and no drift between the hands and the brow.
 */

export interface CapturedFace {
  readonly fps: number;
  readonly frameCount: number;
  /** (frames x 51), in FACE_NAMES order. */
  readonly frames: Float32Array;
  /** Which coefficients survived the capture's cross-take agreement gate. */
  readonly kept: readonly string[];
  /** Source clips this was averaged from, for the HUD. */
  readonly takes: readonly string[];
}

interface RawFace {
  meta?: {
    schema?: string;
    fps?: number;
    frameCount?: number;
    names?: string[];
    kept?: string[];
    takes?: string[];
  };
  frames?: number[][];
}

/**
 * Parse a capture, reordering its columns into FACE_NAMES order.
 *
 * The file carries its own `names` and they are remapped rather than assumed to
 * match: a capture written by a future MediaPipe with one more blendshape would
 * otherwise silently shift every coefficient by one and put the wrong
 * expression on the face, which is the kind of bug that looks like bad data.
 */
export function parseFace(raw: unknown): CapturedFace | null {
  const data = raw as RawFace;
  const meta = data?.meta;
  const rows = data?.frames;
  if (!meta || !Array.isArray(rows) || rows.length === 0) return null;
  if (!Array.isArray(meta.names) || meta.names.length === 0) return null;

  // Column c of the file goes to slot column[c] of the output, or is dropped.
  const column = meta.names.map((n) => FACE_INDEX.get(n) ?? -1);
  const width = FACE_NAMES.length;
  const frames = new Float32Array(rows.length * width);
  for (let t = 0; t < rows.length; t++) {
    const row = rows[t];
    if (!Array.isArray(row)) continue;
    const base = t * width;
    for (let c = 0; c < column.length && c < row.length; c++) {
      const slot = column[c];
      if (slot >= 0) frames[base + slot] = row[c];
    }
  }

  return {
    fps: typeof meta.fps === 'number' ? meta.fps : 25,
    frameCount: rows.length,
    frames,
    kept: Array.isArray(meta.kept) ? meta.kept : [],
    takes: Array.isArray(meta.takes) ? meta.takes : [],
  };
}

export async function loadFace(url: string): Promise<CapturedFace | null> {
  try {
    const response = await fetch(url);
    if (!response.ok) return null;
    return parseFace(await response.json());
  } catch {
    return null;
  }
}

/**
 * Sample a capture at a fractional frame, writing into `out`.
 *
 * Interpolated for the same reason the skeleton is: the clips run at 25 or
 * 50 fps against a 60Hz-or-better display, so holding the nearest frame would
 * step the face in visible jumps on exactly the fast movements — a blink is
 * three frames at 25 fps — that most need to look continuous.
 */
export function sampleFace(face: CapturedFace, cursor: number, out: Float32Array): Float32Array {
  const width = FACE_NAMES.length;
  const last = face.frameCount - 1;
  const clamped = Math.min(Math.max(cursor, 0), last);
  const i = Math.floor(clamped);
  const t = clamped - i;
  const a = i * width;
  if (t < 1e-4 || i >= last) {
    out.set(face.frames.subarray(a, a + width));
    return out;
  }
  const b = (i + 1) * width;
  for (let c = 0; c < width; c++) {
    const p = face.frames[a + c];
    out[c] = p + (face.frames[b + c] - p) * t;
  }
  return out;
}
