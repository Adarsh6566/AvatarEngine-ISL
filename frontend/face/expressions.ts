/**
 * Named facial expressions, authored rather than captured.
 *
 * WHY THESE DID NOT NEED TO BE RECORDED
 * ------------------------------------
 * The 51 coefficients this avatar exposes are ARKit blendshapes, which are a
 * named, FACS-derived parameterisation: `browInnerUp` is the inner-brow raise,
 * `cheekSquintLeft` is the orbicularis oculi, `mouthFrownRight` is the lip
 * corner depressor. "Happy" and "sad" are long-established COMBINATIONS of
 * those, not data that has to be measured from a particular person — which is
 * why a table is the right shape for this and a capture is not. The captured
 * performances remain available (`?face=captured`), but they are one signer's
 * version of one utterance, at about 120 px of face, and for a default
 * expression an authored shape is both cleaner and more controllable.
 *
 * WHAT IS DELIBERATELY ABSENT
 * ---------------------------
 * There is no "questioning" expression here, and that is not an oversight.
 * Questions are GRAMMAR in sign language, not mood — a polar question raises
 * the brows, a content question furrows them — and `nonManual.ts` already
 * carries that as a separate layer which composes on top of these. Putting a
 * "questioning" emotion here too would mean two systems fighting over the same
 * brows with no rule about which wins.
 *
 * A NOTE ON SMILES
 * ----------------
 * `happy` engages the eyes (`cheekSquint`, a little `eyeSquint`) and `friendly`
 * does not. That distinction is the difference between a felt smile and a
 * social one, and a mouth-only smile held for two seconds is the single easiest
 * way to make an avatar look insincere. Both are useful; they are not
 * interchangeable.
 *
 * Values are moderate throughout because these are HELD for the length of a
 * sign, not flashed. A coefficient at 1.0 is a grimace after half a second.
 */

export type ExpressionName =
  | 'neutral'
  | 'friendly'
  | 'happy'
  | 'sad'
  | 'apologetic'
  | 'concerned'
  | 'thinking'
  | 'surprised'
  | 'emphatic';

export const EXPRESSION_NAMES: readonly ExpressionName[] = [
  'neutral', 'friendly', 'happy', 'sad', 'apologetic',
  'concerned', 'thinking', 'surprised', 'emphatic',
];

export type Shape = Readonly<Record<string, number>>;

export const EXPRESSIONS: Readonly<Record<ExpressionName, Shape>> = {
  neutral: {},

  // A social smile: the mouth only. Polite, open, not claiming to be moved.
  friendly: {
    mouthSmileLeft: 0.34, mouthSmileRight: 0.34,
    mouthDimpleLeft: 0.12, mouthDimpleRight: 0.12,
  },

  // A felt smile: the eyes join in. cheekSquint is the orbicularis oculi, the
  // muscle a polite smile does not recruit and a real one cannot suppress.
  happy: {
    mouthSmileLeft: 0.52, mouthSmileRight: 0.52,
    cheekSquintLeft: 0.30, cheekSquintRight: 0.30,
    eyeSquintLeft: 0.18, eyeSquintRight: 0.18,
    mouthDimpleLeft: 0.16, mouthDimpleRight: 0.16,
  },

  // Inner brows up with the outer corners left down, lip corners pulled down.
  // The raised INNER brow is what separates sadness from a simple frown.
  sad: {
    browInnerUp: 0.46,
    mouthFrownLeft: 0.34, mouthFrownRight: 0.34,
    eyeLookDownLeft: 0.16, eyeLookDownRight: 0.16,
    mouthShrugLower: 0.18,
  },

  // Sadness softened and turned outward: a small contrite mouth rather than a
  // pulled one, lids lowered. What a signer's face does over "I'm sorry".
  apologetic: {
    browInnerUp: 0.40,
    mouthPressLeft: 0.22, mouthPressRight: 0.22,
    mouthShrugLower: 0.24,
    eyeLookDownLeft: 0.22, eyeLookDownRight: 0.22,
    eyeSquintLeft: 0.12, eyeSquintRight: 0.12,
  },

  // Inner brow raised AND brows drawn together — the worry combination. Either
  // alone reads as sadness or as anger; it is the pair that reads as concern.
  concerned: {
    browInnerUp: 0.42,
    browDownLeft: 0.26, browDownRight: 0.26,
    eyeWideLeft: 0.14, eyeWideRight: 0.14,
    mouthPressLeft: 0.20, mouthPressRight: 0.20,
  },

  // Brows slightly down, gaze off-axis, mouth closed and working. Gaze is what
  // sells it: a thinking face that keeps looking straight ahead reads as a
  // stare.
  thinking: {
    browDownLeft: 0.24, browDownRight: 0.24,
    eyeLookUpLeft: 0.26, eyeLookUpRight: 0.26,
    eyeLookOutLeft: 0.20, eyeSquintLeft: 0.14,
    mouthPressLeft: 0.26, mouthPressRight: 0.26,
    mouthPucker: 0.12,
  },

  surprised: {
    browInnerUp: 0.58, browOuterUpLeft: 0.56, browOuterUpRight: 0.56,
    eyeWideLeft: 0.40, eyeWideRight: 0.40,
    jawOpen: 0.22,
  },

  // Insistence, not anger: brows down, eyes narrowed, lips pressed. Used for
  // requests and commands, where a neutral face reads as indifference.
  emphatic: {
    browDownLeft: 0.30, browDownRight: 0.30,
    eyeSquintLeft: 0.26, eyeSquintRight: 0.26,
    mouthPressLeft: 0.30, mouthPressRight: 0.30,
    noseSneerLeft: 0.10, noseSneerRight: 0.10,
  },
};

/**
 * The common-sense default for each sign in the shipped vocabulary.
 *
 * This is the fallback, and on a closed 25-sign vocabulary it is also simply
 * the right answer most of the time: THANK_YOU is warm, YOU_DID_A_MISTAKE is
 * not, and no amount of inference improves on saying so. The model earns its
 * place on context the table cannot see — the same phrase meant ruefully, or a
 * sign the table does not know — and on anything outside this list.
 *
 * Pronouns are deliberately neutral. They carry no affect of their own and
 * giving them one would put an expression on the avatar that the utterance
 * never asked for.
 */
export const SIGN_DEFAULTS: Readonly<Record<string, ExpressionName>> = {
  // Greetings and social warmth.
  HELLO: 'friendly',
  ALRIGHT: 'friendly',
  GOOD_MORNING: 'friendly',
  GOOD_AFTERNOON: 'friendly',
  GOOD_EVENING: 'friendly',
  GOOD_NIGHT: 'friendly',
  HOW_ARE_YOU: 'friendly',

  // Felt warmth.
  THANK_YOU: 'happy',
  PLEASED: 'happy',
  YOU_ARE_BEAUTIFUL: 'happy',
  DOUBT_IS_CLEAR: 'happy',       // the doubt is resolved — relief, not enquiry

  // Offers and requests.
  I_HELP_YOU: 'friendly',
  PLEASE_COME_TO_TATA_MOTORS: 'emphatic',

  // Trouble.
  DO_YOU_HAVE_A_PROBLEM: 'concerned',
  YOU_DID_A_MISTAKE: 'concerned',
  IM_HUNGRY: 'concerned',

  // Plain statements.
  TODAYS_LECTURE: 'neutral',

  // Pronouns carry no affect.
  I: 'neutral', YOU: 'neutral', HE: 'neutral', SHE: 'neutral',
  IT: 'neutral', WE: 'neutral', YOU_PLURAL: 'neutral', THEY: 'neutral',
};

export function isExpressionName(value: unknown): value is ExpressionName {
  return typeof value === 'string' && value in EXPRESSIONS;
}

/** The authored default for a gloss, or neutral for one we have no view on. */
export function defaultFor(gloss: string): ExpressionName {
  return SIGN_DEFAULTS[gloss.toUpperCase()] ?? 'neutral';
}

/**
 * Whether the table has an OPINION about this sign, as opposed to returning
 * neutral because it has never heard of it.
 *
 * The difference matters when deciding whether a model may override: the
 * pronouns are deliberately neutral and should stay that way, while a sign
 * absent from the table is exactly the case a model is there to answer.
 */
export function hasDefault(gloss: string): boolean {
  return gloss.toUpperCase() in SIGN_DEFAULTS;
}
