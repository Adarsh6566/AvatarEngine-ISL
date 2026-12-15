/**
 * SignLibrary — the new pipeline's dictionary: written text → captured motion.
 *
 * Deliberately standalone. This pipeline performs signs ONLY from skeleton
 * streams captured off real ISL video; it shares no vocabulary, manifest, or
 * backend with the .vrma app. Adding a sign is: extract the video with
 * pipeline/ (:8001), drop the JSON in public/skeleton/, add one entry here.
 */

import { statusOf, type SignStatus } from './SignQuality';

export interface SignEntry {
  /** Gloss token, shown under the caption. */
  readonly gloss: string;
  /** Captured stream, served from public/. */
  readonly path: string;
  /** Written forms that select this sign. Phrases may contain spaces. */
  readonly words: readonly string[];
  /**
   * How the sign earns its place in the browsable vocabulary.
   *
   * 'phrase' is the default and is what the sidebar lists: signs a person
   * would go looking for, which in practice are the multi-word ones plus the
   * curated single signs the pipeline was built on.
   *
   * 'word' is a PASSIVE entry. It performs exactly like any other sign -- the
   * matcher, the LLM translator and the lecture batcher all see it, because
   * they read SIGN_LIBRARY whole -- but it does not get a card. A vocabulary
   * grows by bulk ingestion of isolated words, and listing every one of them
   * turns the sidebar into a dictionary nobody scrolls; the browse surface is
   * for phrases, and words are found by typing them.
   */
  readonly tier?: 'phrase' | 'word';
  /**
   * Display name, when the written form is not presentable.
   *
   * `words` is pre-normalised for MATCHING -- apostrophes and punctuation are
   * stripped, because `matchSigns` strips them from the user's text too. Title-
   * casing that gives "I M Hungry" and "Today S Lecture", which is fine as a
   * lookup key and wrong on a button. This is the human-facing spelling; UI
   * falls back to title-casing `words[0]` when it is absent.
   */
  readonly label?: string;
  /**
   * Validation status, attached from `data/sign_status.json` at module load.
   *
   * Independent of `tier`. `tier` says whether a sign gets a card in the browse
   * list; this says whether anyone has established that it is right. The two
   * were conflated while the only per-sign metadata was `tier`: 26 signs with a
   * known handshape defect were marked `'word'`, which hid them from the
   * sidebar and was read as if it graded them.
   *
   * A sign with no record, or with evidence missing, reads `'experimental'`.
   * See `SignQuality.ts`.
   */
  readonly status: SignStatus;
  /**
   * Where the SMPL-X bake lives, when it is not `/smplx/<slug>.glb`. Set only on
   * signs registered at runtime from the Sign Training Studio.
   */
  readonly smplx?: string;
  /** 'studio' for a sign registered at runtime by `registerSigns`. */
  readonly origin?: 'studio';
}

/** A library entry as written below: everything except the status, which is
 *  attached from the generated record rather than maintained by hand. */
type SignSpec = Omit<SignEntry, 'status'>;

/** Passive entries: in the vocabulary, out of the browse list. See `tier`. */
export const isPassive = (entry: SignEntry): boolean => entry.tier === 'word';

/**
 * Singular and plural pronouns are separate signs, because ISL marks number on
 * them: YOU is the singular point, YOU_PLURAL the plural sweep, and firing
 * either for the other signs the wrong word. Longest-phrase-first matching is
 * what keeps them apart — 'you all' and 'all of you' reach YOU_PLURAL before
 * the bare 'you' can claim the first word.
 *
 * IT is listed with the others but is the weakest entry here. English uses it
 * as a dummy subject with no referent ("it is raining"), which ISL does not
 * sign at all, and the exact matcher cannot tell that from a real one. The LLM
 * path can; the matcher will over-fire on it.
 */
const ENTRIES: readonly SignSpec[] = [
  { gloss: 'HELLO',          path: '/skeleton/hello.json',           words: ['hello', 'hi', 'hey'] },
  { gloss: 'ALRIGHT',        path: '/skeleton/alright.json',        words: ['alright', 'okay', 'ok'] },
  { gloss: 'GOOD_MORNING',   path: '/skeleton/good_morning.json',   words: ['good morning', 'morning'] },
  { gloss: 'GOOD_AFTERNOON', path: '/skeleton/good_afternoon.json', words: ['good afternoon', 'afternoon'] },
  { gloss: 'GOOD_EVENING',   path: '/skeleton/good_evening.json',   words: ['good evening', 'evening'] },
  { gloss: 'GOOD_NIGHT',     path: '/skeleton/good_night.json',     words: ['good night', 'night', 'goodnight'] },
  { gloss: 'HOW_ARE_YOU',    path: '/skeleton/how_are_you.json',    words: ['how are you', 'how are u', 'howdy'], label: 'How Are You?' },
  { gloss: 'THANK_YOU',      path: '/skeleton/thank_you.json',      words: ['thank you', 'thanks', 'thankyou', 'thank u'] },
  { gloss: 'PLEASED',        path: '/skeleton/pleased.json',        words: ['pleased', 'nice to meet you', 'glad'] },
  { gloss: 'I',              path: '/skeleton/i.json',              words: ['i', 'me', 'my', 'mine', 'myself'] },
  { gloss: 'YOU',            path: '/skeleton/you.json',            words: ['you', 'your', 'yours', 'yourself'] },
  { gloss: 'HE',             path: '/skeleton/he.json',             words: ['he', 'him', 'his'] },
  { gloss: 'SHE',            path: '/skeleton/she.json',            words: ['she', 'her', 'hers'] },
  { gloss: 'IT',             path: '/skeleton/it.json',             words: ['it', 'its'] },
  { gloss: 'WE',             path: '/skeleton/we.json',             words: ['we', 'us', 'our', 'ours'] },
  { gloss: 'YOU_PLURAL',     path: '/skeleton/you_plural.json',     words: ['you all', 'all of you', 'you people', 'y all', 'yall'], label: 'You (plural)' },
  { gloss: 'THEY',           path: '/skeleton/they.json',           words: ['they', 'them', 'their', 'theirs'] },

  // October 2026 recordings. A SENTENCE rather than a single sign, so the
  // phrase has to beat its own parts in the longest-match scan -- 'i help you'
  // is four words and LONGEST already allows that, so it wins over I and YOU
  // signed separately, which is the intended reading.
  { gloss: 'I_HELP_YOU',     path: '/skeleton/i_help_you.json',           words: ['i help you'], label: 'I Help You' },

  // The rest of the October set. Sentences again, and all one-handed or
  // two-handed phrases rather than single signs -- no single-word alias is
  // given for a whole sentence, because typing 'sorry' should not perform
  // 'I AM SORRY'. 'hungry' is the one exception: the phrase is the sign.
  { gloss: 'DOUBT_IS_CLEAR', path: '/skeleton/doubt_is_clear.json', words: ['doubt is clear', 'the doubt is clear', 'doubt cleared'], label: 'The Doubt Is Clear' },
  { gloss: 'IM_HUNGRY', path: '/skeleton/i_m_hungry.json', words: ['i m hungry', 'i am hungry', 'im hungry', 'hungry'], label: "I'm Hungry" },
  { gloss: 'PLEASE_COME_TO_TATA_MOTORS', path: '/skeleton/please_come_to_tata_motors.json', words: ['please come to tata motors', 'come to tata motors'], label: 'Please Come to Tata Motors' },
  { gloss: 'TODAYS_LECTURE', path: '/skeleton/today_s_lecture.json', words: ['today s lecture', 'todays lecture', 'today lecture'], label: "Today's Lecture" },
  { gloss: 'YOU_DID_A_MISTAKE', path: '/skeleton/you_did_a_mistake.json', words: ['you did a mistake', 'you made a mistake'], label: 'You Made a Mistake' },

  // The two one-handed signs recovered once the hand screen stopped judging a
  // take on the hand resting at the signer's side (offline/canonical/hands.py).
  //
  // Keys are pre-normalised: matchSigns lowercases and turns every non-word
  // character into a space, while LOOKUP is built from `words` verbatim. So
  // "you're" has to be spelled 'you re' to ever be found.
  //
  // The slug keeps the source folder's misspelling ("BEAUTUFUL") because the
  // extractor derives it from the folder name and a rebuild would write that
  // filename again. Only the path is affected; the gloss and everything a user
  // types are spelled correctly.
  { gloss: 'DO_YOU_HAVE_A_PROBLEM', path: '/skeleton/do_you_have_a_problem.json', words: ['do you have a problem', 'do you have any problem'], label: 'Do You Have a Problem?' },
  { gloss: 'YOU_ARE_BEAUTIFUL', path: '/skeleton/you_are_beautuful.json', words: ['you are beautiful', 'you re beautiful', 'youre beautiful'], label: "You're Beautiful" },

  // The three sentences the October studio session appeared unable to build:
  // every take failed the unsolved-hand screen, leaving fewer than three to
  // average, and `build.py` skipped them.
  //
  // That was never a tracking failure. The rejected frames are the signer
  // standing at REST before and after the sign, hands at her sides and below
  // the frame edge, where no estimator could solve them; the clips run 3.8-6.2s
  // with the sign occupying about half, and the screen was counting the
  // padding. Trimmed to the signing stretch (offline/canonical/trim.py) the
  // same takes score 9-26% unsolved against a 50% threshold, and these three
  // come from the same studio recordings as every sentence above them.
  // See docs/HANDSHAPE_CLARITY.md §11.
  //
  // 'i m sorry' has to be spelled with the apostrophe already normalised away,
  // like 'i m hungry' above. 'sorry' alone stays mapped to the single SORRY
  // sign in the word tier: typing one word should not perform a sentence.
  { gloss: 'DO_YOU_UNDERSTAND', path: '/skeleton/do_you_understand.json', words: ['do you understand', 'did you understand', 'you understand'], label: 'Do You Understand?' },
  { gloss: 'I_HAVE_A_DOUBT', path: '/skeleton/i_have_a_doubt.json', words: ['i have a doubt', 'i have doubt', 'i have a question'], label: 'I Have a Doubt' },
  { gloss: 'IM_SORRY', path: '/skeleton/i_m_sorry.json', words: ['i m sorry', 'i am sorry', 'im sorry'], label: "I'm Sorry" },

  // --- Passive word tier -----------------------------------------------------
  //
  // Ingested in bulk from the public `isl-isolated-40words` corpus rather than
  // recorded for this project, and marked `tier: 'word'` so they stay off the
  // browse list (see `tier` above and docs/DATASET_40WORDS.md).
  //
  // Four of the corpus's forty words survive the pipeline's quality screen as
  // NEW signs. The other thirty-six are not here because they cannot be built,
  // not because they were skipped: their footage is head-and-shoulders crops
  // with the hips out of frame, and the hips are the reference view space is
  // root-centred and scaled by. Admitting them would mean averaging over a
  // hallucinated scale. The measurement is in the doc.
  //
  // These sit OUTSIDE the studio corpus's quality envelope -- wider take
  // spread, more hand repair -- which is the honest reason they are passive
  // and not promoted alongside the recorded signs.
  //
  // FRIEND built too, and is deliberately NOT here. Its hands interpenetrate
  // in a configuration the clearance pass cannot open at all -- it collides
  // and the solver moves it by nothing -- which `handClearance.test.ts`
  // catches as a sign that collided but was never altered. That is the test
  // doing its job, so the asset is withheld rather than the gate relaxed.
  // See docs/DATASET_40WORDS.md for its numbers and how to rebuild it.
  { gloss: 'HOSPITAL', path: '/skeleton/hospital.json', words: ['hospital', 'hospitals'], tier: 'word' },
  { gloss: 'MARKET',   path: '/skeleton/market.json',   words: ['market', 'markets'],     tier: 'word' },
  { gloss: 'SCHOOL',   path: '/skeleton/school.json',   words: ['school', 'schools'],     tier: 'word' },

  // --- Bulk ingest, 2026-10-30 -------------------------------------------
  //
  // 26 signs averaged from the public `isl-isolated-40words` corpus, almost all
  // of it ISL500. Shipped on an explicit call to take them as they are, with
  // rollback as the safety net -- see docs/BULK_INGEST_ROLLBACK.md for the one
  // command that removes them.
  //
  // WHAT IS WRONG WITH THEM, stated here because it is not visible from the
  // files: the ARM path is sound, the HANDSHAPE is not. Across these clips the
  // finger channel carries LESS variation between signers than the arm channel
  // does (ratio 0.62-0.81, where real handshape variation reads above 1.0),
  // the tracker saw a hand in 76% of frames against INCLUDE's 100%, and 29% of
  // what is there was reconstructed rather than observed. None of the 35 built
  // signs clears the quality envelope the recorded corpus sets.
  //
  // In ISL handshape is phonemic, so a correct arm path with a reconstructed
  // hand is a DIFFERENT sign, not a rougher one. They are `tier: 'word'`, so
  // they stay off the browse list and are reached only by typing them.

  { gloss: 'COME', path: '/skeleton/come.json', words: ['come', 'coming'], tier: 'word' },
  { gloss: 'DRINK', path: '/skeleton/drink.json', words: ['drink', 'drinking'], tier: 'word' },
  { gloss: 'EAT', path: '/skeleton/eat.json', words: ['eat', 'eating'], tier: 'word' },
  { gloss: 'FATHER', path: '/skeleton/father.json', words: ['father', 'dad', 'papa'], tier: 'word' },
  { gloss: 'FOOD', path: '/skeleton/food.json', words: ['food'], tier: 'word' },
  { gloss: 'FRIEND', path: '/skeleton/friend.json', words: ['friend', 'friends'], tier: 'word' },
  { gloss: 'GO', path: '/skeleton/go.json', words: ['go', 'going'], tier: 'word' },
  { gloss: 'GOODBYE', path: '/skeleton/goodbye.json', words: ['goodbye', 'bye'], tier: 'word' },
  { gloss: 'HELP', path: '/skeleton/help.json', words: ['help', 'helping'], tier: 'word' },
  { gloss: 'MOTHER', path: '/skeleton/mother.json', words: ['mother', 'mom', 'mumma'], tier: 'word' },
  { gloss: 'NO', path: '/skeleton/no.json', words: ['no', 'not'], tier: 'word' },
  { gloss: 'PLEASE', path: '/skeleton/please.json', words: ['please'], tier: 'word' },
  { gloss: 'READ', path: '/skeleton/read.json', words: ['read', 'reading'], tier: 'word' },
  { gloss: 'SISTER', path: '/skeleton/sister.json', words: ['sister'], tier: 'word' },
  { gloss: 'SIT', path: '/skeleton/sit.json', words: ['sit', 'sitting'], tier: 'word' },
  { gloss: 'SORRY', path: '/skeleton/sorry.json', words: ['sorry'], tier: 'word' },
  { gloss: 'STOP', path: '/skeleton/stop.json', words: ['stop'], tier: 'word' },
  { gloss: 'STUDENT', path: '/skeleton/student.json', words: ['student'], tier: 'word' },
  { gloss: 'TEA', path: '/skeleton/tea.json', words: ['tea'], tier: 'word' },
  { gloss: 'TEACHER', path: '/skeleton/teacher.json', words: ['teacher'], tier: 'word' },
  { gloss: 'TODAY', path: '/skeleton/today.json', words: ['today'], tier: 'word' },
  { gloss: 'WATER', path: '/skeleton/water.json', words: ['water'], tier: 'word' },
  { gloss: 'WHAT', path: '/skeleton/what.json', words: ['what'], tier: 'word' },
  { gloss: 'WHERE', path: '/skeleton/where.json', words: ['where'], tier: 'word' },
  { gloss: 'WRITE', path: '/skeleton/write.json', words: ['write', 'writing'], tier: 'word' },
  { gloss: 'YES', path: '/skeleton/yes.json', words: ['yes'], tier: 'word' },

  // --- Single-take signs ---------------------------------------------
  //
  // The last four of the forty. These have one to three clips, and the
  // builder needs three usable takes before averaging means anything, so
  // each of these IS one signer's performance rather than a consensus --
  // built by offline/experiments/single_take.py, through the same
  // post-processing every averaged canonical gets.
  //
  // That makes them weaker than the rest in a specific way: an average
  // cancels the independent part of each take's tracking noise and a
  // single take keeps all of its own. They also come from CISLR and the
  // ISLRTC dictionary, the two smallest and most heavily cropped sources.
  // They complete the vocabulary; they are not evidence that four clips
  // are enough.
  { gloss: 'BROTHER', path: '/skeleton/brother.json', words: ['brother'], tier: 'word' },
  { gloss: 'HOME', path: '/skeleton/home.json', words: ['home', 'house'], tier: 'word' },
  { gloss: 'STAND', path: '/skeleton/stand.json', words: ['stand', 'standing'], tier: 'word' },
  { gloss: 'WHEN', path: '/skeleton/when.json', words: ['when'], tier: 'word' },
];

/**
 * The vocabulary, each entry carrying its validation status.
 *
 * Order and membership are exactly `ENTRIES` above — the status is attached,
 * nothing is filtered. A sign the record does not mention still appears, as
 * `'experimental'`; hiding an unverified sign would make the catalogue lie by
 * omission, and the point is that it cannot be MISTAKEN for a validated one.
 */
const SHIPPED: readonly SignEntry[] = ENTRIES.map((entry) => ({
  ...entry,
  status: statusOf(entry.gloss),
}));

/**
 * One array for the life of the page. `registerSigns` refills it in place, so
 * every module that imported SIGN_LIBRARY sees signs added at runtime.
 */
const LIBRARY: SignEntry[] = [...SHIPPED];
export const SIGN_LIBRARY: readonly SignEntry[] = LIBRARY;

/** One recognised sign in a sentence, with the text that selected it. */
export interface SignMatch {
  readonly entry: SignEntry;
  readonly text: string;
}

let LOOKUP: ReadonlyMap<string, SignEntry> = new Map();
/** Longest phrase in the library, in words — bounds the match window. */
let LONGEST = 1;

function index(): void {
  LOOKUP = new Map(SIGN_LIBRARY.flatMap((entry) => entry.words.map((w) => [w, entry] as const)));
  LONGEST = Math.max(1, ...[...LOOKUP.keys()].map((w) => w.split(' ').length));
}
index();

const listeners = new Set<() => void>();

/** Called after `registerSigns` changes the library. Returns an unsubscribe. */
export function onLibraryChange(fn: () => void): () => void {
  listeners.add(fn);
  return () => listeners.delete(fn);
}

/** A sign built in the Sign Training Studio, as `/studio/library` lists it. */
export interface StudioSign {
  readonly slug: string;
  readonly gloss: string;
  readonly name: string;
  readonly words: readonly string[];
  /** Absolute URLs. */
  readonly skeleton: string;
  readonly smplx: string;
}

/**
 * Make Studio-built signs playable now, without a rebuild.
 *
 * Replaces the previous Studio set entirely: a sign that is no longer listed
 * (deleted, or gone stale when its clips changed) disappears, and a shipped sign
 * it had overridden comes back exactly as shipped.
 *
 *  - Same gloss as a shipped sign: the Studio motion REPLACES the shipped motion.
 *    The shipped words are kept and the Studio's added, so everything that
 *    selected the sign still does.
 *  - New gloss: appended. A Studio word already owned by a shipped sign is NOT
 *    taken from it - the server refuses that at creation, and this refuses it
 *    again rather than let a live sign silently steal a word.
 *
 * Every Studio sign is `experimental`: nobody has reviewed it.
 */
export function registerSigns(signs: readonly StudioSign[]): void {
  const byGloss = new Map(signs.map((s) => [s.gloss, s]));
  const owned = new Map(SHIPPED.flatMap((e) => e.words.map((w) => [w, e.gloss] as const)));
  const next: SignEntry[] = SHIPPED.map((e) => {
    const s = byGloss.get(e.gloss);
    if (!s) return e;
    byGloss.delete(e.gloss);
    return {
      ...e, path: s.skeleton, smplx: s.smplx, origin: 'studio', status: 'experimental',
      words: [...new Set([...e.words, ...s.words])],
    };
  });
  for (const s of byGloss.values()) {
    const words = s.words.filter((w) => !owned.has(w));
    if (!words.length) continue;
    next.push({
      gloss: s.gloss, path: s.skeleton, smplx: s.smplx, words, label: s.name,
      origin: 'studio', status: 'experimental',
    });
  }
  LIBRARY.splice(0, LIBRARY.length, ...next);
  index();
  for (const fn of listeners) fn();
}

/**
 * Split text into the signs that perform it, longest phrase first.
 *
 * "good morning" is ONE sign, not GOOD + MORNING, so phrases have to win over
 * their own first word. Unknown words are skipped rather than fingerspelled —
 * this pipeline has no letter clips, only captured signs.
 */
export function matchSigns(text: string): SignMatch[] {
  const words = text
    .toLowerCase()
    .replace(/[^\w\s]/g, ' ')
    .split(/\s+/)
    .filter(Boolean);

  const out: SignMatch[] = [];
  let i = 0;

  while (i < words.length) {
    let matched = false;
    for (let length = Math.min(LONGEST, words.length - i); length >= 1; length -= 1) {
      const phrase = words.slice(i, i + length).join(' ');
      const entry = LOOKUP.get(phrase);
      if (entry) {
        out.push({ entry, text: phrase });
        i += length;
        matched = true;
        break;
      }
    }
    if (!matched) i += 1;
  }

  // Collapse a sign that immediately repeats itself. Pronouns made this real:
  // "they told them about their work" selects THEY three times from three
  // different words, which performs the sign three times over for one clause
  // and, in the lecture pipeline, spends three sign-durations on a segment that
  // may be shorter than one. Distinct signs either side of a repeat are kept,
  // so "we thank you, we begin" still signs WE twice.
  return out.filter((m, i) => i === 0 || m.entry !== out[i - 1].entry);
}

/**
 * Written forms for the "Knows: ..." hint strip.
 *
 * Browsable entries only. The hint is a one-line sample of what to type, and
 * passive word entries would bury the phrases it exists to advertise under a
 * dictionary. They still perform when typed -- see `tier`.
 */
export function knownPhrases(): string[] {
  return SIGN_LIBRARY.filter((e) => !isPassive(e)).map((e) => e.words[0]);
}
