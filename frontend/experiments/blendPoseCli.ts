/**
 * Run the TypeScript `blendPose` on a job file, so Python can compare the two.
 *
 *     node --import ./scripts/ts-resolve.mjs experiments/blendPoseCli.ts job.json out.json
 *
 * Exists because parity has to be checked by a third party holding both
 * outputs. If the TypeScript side generated its own expected values the test
 * would prove only that the port is self-consistent, which is exactly the
 * failure mode `docs/M2_CONTINUOUS_SIGNING_DESIGN.md` warns about for this
 * experiment.
 *
 * The job carries everything: the joint hierarchy, the two poses and the `t`
 * for each case. Nothing is read from `public/` here -- Python assembles the
 * inputs from the shipped files and hands them over, so both implementations
 * see byte-identical numbers.
 */
import { readFileSync, writeFileSync } from 'node:fs';

import { blendPose, type BlendJointSpec, type BlendPose, type MissingPolicy } from '../skeleton/blendPose';

interface Case {
  readonly id: string;
  readonly a: BlendPose;
  readonly b: BlendPose;
  readonly t: number;
  readonly missing?: MissingPolicy;
}

interface Job {
  readonly joints: readonly BlendJointSpec[];
  readonly cases: readonly Case[];
}

const [, , jobPath, outPath] = process.argv;
if (!jobPath || !outPath) {
  console.error('usage: blendPoseCli.ts <job.json> <out.json>');
  process.exit(2);
}

const job = JSON.parse(readFileSync(jobPath, 'utf8')) as Job;
const results: Record<string, Record<string, readonly number[] | null>> = {};

for (const c of job.cases) {
  results[c.id] = blendPose(c.a, c.b, c.t, job.joints, { missing: c.missing });
}

writeFileSync(outPath, JSON.stringify({ results }), 'utf8');
console.log(`[blendPoseCli] ${job.cases.length} cases -> ${outPath}`);
