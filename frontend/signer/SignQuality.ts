// The import attribute is required by Node's ESM loader, which runs this module
// in the test suite; Vite does not need it but accepts it. Without it the whole
// test file fails to load with ERR_IMPORT_ATTRIBUTE_MISSING.
import record from '../../data/sign_status.json' with { type: 'json' };

/**
 * Per-sign validation status, for the captured-motion pipeline.
 *
 * WHY THIS EXISTS
 * ---------------
 * The library shipped 26 signs whose arm path is sound and whose HANDSHAPE is
 * not, and that fact lived in a comment in `SignLibrary.ts`. Handshape is
 * phonemic in ISL, so such a sign is a different sign rather than a rougher
 * one — and nothing in the data, the types or the runtime said so. The
 * application could not mark one, could not rank signs for review, and could
 * not tell afterwards whether a rebuild had improved one.
 *
 * The record is generated offline by `offline/tools/build_quality_records.py`
 * from build reports the pipeline already wrote. This module only reads it.
 *
 * WHAT A STATUS DOES AND DOES NOT MEAN
 * ------------------------------------
 * `geometrically_reviewed` is a statement about measured agreement between a
 * canonical and the takes it came from. It is NOT a statement about meaning.
 * Only `linguistically_reviewed` and `production_validated` make that claim,
 * and they require a named ISL-proficient reviewer and a recorded protocol —
 * neither of which exists for any sign today.
 *
 * FAILING SAFE
 * ------------
 * Every unknown reduces to `experimental`: a sign missing from the record, a
 * record written to a schema this module does not know, a status string it does
 * not recognise. The unverified side is the safe side, and a sign that silently
 * read as validated because its evidence was missing would be the exact defect
 * this module exists to remove.
 */

/** Ordered weakest to strongest. `experimental` is the floor and the default. */
export const SIGN_STATUSES = [
  'experimental',
  'geometrically_reviewed',
  'linguistically_reviewed',
  'production_validated',
] as const;

export type SignStatus = (typeof SIGN_STATUSES)[number];

/** How much of the geometric protocol could be EVALUATED for a sign.
 *  Separate from whether it passed: `none` means no build report could be
 *  attributed to the shipped asset at all. */
export type EvidenceCompleteness = 'none' | 'partial' | 'complete';

export interface SignQuality {
  readonly gloss: string;
  readonly status: SignStatus;
  readonly evidence: EvidenceCompleteness;
  /** Defect categories on record for this sign. Empty is not a clean bill of
   *  health — it means no defect has been evidenced, which is not the same. */
  readonly defects: readonly string[];
  /** Why the status is not higher, in the generator's words. */
  readonly blockedBy: readonly string[];
  readonly structuralDefectCount: number;
  readonly linguistic: string;
}

/** The status every lookup falls back to. Named so tests can assert on it. */
export const DEFAULT_STATUS: SignStatus = 'experimental';

const SCHEMA = 'sign_status.v1';

const isStatus = (value: unknown): value is SignStatus =>
  typeof value === 'string' && (SIGN_STATUSES as readonly string[]).includes(value);

/**
 * Parse the generated record into a map keyed by gloss.
 *
 * Keyed by GLOSS rather than by slug because the gloss is what every consumer
 * of `SIGN_LIBRARY` already holds; the slug only appears inside a path.
 */
function index(): Map<string, SignQuality> {
  const out = new Map<string, SignQuality>();
  if (record.schema !== SCHEMA) {
    console.warn(
      `[SignQuality] record schema "${record.schema}" is not "${SCHEMA}" — ` +
        `every sign will read as ${DEFAULT_STATUS}`,
    );
    return out;
  }
  for (const [slug, raw] of Object.entries(record.signs)) {
    const entry = raw as Record<string, unknown>;
    const gloss = typeof entry.gloss === 'string' ? entry.gloss : null;
    if (!gloss) {
      console.warn(`[SignQuality] record entry "${slug}" has no gloss — skipped`);
      continue;
    }
    // An unrecognised status is not passed through. It would otherwise be a
    // string the UI cannot label and a test cannot bound.
    const status = isStatus(entry.status) ? entry.status : DEFAULT_STATUS;
    if (!isStatus(entry.status)) {
      console.warn(
        `[SignQuality] ${gloss}: unknown status ${JSON.stringify(entry.status)} — ` +
          `reading as ${DEFAULT_STATUS}`,
      );
    }
    out.set(gloss, {
      gloss,
      status,
      evidence:
        entry.evidence === 'complete' || entry.evidence === 'partial' ? entry.evidence : 'none',
      defects: Array.isArray(entry.defects) ? entry.defects.filter((d) => typeof d === 'string') : [],
      blockedBy: Array.isArray(entry.blocked_by)
        ? entry.blocked_by.filter((d): d is string => typeof d === 'string')
        : [],
      structuralDefectCount:
        typeof entry.structural_defect_count === 'number' ? entry.structural_defect_count : 0,
      linguistic: typeof entry.linguistic === 'string' ? entry.linguistic : 'unreviewed',
    });
  }
  return out;
}

const BY_GLOSS = index();

/** The full quality record for a gloss, or null when it has none. */
export function qualityOf(gloss: string): SignQuality | null {
  return BY_GLOSS.get(gloss) ?? null;
}

/** The status for a gloss. A gloss with no record reads as `experimental`. */
export function statusOf(gloss: string): SignStatus {
  return BY_GLOSS.get(gloss)?.status ?? DEFAULT_STATUS;
}

/** True only for a sign that has passed BOTH gates. Nothing does today. */
export const isProductionValidated = (status: SignStatus): boolean =>
  status === 'production_validated';

/** Short label for a chip or badge. */
export const STATUS_LABEL: Readonly<Record<SignStatus, string>> = {
  experimental: 'Experimental',
  geometrically_reviewed: 'Geometry checked',
  linguistically_reviewed: 'ISL reviewed',
  production_validated: 'Validated',
};

/**
 * One line of explanation for a tooltip.
 *
 * Deliberately says what the status does NOT establish: "geometry checked" on
 * its own invites the reading that the sign is correct, which is the misreading
 * the whole record exists to prevent.
 */
export const STATUS_TITLE: Readonly<Record<SignStatus, string>> = {
  experimental:
    'Experimental: not production-validated. Geometric evidence is missing or ' +
    'did not pass, and no ISL reviewer has seen it.',
  geometrically_reviewed:
    'Geometry checked: agrees with the recordings it was built from. This says ' +
    'nothing about whether the sign means what its label says.',
  linguistically_reviewed:
    'Reviewed by an ISL-proficient reviewer under a recorded protocol.',
  production_validated: 'Passed both the geometric and the ISL review gate.',
};
