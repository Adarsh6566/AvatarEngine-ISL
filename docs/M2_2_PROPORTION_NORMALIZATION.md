# M2.2 — stopping a transition from morphing the body

**Resolved. `C_symmetric` meets every criterion in the decision rule.**
2026-11-02.

**Offline experiment only.** No runtime integration, no file under `public/`, no
canonical, `SignEntry`, quality record or defect record touched. All M2.1
outputs preserved.

| | |
|---|---|
| experiment | `offline/experiments/m2_2_proportion_normalization.py` |
| manifest | `offline/output/m2_2/m2_2_manifest.json` (per-pair, per-strategy, per-group) |
| blend | the M2.1 port, unchanged — re-verified on refitted inputs at **3.1 × 10⁻¹⁶** |

---

## 1. `refit`, audited rather than assumed

`rest.py:refit(pose, lengths, joint_names, parents, order)`, measured on
`i_m_sorry`:

| property | measured |
|---|---|
| bone directions preserved | worst change **1.2 × 10⁻⁶ degrees** (`spine`) |
| requested lengths achieved | worst error **5.6 × 10⁻¹⁷** |
| root (`hips`) | position preserved verbatim; moved **0.0** |
| hierarchy | parent-before-child; a joint whose parent is absent from the list keeps its own position |
| lengths accepted | a `name → length` map keyed on the CHILD; a bone missing from the map keeps its current length |
| all 59 joints | yes — it iterates the full traversal order, legs and feet included |

**Two things it does not do, and both matter.**

It **rescales finger bones** like any others, so it changes the *size* of a
handshape while leaving its angles alone. That is why finger ROM is measured per
strategy below rather than taken on trust.

It **has no concept of a missing joint**. `rest.py:load_clip` reads a null as
`(0,0,0)`, so an absent hand sits at the origin with a phantom bone — on
`i_m_sorry` the lWrist→lHand "bone" measures 0.40 view units against a real
0.12. Refitting then relocates a hand that is not there. §5 is what that costs.

The TypeScript port's assumptions match: same traversal, same root rule, same
zero-length guard. The port does not implement `refit` — this milestone's
refitting is offline, and whether a runtime needs it is a later question.

## 2. Four shared-proportion strategies

Both endpoints are refitted to the same reference lengths, then blended with the
M2.1 implementation. Reference lengths come from **observed frames only**
(`lengths_present`), never from `median_lengths`, which would average in the
phantom bones above.

| | reference |
|---|---|
| **A** | the outgoing clip's proportions |
| **B** | the incoming clip's proportions |
| **C** | per-bone **geometric mean** of the two — symmetric in ratio, so neither endpoint is privileged |
| **D** | `offline/canonical/rest_pose.json`, the corpus's own shared rest pose |

Nothing is invented: every reference length is a measured median from a real
pose, with a documented fallback chain when a bone is unobserved on one side.

## 3. Results — the hard pair and three more

Four pairs, 8-frame transitions. **Why each was chosen** is recorded in the
manifest and here, because picking only easy pairs is the way to get a good
answer to the wrong question.

| pair | why |
|---|---|
| `i_m_sorry → thank_you` | M2.1's hard pair: 20 null joints at the join, 50→25 fps, ramps on one side only |
| `come → when` | one-handed → one-handed; **both** carry a COLLAPSED left hand, so the zero-length guard is exercised rather than described |
| `hello → thank_you` | two-handed → two-handed, both recorded-corpus, both padded — the control that says whether a strategy costs anything when nothing is wrong |
| `i_help_you → you` | substantial arm displacement, and `i_help_you` is on the clearance-failure list (11 frames, 12.5 cm of push needed) |

### The problem is real on every pair

Bone-length deviation of an M2.1 transition, against the outgoing clip's own
proportions:

| pair | baseline, no refit |
|---|---|
| `i_m_sorry → thank_you` | **38.3%** |
| `come → when` | **39.6%** |
| `hello → thank_you` | **11.2%** |
| `i_help_you → you` | **54.1%** |

Even the easy control misses the 1% ceiling by 11×.

### Every strategy fixes it; they differ on what they cost

| strategy | worst bone deviation | ≤ 1% | worst endpoint move | worst step |
|---|---|---|---|---|
| A_outgoing | **0.0000%** | yes | 0.1411 | 0.1411 |
| B_incoming | **0.0000%** | yes | 0.1452 | 0.1452 |
| **C_symmetric** | **0.0000%** | yes | **0.0731** | **0.0731** |
| D_shared_rest | **0.0000%** | yes | 0.3573 | 0.3573 |

Deviation is exactly zero because `refit` reproduces requested lengths to 5.6 ×
10⁻¹⁷ and `blend_pose` interpolates length between two identical values. The
discriminator is **endpoint preservation**, and C wins it by about 2× over A and
B and 5× over D.

A and B are asymmetric by construction: A leaves the outgoing endpoint untouched
(0.0000) and moves the incoming one by up to 0.141. D is worst because the
shared rest pose's hand proportions are furthest from both clips — on
`come → when` it moves `lHand` by 0.351.

### C_symmetric in detail

| pair | within-clip p95 step | refit jump (present joints) | blend max step | finger ROM retained | hands below both endpoints? |
|---|---|---|---|---|---|
| `i_m_sorry → thank_you` | 0.0791 | 0.0618 out / 0.0642 in — **0.78× p95** | 0.0229 | 1.0024 | no |
| `come → when` | 0.0540 | 0.0271 / 0.0284 — 0.50× | 0.0591 | 1.0048 | **yes, by 0.0007** |
| `hello → thank_you` | 0.1301 | 0.0321 / 0.0322 — 0.25× | 0.0115 | 1.0028 | no |
| `i_help_you → you` | 0.0861 | 0.0701 / 0.0731 — 0.81× | 0.0169 | 1.0030 | no |

Per group on the hard pair (endpoint move, outgoing): arms 0.0618, hands 0.0544,
torso 0.0167. Palm step inside the blend stays under 1°. Wrist targets — the
positions `armIK` drives to — move by the same refit displacement and no more.

**The refit jump is the honest cost, and it is bounded.** Refitting moves the
endpoint pose, so a player would travel from the sign's real last frame to the
refitted one. Measured over joints the endpoint actually observed, that jump is
**0.25× to 0.81× the within-clip p95 step** — smaller than an ordinary frame of
the sign's own motion in all four pairs. It still has to be ramped rather than
taken in one frame; it is not free, and it is not large.

Finger ROM is *retained or slightly increased* at every transition minimum
(1.0024–1.0048), so normalising proportions does not flatten the hand.

The one contact flag is `come → when`, where the hands close to 0.3861 against
an endpoint minimum of 0.3868 — a dip of **0.0007 view units**, about 0.35 mm on
a 50 cm torso. Reported because the test is there to report it, not because it
means anything.

## 4. Two defects that surfaced, neither caused by refitting

**Collapsed bones cannot be refitted.** `refit` scales a direction, and a
zero-length offset has none, so a collapsed bone stays at zero while the
reference says otherwise — a deviation of exactly 100%. On `come → when` that is
**19 bones**, both clips' left hands. This is the pre-existing defect
`validate_canonicals` reports on nine shipped signs arriving at the transition,
and it is counted separately rather than mixed into the figure above. A
transition cannot repair it; a rebuild might (M1.1 found `come`'s rebuild emits
`null` for that hand instead of collapsing it).

**Refitting relocates a phantom hand.** With nulls read as `(0,0,0)`, the
`i_m_sorry` left hand's refit jump is **0.3225** — 4.1× p95 — because refit
rescales a bone measured from the origin. The requirement this produces is
concrete: **refit must leave an absent joint absent**, exactly as the TypeScript
blend already does. Measured over present joints the same jump is 0.0618.

## 5. Null hands — feasible, not permitted

The only neutral pose in the tree that is *grounded* is
`offline/canonical/rest_pose.json`: derived once from the clips that actually
contained a rest, saved beside the builder, and already the reference every
padded sign was built against. Nothing was invented for this test.

Substituting it for `i_m_sorry`'s 20 absent left-hand joints, anchored at the
`lWrist` the clip does have so the hand is not teleported, then refitting to the
C reference:

| | |
|---|---|
| substituted hand ROM | **0.1307** |
| corpus hand ROM, 109 observed hands | min 0.0090, median **0.1333**, max 0.1887 |
| inside the corpus's own range | **yes** |
| max joint step through the transition | **0.0229** |

The six cases, kept separate:

| case | finding |
|---|---|
| source null, destination present | measured above: lands inside the corpus range |
| source present, destination null | symmetric; the same substitution applies at the other end, **not measured here** |
| both null | no substitution needed — the joint stays absent throughout and nothing has to transition |
| collapsed, not null | **not attempted.** A collapsed hand is *present data* asserting one point; substituting a neutral pose would replace data rather than fill a gap |
| reconstructed (not absent) | out of scope — `stabilize_hands` already rebuilt it offline and the stream records it as present |

**This is a feasibility result, not a permission.** It says the substituted hand
produces geometry in the corpus's own range. Whether a pose the capture never
contained may enter a canonical-space transition is a design decision, and it is
still open.

## 6. Decision

The rule asks for four things. Against `C_symmetric`:

| criterion | result |
|---|---|
| meets the 1% bone-length ceiling | **0.0000%** on every pair, every non-degenerate bone |
| preserves endpoint poses acceptably | worst move **0.0731**, and the resulting jump is **0.25–0.81× the within-clip p95** on all four pairs |
| no significant handshape, contact or wrist-target regression | finger ROM retained 1.0024–1.0048; one contact dip of 0.0007; wrist targets move by the refit displacement and no more |
| retains the continuity improvement | blend steps **0.0115–0.0591**, against M2.1's unnormalised 0.1141 and the hard cut's 0.5454 |

**Recommended: `C_symmetric`** — per-bone geometric mean of the two endpoints.
It is the only strategy that is symmetric in the thing being traded, and it
halves the endpoint distortion of A or B.

Two requirements it carries into any integration, both from §4:

1. **Refit must skip absent joints.** Otherwise it relocates a phantom hand by
   4× the normal motion envelope.
2. **The refit jump must be ramped, not taken in one frame.** It is under one
   ordinary frame step, which makes it absorbable; it is not zero.

And one thing this does not settle: whether refitting is needed at all once the
stream reaches a *renderer*. The VRM and RPM retargeters consume bone
directions and apply them to their own rig, so a morphing source skeleton may
never reach the screen — except through `armIK`, which targets wrist positions
and would see it. That was not measured here and remains the next question.
