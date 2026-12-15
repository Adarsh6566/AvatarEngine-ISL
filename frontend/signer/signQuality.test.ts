/**
 * The per-sign validation record: what it must never be allowed to say.
 *
 * The defect these guard against is not a crash. It is a sign with no evidence
 * reading as if it had passed — the record exists because 26 signs with a known
 * handshape defect were indistinguishable in the data from the recorded ones,
 * and a record that quietly defaulted a missing metric to a pass would restore
 * exactly that situation while looking like progress.
 *
 *     npm --prefix frontend test
 */
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { describe as group, test } from 'node:test';

import { SIGN_LIBRARY, isPassive, matchSigns } from './SignLibrary';
import {
  DEFAULT_STATUS, SIGN_STATUSES, STATUS_LABEL, STATUS_TITLE,
  isProductionValidated, qualityOf, statusOf, type SignStatus,
} from './SignQuality';

const full = JSON.parse(
  readFileSync(new URL('../../data/sign_quality.json', import.meta.url), 'utf8'),
) as {
  schema: string;
  signs: Record<string, {
    gloss: string;
    status: string;
    status_blocked_by: string[];
    geometric: Record<string, { available: boolean; value?: number; reason?: string }>;
    handshape: Record<string, { available: boolean; value?: unknown; reason?: string }>;
    geometric_gates: Record<string, { outcome: string; value?: number; reason?: string }>;
    structural: { clean: boolean; defects: string[] };
    linguistic: { status: string; reviewer: string | null; protocol: string | null };
    known_defects: { category: string; signs?: string[] }[];
    provenance: { take_ids: string[]; build_report: { available: boolean } };
  }>;
};

const defects = JSON.parse(
  readFileSync(new URL('../../data/sign_defects.json', import.meta.url), 'utf8'),
) as { findings: { id: string; category: string; signs: string[]; evidence: string[] }[] };

const records = Object.values(full.signs);

group('every entry has an explicit status', () => {
  test('all 61 library entries carry one of the four statuses', () => {
    assert.equal(SIGN_LIBRARY.length, 61, 'library size changed — update this test deliberately');
    for (const entry of SIGN_LIBRARY) {
      assert.ok(
        (SIGN_STATUSES as readonly string[]).includes(entry.status),
        `${entry.gloss}: status ${JSON.stringify(entry.status)} is not one of the four`,
      );
    }
  });

  test('every library gloss has a record, and every record a library gloss', () => {
    const library = new Set(SIGN_LIBRARY.map((e) => e.gloss));
    const recorded = new Set(records.map((r) => r.gloss));
    for (const gloss of library) {
      assert.ok(recorded.has(gloss), `${gloss} has no quality record`);
    }
    for (const gloss of recorded) {
      assert.ok(library.has(gloss), `record ${gloss} is not in the library`);
    }
  });

  test('a gloss with no record reads as the unverified floor, not as validated', () => {
    assert.equal(statusOf('NO_SUCH_GLOSS_12345'), DEFAULT_STATUS);
    assert.equal(DEFAULT_STATUS, 'experimental');
    assert.equal(qualityOf('NO_SUCH_GLOSS_12345'), null);
    assert.ok(!isProductionValidated(DEFAULT_STATUS));
  });

  test('status is independent of the browse tier', () => {
    // The two were conflated: `tier: 'word'` hid the 26 defective signs and was
    // read as if it graded them. Nothing may reintroduce that coupling.
    const byTier = new Map<boolean, Set<SignStatus>>();
    for (const e of SIGN_LIBRARY) {
      const key = isPassive(e);
      if (!byTier.has(key)) byTier.set(key, new Set());
      byTier.get(key)!.add(e.status);
    }
    // Not an equality assertion on today's values: the requirement is that the
    // status field is never DERIVED from the tier, which is checked by reading
    // it back from the record rather than from the entry.
    for (const e of SIGN_LIBRARY) {
      assert.equal(e.status, statusOf(e.gloss),
                   `${e.gloss}: entry status disagrees with the record`);
    }
    assert.ok(byTier.size > 0);
  });
});

group('missing evidence never becomes a passing result', () => {
  test('an unavailable metric carries a reason and no value', () => {
    for (const r of records) {
      for (const [name, m] of Object.entries({ ...r.geometric, ...r.handshape })) {
        if (m.available) continue;
        assert.ok(typeof m.reason === 'string' && m.reason.length > 10,
                  `${r.gloss}.${name}: unavailable without a usable reason`);
        assert.ok(!('value' in m),
                  `${r.gloss}.${name}: unavailable but carries a value`);
      }
    }
  });

  test('a gate with no evidence is indeterminate, never pass', () => {
    for (const r of records) {
      for (const [name, g] of Object.entries(r.geometric_gates)) {
        if (g.outcome === 'indeterminate') {
          assert.ok(typeof g.reason === 'string' && g.reason.length > 0,
                    `${r.gloss}.${name}: indeterminate without a reason`);
          assert.ok(!('value' in g),
                    `${r.gloss}.${name}: indeterminate but carries a value`);
        } else {
          assert.ok(['pass', 'fail'].includes(g.outcome),
                    `${r.gloss}.${name}: unknown outcome ${g.outcome}`);
        }
      }
    }
  });

  test('a sign with an indeterminate gate is not geometrically reviewed', () => {
    for (const r of records) {
      const determinate = Object.values(r.geometric_gates)
        .every((g) => g.outcome === 'pass');
      if (!determinate) {
        assert.equal(r.status, 'experimental',
                     `${r.gloss}: gates not all passing, yet status ${r.status}`);
      }
    }
  });

  test('the hand-repair gate is never decided on the both-hands maximum', () => {
    // That figure is pinned near 1.0 by the resting hand of a one-handed sign,
    // so accepting it as a substitute would fail every one-handed sign for the
    // wrong reason — or, with the comparison the other way, pass one.
    for (const r of records) {
      const g = r.geometric_gates.hand_repair;
      if (g.outcome === 'pass' || g.outcome === 'fail') {
        assert.ok(r.handshape.repair_active_hand.available,
                  `${r.gloss}: hand_repair decided without an active-hand figure`);
      }
    }
  });
});

group('nothing is promoted without a reviewer', () => {
  test('no sign is production-validated or linguistically reviewed', () => {
    for (const r of records) {
      assert.notEqual(r.status, 'production_validated',
                      `${r.gloss}: promoted with no linguistic review on record`);
      assert.notEqual(r.status, 'linguistically_reviewed', `${r.gloss}: see above`);
      assert.equal(r.linguistic.status, 'unreviewed');
      assert.equal(r.linguistic.reviewer, null);
      assert.equal(r.linguistic.protocol, null);
    }
  });

  test('every status short of production names what blocks it', () => {
    for (const r of records) {
      if (r.status === 'production_validated') continue;
      assert.ok(r.status_blocked_by.length > 0, `${r.gloss}: nothing recorded as blocking`);
      assert.ok(r.status_blocked_by.some((w) => w.includes('linguistic')),
                `${r.gloss}: the missing ISL review is not named`);
    }
  });

  test('the four statuses all have a label and an honest tooltip', () => {
    for (const s of SIGN_STATUSES) {
      assert.ok(STATUS_LABEL[s].length > 0);
      assert.ok(STATUS_TITLE[s].length > 20);
    }
    // The one misreading that matters: geometric agreement is not meaning.
    assert.match(STATUS_TITLE.geometrically_reviewed, /nothing about whether the sign means/);
  });
});

group('known defects attach only to evidenced signs', () => {
  test('the handshape finding covers exactly the 26 bulk-ingested signs', () => {
    const finding = defects.findings.find((f) => f.category === 'handshape_reconstructed');
    assert.ok(finding, 'the handshape finding is missing');
    assert.equal(finding.signs.length, 26);
    // The list published in docs/BULK_INGEST_ROLLBACK.md, verbatim.
    assert.deepEqual([...finding.signs].sort(), [
      'come', 'drink', 'eat', 'father', 'food', 'friend', 'go', 'goodbye', 'help',
      'mother', 'no', 'please', 'read', 'sister', 'sit', 'sorry', 'stop',
      'student', 'tea', 'teacher', 'today', 'water', 'what', 'where', 'write',
      'yes',
    ]);
  });

  test('no finding is extrapolated beyond the signs it names', () => {
    const named = new Map<string, Set<string>>();
    for (const f of defects.findings) {
      for (const slug of f.signs) {
        if (!named.has(f.category)) named.set(f.category, new Set());
        named.get(f.category)!.add(slug);
      }
    }
    for (const [slug, r] of Object.entries(full.signs)) {
      for (const d of r.known_defects) {
        assert.ok(named.get(d.category)?.has(slug),
                  `${slug} carries a ${d.category} record its finding does not name`);
      }
    }
  });

  test('every finding cites evidence', () => {
    for (const f of defects.findings) {
      assert.ok(f.evidence.length > 0, `${f.id} cites no evidence`);
      assert.ok(f.id.length > 0 && f.signs.length > 0);
    }
  });

  test('an empty defect list is not a clean bill of health', () => {
    // Structural defects are found by the validator and are independent of the
    // hand-maintained findings, so a sign can have no finding and still be
    // known-defective. Asserting this keeps the two from being read as one.
    //
    // This used to assert that at least one sign had a structural defect and no
    // finding, which was true only while nine signs carried a collapsed hand.
    // M2.11.1 re-encoded them and recorded a `hand_not_observed` finding, so
    // the corpus is now clean on both counts and that circumstantial assertion
    // no longer holds. The independence it protected is still tested, against
    // a fixture that really is defective:
    // `offline/tests/test_m2_11_1.py` runs the validator on the preserved
    // pre-promotion streams and requires it to report them.
    const noFinding = records.filter((r) => r.known_defects.length === 0);
    assert.ok(noFinding.length > 0);
    for (const r of noFinding) {
      assert.ok('clean' in r.structural, `${r.gloss} has no structural verdict`);
    }
  });
});

group('active and resting hands stay distinguishable', () => {
  test('a record with hand classes keeps them per take and per side', () => {
    const withClasses = records.filter((r) => r.handshape.hand_classes_per_take.available);
    assert.ok(withClasses.length > 0, 'no record carries hand classes');
    for (const r of withClasses) {
      const value = r.handshape.hand_classes_per_take.value as Record<
        string, Record<string, string>
      >;
      for (const [take, sides] of Object.entries(value)) {
        for (const [side, klass] of Object.entries(sides)) {
          assert.ok(['l', 'r'].includes(side), `${r.gloss}/${take}: odd side ${side}`);
          assert.ok(['active', 'unused', 'uncertain'].includes(klass),
                    `${r.gloss}/${take}/${side}: odd class ${klass}`);
        }
      }
    }
  });

  test('the active-hand figure only ever covers hands classified active', () => {
    for (const r of records) {
      const active = r.handshape.repair_active_hand;
      if (!active.available) continue;
      const classes = r.handshape.hand_classes_per_take.value as
        Record<string, Record<string, string>> | undefined;
      if (!classes) continue;
      for (const side of Object.keys(active.value as Record<string, number>)) {
        const anyActive = Object.values(classes).some((sides) => sides[side] === 'active');
        assert.ok(anyActive,
                  `${r.gloss}: repair reported for side ${side}, which no take calls active`);
      }
    }
  });

  test('the both-hands maximum is labelled as such', () => {
    const labelled = records.filter((r) => r.handshape.repair_max_both_hands.available);
    assert.ok(labelled.length > 0);
    for (const r of labelled) {
      const m = r.handshape.repair_max_both_hands as unknown as { definition: string };
      assert.match(m.definition, /BOTH hands/i,
                   `${r.gloss}: the both-hands maximum is not labelled`);
    }
  });
});

group('existing consumers are unchanged', () => {
  test('the matcher still resolves the same phrases', () => {
    assert.deepEqual(matchSigns('hello').map((m) => m.entry.gloss), ['HELLO']);
    assert.deepEqual(matchSigns('i help you').map((m) => m.entry.gloss), ['I_HELP_YOU']);
    assert.deepEqual(matchSigns('you all').map((m) => m.entry.gloss), ['YOU_PLURAL']);
    // Longest-first still beats the parts, and an unknown word is still dropped.
    assert.deepEqual(matchSigns('zzzz hello zzzz').map((m) => m.entry.gloss), ['HELLO']);
  });

  test('entry shape is additive: every previous field is still present', () => {
    for (const e of SIGN_LIBRARY) {
      assert.equal(typeof e.gloss, 'string');
      assert.match(e.path, /^\/skeleton\/[a-z0-9_]+\.json$/);
      assert.ok(Array.isArray(e.words) && e.words.length > 0);
      assert.ok(e.tier === undefined || e.tier === 'word' || e.tier === 'phrase');
    }
  });

  test('order and membership are untouched by the status merge', () => {
    // The merge maps ENTRIES; a filter or a sort slipped in there would silently
    // change the vocabulary, and `knownPhrases()` order with it.
    assert.equal(SIGN_LIBRARY[0].gloss, 'HELLO');
    assert.equal(SIGN_LIBRARY.at(-1)?.gloss, 'WHEN');
    assert.equal(new Set(SIGN_LIBRARY.map((e) => e.gloss)).size, SIGN_LIBRARY.length);
  });
});

group('the record agrees with the build reports it came from', () => {
  test('a sign with no attributable report has no geometric values at all', () => {
    for (const r of records) {
      if (r.provenance.build_report.available) continue;
      for (const [name, m] of Object.entries(r.geometric)) {
        assert.ok(!m.available,
                  `${r.gloss}.${name}: a value with no report to have come from`);
      }
    }
  });

  test('take ids in the record match the shipped stream', () => {
    for (const [slug, r] of Object.entries(full.signs)) {
      const meta = JSON.parse(
        readFileSync(new URL(`../../public/skeleton/${slug}.json`, import.meta.url), 'utf8'),
      ).meta as { canonical?: { takes?: string[] } };
      assert.deepEqual(r.provenance.take_ids, meta.canonical?.takes ?? [],
                       `${slug}: recorded take ids differ from the shipped stream`);
    }
  });

  test('the slim status projection agrees with the full record', () => {
    const slimRecord = JSON.parse(
      readFileSync(new URL('../../data/sign_status.json', import.meta.url), 'utf8'),
    ) as { signs: Record<string, { status: string; gloss: string }> };
    assert.equal(Object.keys(slimRecord.signs).length, Object.keys(full.signs).length);
    for (const [slug, r] of Object.entries(full.signs)) {
      assert.equal(slimRecord.signs[slug].status, r.status, `${slug}: status disagrees`);
      assert.equal(slimRecord.signs[slug].gloss, r.gloss, `${slug}: gloss disagrees`);
    }
  });
});
