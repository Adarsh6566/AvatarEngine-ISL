"""Which non-manual marker a signed utterance should carry.

WHAT THIS DECIDES, AND WHAT IT DELIBERATELY DOES NOT
----------------------------------------------------
The model is asked for a LINGUISTIC CATEGORY — is this a yes/no question, a
wh-question, a negation, a topic, or a plain statement — and nothing else. It
never sees a blendshape, never proposes one, and never returns a number that
reaches the face directly. Turning a category into an expression is done by a
fixed, readable table in `frontend/face/nonManual.ts`.

That split is the whole design, for two reasons.

*It is the part a language model is actually good at.* Recognising that "why are
you late" is a content question is a language judgement. Choosing that
`browDownLeft` should sit at 0.42 for 300 ms is not — it is a question about a
particular rig, and a model asked for it will produce plausible-looking numbers
with nothing behind them.

*The alternative is the known trap.* In sign language the face is grammar: brow
raise marks a polar question, brow furrow a content question, headshake
negation. It is NOT a readout of the sentence's emotional tone. A system that
mapped English sentiment onto expressions would produce output that looks
convincing to a non-signer and is linguistically arbitrary — confident, fluent,
and wrong. So the two are asked for separately: a grammatical MARKER that
scopes the clause, and a named EXPRESSION per sign chosen from a fixed list the
avatar can actually show. Neither is a coefficient.

WHERE THIS APPLIES
------------------
Only 8 of the 25 shipped signs have source video, so only those can carry the
signer's real captured face (`offline/face/capture.py`). For the other 17 the
recordings no longer exist and a generated marker is the only option available.
Captured always wins where it exists; this fills the rest.

NOT A SUBSTITUTE FOR REVIEW
---------------------------
The category-to-expression table encodes the broad conventions reported for ISL
and related sign languages. No ISL-proficient review of it has happened in this
repository, and the project's own audit flags that as required before any claim
is made about facial grammar. Treat the output as a plausible default, not as
verified ISL.

FAILURE IS NOT AN ERROR
-----------------------
No key, no model, a timeout, a malformed reply — all return None and the caller
falls back to its own rule-based classifier, which needs no server at all.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Optional, Sequence

try:
    from language import gloss_llm
except ImportError:  # when run as `backend.language...` from the repo root
    from backend.language import gloss_llm  # type: ignore[no-redef]

# Grammatical non-manual markers. Closed set: anything else is rejected.
MARKERS = ("yes_no", "wh", "negation", "topic", "neutral")
# The named expressions the avatar can actually show. Closed set, and it must
# stay in step with EXPRESSIONS in frontend/face/expressions.ts — a name this
# list allows and that table lacks selects nothing and shows a blank face.
#
# "questioning" is deliberately absent: a question is GRAMMAR, carried by a
# marker above, and duplicating it here would put two systems in charge of the
# same brows.
EXPRESSIONS = ("neutral", "friendly", "happy", "sad", "apologetic",
               "concerned", "thinking", "surprised", "emphatic")

MAX_TOKENS = 220
# A sentence carries one grammatical marker; more than this many signs and the
# per-sign expression list is the model padding rather than answering.
MAX_SIGNS = 12


@dataclass(frozen=True)
class Expression:
    """One utterance's non-manual plan."""

    marker: str
    intensity: float
    # gloss -> expression name. Absent glosses keep the client's own authored
    # default, so a partial reply does not blank the rest of the utterance.
    expressions: dict[str, str]
    source: str

    def as_dict(self) -> dict:
        return {"marker": self.marker, "intensity": self.intensity,
                "expressions": self.expressions, "source": self.source}


def available() -> bool:
    return gloss_llm.available()


def _ask(prompt: str, max_tokens: int = MAX_TOKENS) -> Optional[str]:
    """Dispatch to whichever provider `gloss_llm` selected.

    Reaching into that module for the transport is deliberate: duplicating the
    HTTP, the auth header, the model names and the timeouts would be a second
    thing to keep in step with the first, and this module has no provider policy
    of its own to add.
    """
    which = gloss_llm.provider()
    try:
        if which == "anthropic":
            return gloss_llm._ask_anthropic(prompt, max_tokens)
        if which == "ollama":
            return gloss_llm._ask_ollama(prompt, max_tokens)
    except Exception:
        # Every transport failure is the same answer here — no key, DNS, a
        # refused connection, an HTTP error, or a cold model that did not load
        # inside the timeout. The askers raise rather than return None (their
        # own caller catches), so catching is this module's job, and skipping it
        # would turn an unreachable model into a 500 on a page whose whole
        # design is that it keeps signing without one.
        return None
    return None


def _prompt(text: str, glosses: Sequence[str]) -> str:
    listed = ", ".join(glosses) if glosses else "(none)"
    names = ", ".join(EXPRESSIONS)
    return f"""You are directing the FACE of an Indian Sign Language avatar.

Two separate decisions. Do not mix them.

1. MARKER - the non-manual GRAMMAR of the whole sentence. In sign language a
question is marked on the face, by syntax, not by mood. Exactly one of:
  yes_no    a polar question, answerable yes or no ("do you want help")
  wh        a content question using who/what/where/when/why/how/which
  negation  a negated statement ("I do not understand")
  topic     a fronted topic the rest of the sentence comments on
  neutral   a plain statement, greeting or command

intensity: 0.0 to 1.0, how strongly the marker is held. A direct question is
around 0.8; a passing aside around 0.3. Use 0.0 when the marker is neutral.

2. EXPRESSION - the common-sense feeling of EACH sign, one per gloss, from
exactly this list: {names}
Think about what a person's face naturally does while signing that particular
thing. Thanking someone is warm. Telling someone they made a mistake is not.
Pronouns like I, YOU, HE carry no feeling of their own - use neutral.
Do NOT use an expression to show that something is a question; the marker
above already does that.

The utterance will be signed as these glosses, in order: {listed}

Reply with ONLY a JSON object, no other text:
{{"marker":"...","intensity":0.0,"expressions":{{"GLOSS":"name"}}}}

Give an entry in "expressions" for every gloss listed above.

English: {text}
JSON:"""


def classify(text: str, glosses: Sequence[str]) -> Optional[Expression]:
    """The non-manual plan for one utterance, or None when unavailable."""
    if not text.strip():
        return None
    reply = _ask(_prompt(text, list(glosses)[:MAX_SIGNS]))
    if reply is None:
        return None
    return _parse(reply, glosses)


def _parse(reply: str, glosses: Sequence[str]) -> Optional[Expression]:
    """Read the reply defensively; anything off-menu is dropped, not coerced.

    Models wrap JSON in prose and in code fences often enough that finding the
    object is worth doing properly, but a value outside the closed sets is NOT
    repaired — a marker this module does not know is a marker the face table
    cannot render, and guessing at it would put an invented expression on the
    avatar.
    """
    match = re.search(r"\{.*\}", reply, re.DOTALL)
    if not match:
        return None
    try:
        data = json.loads(match.group(0))
    except (ValueError, TypeError):
        return None
    if not isinstance(data, dict):
        return None

    marker = str(data.get("marker", "")).strip().lower()
    if marker not in MARKERS:
        return None

    try:
        intensity = float(data.get("intensity", 0.6))
    except (TypeError, ValueError):
        intensity = 0.6
    intensity = max(0.0, min(1.0, intensity))

    allowed = {g.upper() for g in glosses}
    expressions: dict[str, str] = {}
    given = data.get("expressions")
    if isinstance(given, dict):
        for gloss, name in list(given.items())[:MAX_SIGNS]:
            key = str(gloss).strip().upper()
            value = str(name).strip().lower()
            # Only glosses the caller asked about, and only names the avatar
            # has — the model can neither introduce a sign nor invent a face.
            if key in allowed and value in EXPRESSIONS:
                expressions[key] = value

    return Expression(marker=marker, intensity=intensity,
                      expressions=expressions, source="llm")
