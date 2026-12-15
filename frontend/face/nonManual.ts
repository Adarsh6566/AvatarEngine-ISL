import { FACE_INDEX, FACE_NAMES } from './FaceDriver';
import {
  defaultFor, EXPRESSIONS, hasDefault, isExpressionName,
  type ExpressionName, type Shape,
} from './expressions';

/**
 * What the face does during a sign: an expression per sign, plus the grammar.
 *
 * TWO LAYERS, AND THEY ARE NOT THE SAME KIND OF THING
 * ---------------------------------------------------
 * *Expression* is the common-sense emotional reading of a sign — THANK_YOU is
 * warm, YOU_DID_A_MISTAKE is not. It belongs to the individual sign, changes
 * from one to the next, and lives in `expressions.ts`.
 *
 * *Marker* is non-manual GRAMMAR. In sign language a polar question is marked
 * by raised brows and a content question by furrowed ones; that is syntax
 * carried on the face because the hands are busy, and it scopes a whole clause
 * rather than a word. "Do you want help?" gets a questioning face because it is
 * a question, not because of how it feels.
 *
 * Keeping them apart is what lets both be right at once: "do you have a
 * problem" is a polar question (brows up) said with concern (worried mouth),
 * and a single "concerned-questioning" preset could not express that.
 *
 * WHO DECIDES
 * -----------
 * A table of sensible defaults per sign answers instantly and needs no server.
 * A model refines it with context the table cannot see — the same sign meant
 * ruefully, or a sign the table has never heard of. It chooses from the named
 * expressions and never proposes a coefficient; see
 * `backend/language/expression_llm.py` for why that line is drawn there.
 *
 * STATUS
 * ------
 * The marker shapes encode the broad conventions reported for ISL and related
 * sign languages. They have NOT been reviewed by an ISL-proficient signer, and
 * the project's audit lists that review as required before any claim is made
 * about facial grammar.
 */

export type Marker = 'yes_no' | 'wh' | 'negation' | 'topic' | 'neutral';

export interface ExpressionPlan {
  /** Grammatical non-manual, scoping the whole utterance. */
  readonly marker: Marker;
  /** How strongly the marker is held, 0..1. */
  readonly intensity: number;
  /** Gloss -> the expression that sign is performed with. */
  readonly expressions: Readonly<Record<string, ExpressionName>>;
  /** Which route decided this, so the UI can say so rather than imply. */
  readonly source: 'llm' | 'rules';
}

export const NEUTRAL_PLAN: ExpressionPlan = {
  marker: 'neutral', intensity: 0, expressions: {}, source: 'rules',
};

/**
 * Grammatical markers. Peaks stay moderate: these are held for the length of a
 * clause, and a brow pinned at 1.0 for three seconds reads as a grimace rather
 * than as syntax.
 */
const MARKER_SHAPE: Readonly<Record<Marker, Shape>> = {
  // Polar question: brows up, eyes widened.
  yes_no: {
    browInnerUp: 0.55, browOuterUpLeft: 0.60, browOuterUpRight: 0.60,
    eyeWideLeft: 0.22, eyeWideRight: 0.22,
  },
  // Content question: brows drawn down and together. The opposite brow
  // direction to a polar question, which is the single most important contrast
  // in this file — getting it backwards asks the other kind of question with a
  // face that looks perfectly fine.
  wh: {
    browDownLeft: 0.58, browDownRight: 0.58,
    eyeSquintLeft: 0.26, eyeSquintRight: 0.26,
    mouthShrugLower: 0.16,
  },
  // Negation. The headshake that normally carries it is motion, not a
  // blendshape, and this rig's head is held still by the retargeter — so the
  // face carries only the part it can.
  negation: {
    browDownLeft: 0.44, browDownRight: 0.44,
    noseSneerLeft: 0.20, noseSneerRight: 0.20,
    mouthFrownLeft: 0.22, mouthFrownRight: 0.22,
  },
  // Topic: brows up over the fronted phrase, released before the comment.
  topic: {
    browInnerUp: 0.48, browOuterUpLeft: 0.44, browOuterUpRight: 0.44,
    eyeWideLeft: 0.14, eyeWideRight: 0.14,
  },
  neutral: {},
};

/**
 * Channels the grammar OWNS when it is active.
 *
 * Expression and marker can want the same muscle in opposite directions —
 * "do you have a problem" is concerned (inner brow up, brows drawn together)
 * and a polar question (brows up and apart). Blending those gives a brow at
 * neither position and an expression that reads as neither.
 *
 * Grammar wins on the brows and lids, because a mis-set brow changes what the
 * sentence MEANS, while a mis-set mouth only changes how it feels. The
 * expression keeps the mouth and cheeks, so concern still shows.
 */
const GRAMMAR_OWNS = /^(brow|eyeWide|eyeSquint)/;

/** Fraction of a sign spent ramping on, and off. */
const ONSET = 0.18;
const RELEASE = 0.22;

const smooth = (t: number): number => {
  const x = Math.min(1, Math.max(0, t));
  return x * x * (3 - 2 * x); // smoothstep: no corner at either end
};

/**
 * How strongly the sentence-level marker is held at `t` within one sign.
 *
 * A marker scopes a CLAUSE: it ramps on at the start of the utterance, holds
 * across every sign, and releases at the end, so only the first and last carry
 * a ramp. Re-ramping per sign would make the face pulse once per word — the
 * same fault rest-padding fixed for the hands.
 *
 * `topic` is the exception: a topic is fronted and released before the comment
 * on it begins, so it lives entirely inside the first sign.
 */
function scope(marker: Marker, first: boolean, last: boolean, t: number): number {
  if (marker === 'topic') {
    if (!first) return 0;
    return Math.min(smooth(t / ONSET), smooth((1 - t) / RELEASE));
  }
  const rise = first ? smooth(t / ONSET) : 1;
  const fall = last ? smooth((1 - t) / RELEASE) : 1;
  return Math.min(rise, fall);
}

/**
 * One frame of face: this sign's expression, with the clause's grammar on top.
 *
 * Writes into `out` rather than allocating, because this runs once per rendered
 * frame.
 */
export function generateFace(
  out: Float32Array,
  plan: ExpressionPlan,
  gloss: string,
  first: boolean,
  last: boolean,
  t: number,
  blink = 0,
): Float32Array {
  out.fill(0);

  // Expression follows the sign, so it ramps within each one.
  const name = plan.expressions[gloss.toUpperCase()] ?? 'neutral';
  const weight = Math.min(smooth(t / ONSET), smooth((1 - t) / RELEASE));
  const expression = EXPRESSIONS[name];
  for (const key in expression) {
    const i = FACE_INDEX.get(key);
    if (i !== undefined) out[i] = expression[key] * weight;
  }

  // Grammar on top, overwriting the channels it owns rather than blending.
  const held = plan.intensity * scope(plan.marker, first, last, t);
  if (held > 0) {
    const shape = MARKER_SHAPE[plan.marker];
    // Clear every owned channel first, or an expression's brow survives
    // underneath a marker that simply does not mention that coefficient.
    if (Object.keys(shape).length > 0) {
      for (let i = 0; i < FACE_NAMES.length; i++) {
        if (GRAMMAR_OWNS.test(FACE_NAMES[i])) out[i] *= 1 - held;
      }
    }
    for (const key in shape) {
      const i = FACE_INDEX.get(key);
      if (i === undefined) continue;
      const v = shape[key] * held;
      if (v > out[i]) out[i] = v;
    }
  }

  if (blink > 0) {
    const l = FACE_INDEX.get('eyeBlinkLeft');
    const r = FACE_INDEX.get('eyeBlinkRight');
    // A blink overrides whatever the lids were doing; it does not add to it.
    if (l !== undefined) out[l] = Math.max(out[l], blink);
    if (r !== undefined) out[r] = Math.max(out[r], blink);
  }
  return out;
}

// ---------------------------------------------------------------- classifier

const WH = /\b(who|whose|whom|what|where|when|why|how|which)\b/i;
const POLAR_LEAD = /^\s*(do|does|did|is|are|am|was|were|can|could|will|would|shall|should|have|has|had|may|might)\b/i;
const NEGATION = /\b(not|no|never|cannot|can't|don't|doesn't|didn't|won't|isn't|aren't|nothing|none)\b/i;

/**
 * Decide marker and expressions with no model at all.
 *
 * This is the path the page runs on by default: signer.html was built to need
 * no backend and this keeps that true. Expressions come from the authored
 * per-sign table, which on a closed vocabulary is not a degraded answer — it is
 * usually the right one.
 *
 * Order matters: negation is tested before the question forms, because "don't
 * you understand" is both and the negation is the stronger marker.
 */
export function classifyLocal(text: string, glosses: readonly string[] = []): ExpressionPlan {
  const expressions: Record<string, ExpressionName> = {};
  for (const g of glosses) expressions[g.toUpperCase()] = defaultFor(g);

  const t = text.trim();
  if (!t) return { ...NEUTRAL_PLAN, expressions };

  let marker: Marker = 'neutral';
  let intensity = 0.55;
  const question = t.endsWith('?');
  if (NEGATION.test(t)) {
    marker = 'negation';
    intensity = 0.6;
  } else if (WH.test(t)) {
    marker = 'wh';
    intensity = question ? 0.8 : 0.6;
  } else if (POLAR_LEAD.test(t) || question) {
    marker = 'yes_no';
    intensity = question ? 0.8 : 0.6;
  }

  return { marker, intensity, expressions, source: 'rules' };
}

/**
 * Resolved per call rather than at module scope, so this file can be imported
 * outside a browser — the classifier and the shape tables are worth testing and
 * neither needs a `window` to exist.
 */
function apiBase(): string {
  const override = typeof window === 'undefined'
    ? null
    : new URLSearchParams(window.location.search).get('api');
  const configured = import.meta.env?.VITE_API_URL as string | undefined;
  const fallback = import.meta.env?.DEV ? 'http://127.0.0.1:8000' : '';
  return (override ?? configured ?? fallback).replace(/\/$/, '');
}

/** Short: this sits between pressing Sign and the avatar moving. */
const TIMEOUT_MS = 6000;

/**
 * Ask the model for the marker and the per-sign expressions, over the rules.
 *
 * Everything is re-validated here even though the server validates too: these
 * names index tables, and a value off the menu would silently select nothing
 * and leave a blank face with no indication why.
 */
export async function requestExpression(
  text: string,
  glosses: readonly string[],
): Promise<ExpressionPlan> {
  const local = classifyLocal(text, glosses);
  try {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), TIMEOUT_MS);
    const response = await fetch(`${apiBase()}/expression`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text, glosses }),
      signal: controller.signal,
    }).finally(() => clearTimeout(timer));
    if (!response.ok) return local;

    const data = (await response.json()) as {
      marker?: string; intensity?: number;
      expressions?: Record<string, string>; source?: string;
    };
    if (data.source !== 'llm') return local;
    if (!data.marker || !(data.marker in MARKER_SHAPE)) return local;

    // Start from the authored defaults. The model fills signs the table has no
    // opinion about and, with ?expr=llm, overrides the ones it does.
    //
    // The table wins by default because it measurably does better here. Against
    // the local 8B model on this closed vocabulary: THANK_YOU came back
    // `friendly` where the table says `happy`, and HOW_ARE_YOU came back
    // `concerned`, which is simply wrong for a greeting. On twenty-five signs
    // whose meaning does not change, an authored answer is not a degraded one —
    // it is the right one, and "it came from a model" is not a reason to ship a
    // worse face. The model's value is the marker, and every sign outside the
    // table, which is the case that grows as the vocabulary does.
    const expressions: Record<string, ExpressionName> = { ...local.expressions };
    const modelWins = typeof window !== 'undefined'
      && new URLSearchParams(window.location.search).get('expr') === 'llm';
    for (const [gloss, name] of Object.entries(data.expressions ?? {})) {
      if (!isExpressionName(name)) continue;
      const key = gloss.toUpperCase();
      if (modelWins || !hasDefault(key)) expressions[key] = name;
    }

    const intensity = typeof data.intensity === 'number' && Number.isFinite(data.intensity)
      ? Math.min(1, Math.max(0, data.intensity))
      : local.intensity;

    // The model earns its place on paraphrase — it sees that "any idea where he
    // went" is a content question with no wh-word leading it. It does NOT get
    // to overrule an explicit syntactic cue: measured against a local 8B model,
    // "do you have a problem" came back `neutral` without its question mark,
    // while the leading auxiliary makes it unambiguously polar. So a definite
    // marker from the rules survives a `neutral` from the model; every other
    // disagreement goes the model's way.
    const overruled = data.marker === 'neutral' && local.marker !== 'neutral';
    const marker = overruled ? local.marker : (data.marker as Marker);

    return {
      marker,
      intensity: overruled ? local.intensity : intensity,
      expressions,
      source: 'llm',
    };
  } catch {
    return local;
  }
}

/** For the HUD: a short human description of what the face is doing. */
export function describe(plan: ExpressionPlan, gloss?: string): string {
  const words: Record<Marker, string> = {
    yes_no: 'yes/no question',
    wh: 'wh-question',
    negation: 'negation',
    topic: 'topic',
    neutral: 'statement',
  };
  const name = gloss ? plan.expressions[gloss.toUpperCase()] : undefined;
  const shown = name ?? 'neutral';
  return plan.marker === 'neutral' ? shown : `${shown} · ${words[plan.marker]}`;
}

export { FACE_NAMES };
export type { ExpressionName };
