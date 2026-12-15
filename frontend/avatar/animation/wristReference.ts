/**
 * Which captured joint is the wrist? The corpus carries two, and they disagree.
 *
 *   cd frontend && node --import ./scripts/ts-resolve.mjs \
 *     avatar/animation/wristReference.ts
 *
 * Read-only. Nothing is written.
 *
 * `traceWristPlacement.ts` found that the rig's wrist lands WIDER than the
 * captured `lWrist` on every test sign, so there is no wrist-placement deficit
 * against that joint. What it also found is an 11.8-13.2cm gap between the
 * corpus's two wrist joints:
 *
 *   lWrist   body pose landmark, end of the forearm   -> drives the arm and armIK
 *   lHand    hand landmarker root, hand point 0       -> every finger is measured from here
 *
 * Both are nominally the same anatomical point. They are not the same point in
 * this data, and `lHand` sits CLOSER TO THE SHOULDER than `lWrist`, which is
 * anatomically impossible: the hand root cannot be proximal to the wrist.
 *
 * One of the two is therefore misplaced, and which one decides whether a wrist
 * correction is defensible at all:
 *
 *   - if `lHand` is the reliable wrist, the arm should target it, and the
 *     separation failures follow from targeting the wrong joint;
 *   - if `lWrist` is reliable, the captured FINGER geometry is displaced
 *     wholesale and no rig-side change can recover it.
 *
 * This script decides it on anatomy and on stability, not on which answer is
 * more convenient. The test is the forearm: elbow->wrist is a bone, its length
 * is fixed, and its ratio to the upper arm is known (humerus ~33cm, radius
 * ~26cm, so about 0.75-0.85). Whichever joint yields a plausible, STABLE
 * forearm is the reliable one.
 */
import * as fs from 'node:fs';
import * as path from 'node:path';
import * as THREE from 'three';

const ROOT = path.resolve(import.meta.dirname, '..', '..', '..');
const CLIPS = path.join(ROOT, 'public/skeleton');
const TAKES = path.join(ROOT, 'offline/output/takes-oct');

const SIGNS = ['thank_you', 'please_come_to_tata_motors', 'i_help_you', 'we', 'hello'];

interface Frame { [joint: string]: [number, number, number] }

function framesOf(file: string): Frame[] {
  const raw = JSON.parse(fs.readFileSync(file, 'utf8'));
  if (!raw.frames) return [];
  return raw.frames.map((f: any) => {
    const o: Frame = {};
    for (const [k, v] of Object.entries<any>(f.joints ?? {})) if (v) o[k] = [v[0], v[1], v[2]];
    return o;
  });
}
const V = (f: Frame, n: string): THREE.Vector3 | null =>
  f[n] ? new THREE.Vector3(...f[n]) : null;

const median = (xs: number[]): number => {
  if (!xs.length) return NaN;
  const s = [...xs].sort((a, b) => a - b);
  const m = s.length >> 1;
  return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2;
};
const sd = (xs: number[]): number => {
  if (xs.length < 2) return NaN;
  const m = xs.reduce((a, c) => a + c, 0) / xs.length;
  return Math.sqrt(xs.reduce((a, c) => a + (c - m) ** 2, 0) / (xs.length - 1));
};
const cm = (u: number) => (u * 100).toFixed(2);

/** Every canonical, and every pre-average take, as one corpus to measure over. */
function allClips(): { label: string; files: string[] }[] {
  const canon = fs.readdirSync(CLIPS).filter((f) => f.endsWith('.json'))
    .map((f) => path.join(CLIPS, f));
  const takes: string[] = [];
  if (fs.existsSync(TAKES)) {
    for (const d of fs.readdirSync(TAKES)) {
      const dir = path.join(TAKES, d);
      if (!fs.statSync(dir).isDirectory()) continue;
      for (const f of fs.readdirSync(dir).filter((x) => x.endsWith('.json'))) {
        takes.push(path.join(dir, f));
      }
    }
  }
  return [
    { label: 'canonical (25 signs, post-average)', files: canon },
    { label: 'pre-average takes', files: takes },
  ];
}

function main(): void {
  console.log('\n=== PHASE 2: which wrist joint is reliable? =====================\n');

  for (const { label, files } of allClips()) {
    if (!files.length) { console.log(label + ': none found\n'); continue; }
    const spans: number[] = [];
    const upper: number[] = [];
    const foreWrist: number[] = [];
    const foreHand: number[] = [];
    const gap: number[] = [];
    /** Component of (lHand - lWrist) along the elbow->wrist axis. */
    const alongForearm: number[] = [];
    const shoulderWidth: number[] = [];
    let frames = 0;

    for (const file of files) {
      for (const f of framesOf(file)) {
        frames += 1;
        const h = V(f, 'hips');
        const hd = V(f, 'head');
        if (h && hd) spans.push(h.distanceTo(hd));
        const ls = V(f, 'lShoulder');
        const rs = V(f, 'rShoulder');
        if (ls && rs) shoulderWidth.push(ls.distanceTo(rs));
        for (const p of ['l', 'r'] as const) {
          const s = V(f, p + 'Shoulder');
          const e = V(f, p + 'Elbow');
          const w = V(f, p + 'Wrist');
          const hn = V(f, p + 'Hand');
          if (s && e) upper.push(s.distanceTo(e));
          if (e && w) foreWrist.push(e.distanceTo(w));
          if (e && hn) foreHand.push(e.distanceTo(hn));
          if (w && hn) {
            gap.push(w.distanceTo(hn));
            if (e) {
              const axis = w.clone().sub(e).normalize();
              alongForearm.push(hn.clone().sub(w).dot(axis));
            }
          }
        }
      }
    }
    const S = median(spans);
    const n = (xs: number[]) => median(xs) / S;

    console.log(label + ' -- ' + frames + ' frames, realised hips->head '
      + S.toFixed(4));
    console.log('  upper arm  (shoulder->elbow)  ' + cm(n(upper))
      + '   sd ' + cm(sd(upper) / S));
    console.log('  forearm via lWrist            ' + cm(n(foreWrist))
      + '   sd ' + cm(sd(foreWrist) / S)
      + '   ratio to upper ' + (median(foreWrist) / median(upper)).toFixed(2));
    console.log('  forearm via lHand             ' + cm(n(foreHand))
      + '   sd ' + cm(sd(foreHand) / S)
      + '   ratio to upper ' + (median(foreHand) / median(upper)).toFixed(2));
    console.log('  |lWrist - lHand|              ' + cm(n(gap))
      + '   sd ' + cm(sd(gap) / S));
    console.log('    of which along the forearm axis (+ = distal, past the wrist): '
      + cm(median(alongForearm) / S));
    console.log('  shoulder width                ' + cm(n(shoulderWidth))
      + '   sd ' + cm(sd(shoulderWidth) / S)
      + '   <- a fixed bone-to-bone span; its sd is the corpus noise floor');
    console.log('');
  }

  console.log('A real forearm is 0.75-0.85 of the upper arm. Whichever joint gives');
  console.log('that ratio, with a bone-like (small) standard deviation, is the wrist.\n');

  // ---------------------------------------------------- per-sign contact call
  console.log('\n=== PHASE 2b: does the SOURCE show contact? ======================');
  console.log('Judged on the capture alone, never on the retargeted result, and');
  console.log('reported under BOTH wrist references since they disagree.');
  console.log('A hand is ~18cm wide-open on this scale, so two hand ROOTS closer');
  console.log('than that cannot be holding apart; roots beyond ~36cm cannot touch.\n');
  console.log('sign                          min lWrist  min lHand   min tip-tip'
    + '   tip re-rooted   call');
  console.log('-'.repeat(96));
  for (const sign of SIGNS) {
    const frames = framesOf(path.join(CLIPS, sign + '.json'));
    const spans: number[] = [];
    for (const f of frames) {
      const h = V(f, 'hips');
      const hd = V(f, 'head');
      if (h && hd) spans.push(h.distanceTo(hd));
    }
    const S = median(spans);
    let mw = Infinity;
    let mh = Infinity;
    let mt = Infinity;
    let mtFixed = Infinity;
    const TIPS = ['Index4', 'Middle4', 'Ring4', 'Pinky4', 'Thumb3'];
    for (const f of frames) {
      const lw = V(f, 'lWrist');
      const rw = V(f, 'rWrist');
      const lh = V(f, 'lHand');
      const rh = V(f, 'rHand');
      if (lw && rw) mw = Math.min(mw, lw.distanceTo(rw) / S);
      if (lh && rh) mh = Math.min(mh, lh.distanceTo(rh) / S);
      // The whole hand is one rigid set of landmarks, so re-rooting it from the
      // unreliable `lHand` onto the reliable `lWrist` is a pure translation:
      // every inter-landmark direction, and therefore the entire handshape, is
      // untouched. This is the fingertip reference the rig should be judged on.
      const fixL = lw && lh ? lw.clone().sub(lh) : null;
      const fixR = rw && rh ? rw.clone().sub(rh) : null;
      for (const a of TIPS) {
        for (const b of TIPS) {
          const p = V(f, 'l' + a);
          const q = V(f, 'r' + b);
          if (!p || !q) continue;
          mt = Math.min(mt, p.distanceTo(q) / S);
          if (fixL && fixR) {
            mtFixed = Math.min(mtFixed, p.clone().add(fixL).distanceTo(q.clone().add(fixR)) / S);
          }
        }
      }
    }
    const t = mtFixed * 100;
    const call = t < 5 ? 'CONTACT' : t < 12 ? 'near-contact' : 'separated';
    console.log(sign.padEnd(30) + cm(mw).padStart(10) + cm(mh).padStart(11)
      + cm(mt).padStart(13) + cm(mtFixed).padStart(14) + '   ' + call);
  }
  console.log('');
}

main();
