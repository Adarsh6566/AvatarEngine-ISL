"""Meaning-preserving English -> gloss, with every input word accounted for.

WHY THIS EXISTS
---------------
`gloss_llm.translate` asked a model for a bare list of glosses and checked one
thing: that each gloss existed. That cannot catch a gloss that exists and is
WRONG. Measured on the shipped vocabulary with the legacy prompt:

    "I am not hungry"        -> IM_SORRY, NO, IM_HUNGRY   (a sign nobody said, and
                                                           the affirmative kept)
    "He is hungry"           -> HE, IM_HUNGRY             (IM_HUNGRY is "I'm hungry")
    "Yesterday I went to school" -> TODAY, SCHOOL, GO     (yesterday became today)
    "Do you have a question?"-> DO_YOU_HAVE_A_PROBLEM    (question became problem)
    "I work at night"        -> I, GOOD_NIGHT             (a time of day became a farewell)

and every word that was not signed vanished without a trace, so nobody could
tell a faithful short answer from a lossy one.

THE DESIGN
----------
Three separate jobs, only one of which a model is trusted with:

  PROPOSE   a model (or the deterministic matcher) says which words of the
            sentence a sign stands for. It must COPY those words from the input.
  LICENSE   plain code decides whether the proposal is allowed. A sign is allowed
            only for a word the vocabulary lists for it, a regular inflection of
            one, or a whole-phrase equivalent in `equivalents.json`. A proposal
            the code cannot verify is refused and recorded, never trusted.
  ACCOUNT   every input token ends up signed, elided (articles, present-tense
            copula - the project's existing assumption) or UNSUPPORTED, with a
            kind and a severity. Nothing is dropped silently.

The model therefore cannot change the meaning by choosing a "close" sign: close
is not a licence. And because licensing and accounting are deterministic, two
equivalent sentences ("Thank you", "thanks!", "THANK YOU.") give the same result
whichever model, or no model, produced the proposals.

WHAT THIS DOES NOT CLAIM
------------------------
Nothing here is ISL grammar. Signs are emitted in the SENTENCE'S OWN ORDER so
who-does-what-to-whom is never swapped by a guess about ISL word order; whether
ISL would reorder them is a question for an ISL-proficient reviewer. The only
grammatical assumption carried over from the existing project is that articles
and the present-tense copula are not signed, and each use is logged in `elided`.
Every rule in `alias_policy.json` / `equivalents.json` is marked "unreviewed".
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional, Sequence

try:
    from language import gloss_llm
except ImportError:  # when run as `backend.language...` from the repo root
    from backend.language import gloss_llm  # type: ignore[no-redef]

_HERE = Path(__file__).parent
POLICY: dict = json.loads((_HERE / "alias_policy.json").read_text(encoding="utf-8"))
EQUIVALENTS: list[dict] = json.loads((_HERE / "equivalents.json").read_text(encoding="utf-8"))["entries"]

# --- lexicons used for CLASSIFYING what could not be signed -------------------
# Accounting is complete without these: an uncovered token is reported whatever
# it is. They only decide the label and how loudly to report it.

ARTICLES = {"a", "an", "the"}
COPULA = {"is", "am", "are", "be", "been", "being"}
NEGATORS = {"not", "no", "never", "nobody", "nothing", "nowhere", "none", "neither", "nor", "without"}
WH = {"what", "where", "when", "who", "whom", "whose", "why", "how", "which"}
AUX_Q = {"do", "does", "did", "is", "are", "was", "were", "can", "could", "will", "would",
         "should", "shall", "have", "has", "had", "may", "might"}
CLAUSE_BREAK = {"and", "but", "or", "because", "so", "although", "though", "if", "unless",
                "while", "then", "since", "however", "yet", "when"}
TIME_WORDS = {"yesterday", "tomorrow", "ago", "last", "next", "later", "soon", "tonight",
              "now", "already", "earlier", "before", "after", "week", "month", "year",
              "day", "days", "hour", "hours", "minute", "minutes", "monday", "tuesday",
              "wednesday", "thursday", "friday", "saturday", "sunday"}
PAST_MARK = {"yesterday", "ago", "did", "was", "were", "had", "earlier", "last"}
FUTURE_MARK = {"tomorrow", "will", "shall", "later", "soon", "tonight", "next"}
MODALS = {"can", "could", "should", "must", "may", "might", "would", "need", "want", "wants", "wanted",
          "will", "shall", "have", "has"}
LOGIC = {"if", "unless", "because", "since", "although", "though", "while", "whenever", "until",
         "but", "however", "yet", "or", "nor", "so", "than"}
QUANTITY = {"all", "every", "everyone", "everybody", "some", "someone", "many", "few", "more",
            "most", "any", "both", "each", "much", "lot", "lots", "several", "half", "enough"}
NUMBERS = {"zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
           "eleven", "twelve", "twenty", "thirty", "forty", "fifty", "hundred", "thousand",
           "million", "first", "second", "third", "once", "twice", "double"}
INTENSIFIERS = {"very", "really", "too", "quite", "extremely", "so", "much", "lot", "a"}
# Prepositions that carry a RELATION (direction, accompaniment, topic). Reported
# louder than the neutral ones below, because "from school" vs "to school" is a
# different sentence.
RELATION_PREPS = {"from", "with", "without", "for", "about", "into", "onto", "over", "under",
                  "between", "against", "near", "behind", "towards", "toward", "through", "across"}
NEUTRAL_PREPS = {"to", "at", "in", "on", "of", "by", "as", "up", "down", "out", "off", "and",
                 "also", "just", "then", "there", "here", "that", "this", "these", "those"}
AUX_PLAIN = {"do", "does"}
DUMMY_IT_PRED = {"raining", "rains", "snowing", "cold", "hot", "late", "early", "time", "important",
                 "possible", "impossible", "easy", "hard", "obvious", "true", "windy", "sunny"}
COPULA_HOST = {"he", "she", "it", "that", "there", "what", "who", "where", "here", "how", "let"}

_IRREGULAR = {"went": "go", "gone": "go", "ate": "eat", "eaten": "eat", "drank": "drink",
              "drunk": "drink", "came": "come", "sat": "sit", "stood": "stand",
              "wrote": "write", "written": "write", "read": "read", "taught": "teach"}
_SPECIAL_CONTRACTIONS = {"can't": "can not", "cannot": "can not", "won't": "will not",
                         "shan't": "shall not", "ain't": "is not", "let's": "let us"}
_ALIAS_CLITICS = {"m": "am", "re": "are", "ll": "will", "ve": "have", "d": "would"}


# --- tokens -------------------------------------------------------------------

@dataclass
class Tok:
    raw: str
    norm: str
    i: int
    sent: int
    clause: int
    initial: bool            # first word of its sentence
    poss_after: bool = False  # an 's followed this word


def _expand(text: str) -> str:
    """Spell out contractions, preserving case of the host word."""
    t = text.replace("’", "'")
    for k, v in _SPECIAL_CONTRACTIONS.items():
        t = re.sub(re.escape(k), v, t, flags=re.I)
    t = re.sub(r"(\w+)n't\b", r"\1 not", t, flags=re.I)
    t = re.sub(r"(\w)'m\b", r"\1 am", t, flags=re.I)
    t = re.sub(r"(\w)'re\b", r"\1 are", t, flags=re.I)
    t = re.sub(r"(\w)'ve\b", r"\1 have", t, flags=re.I)
    t = re.sub(r"(\w)'ll\b", r"\1 will", t, flags=re.I)
    t = re.sub(r"(\w)'d\b", r"\1 would", t, flags=re.I)
    return t


_TOKEN = re.compile(r"'s\b|[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*|[,:;]")


@dataclass
class Sentence:
    text: str
    toks: list[Tok]
    is_question: bool
    negated: bool
    tense: str


def split_sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?;])\s+|\n+", text.strip())
    return [p for p in (s.strip() for s in parts) if p]


def tokenize(text: str) -> list[Sentence]:
    """Sentences -> tokens with clause ids. A `'s` becomes a flag on the word
    before it, so matching sees plain words."""
    out: list[Sentence] = []
    index = 0
    for s_i, sent_text in enumerate(split_sentences(text)):
        expanded = _expand(sent_text)
        toks: list[Tok] = []
        clause = 0
        for m in _TOKEN.finditer(expanded):
            raw = m.group(0)
            if raw in {",", ":", ";"}:
                clause += 1
                continue
            if raw.lower() == "'s":
                if toks:
                    toks[-1].poss_after = True
                continue
            norm = raw.lower()
            if norm in CLAUSE_BREAK and toks:
                clause += 1
            toks.append(Tok(raw=raw, norm=norm, i=index, sent=s_i, clause=clause, initial=not toks))
            index += 1
        if not toks:
            continue
        norms = [t.norm for t in toks]
        stripped = sent_text.rstrip()
        # "When I go home" opens with a wh-word and is not a question; "When is
        # the lecture" is. The word after the wh-word tells them apart.
        second = norms[1] if len(norms) > 1 else ""
        wh_first = norms[0] in WH and (second in AUX_Q or second in COPULA)
        aux_first = norms[0] in AUX_Q and second != "not"
        is_q = stripped.endswith("?") or wh_first or aux_first
        negated = any(n in NEGATORS for n in norms)
        past = any(n in PAST_MARK or n in _PAST_FORMS for n in norms)
        fut = any(n in FUTURE_MARK for n in norms)
        tense = "past" if past and not fut else "future" if fut and not past else \
            "mixed" if past and fut else "unmarked"
        out.append(Sentence(sent_text, toks, is_q, negated, tense))
    return out


_PAST_FORMS = {"went", "gone", "ate", "eaten", "drank", "drunk", "came", "sat", "stood", "wrote", "written", "taught"}


# --- vocabulary index ----------------------------------------------------------

def _alias_tokens(alias: str) -> tuple[str, ...]:
    toks = []
    for w in re.findall(r"[a-z0-9]+", alias.lower()):
        if w == "s":
            continue
        toks.append(_ALIAS_CLITICS.get(w, w))
    return tuple(toks)


def _cands(word: str) -> set[str]:
    """Forms a written word might be an inflection of."""
    out = {word}
    if word in _IRREGULAR:
        out.add(_IRREGULAR[word])
    if len(word) > 4 and word.endswith("ies"):
        out.add(word[:-3] + "y")
    if len(word) > 3 and word.endswith("s") and not word.endswith(("ss", "us", "is")):
        out.add(word[:-1])
    for suf in ("ing", "ed"):
        if len(word) > len(suf) + 2 and word.endswith(suf):
            base = word[: -len(suf)]
            out.add(base)
            if len(base) > 2 and base[-1] == base[-2]:
                out.add(base[:-1])
            out.add(base + "e")
    return out


def _alias_bases(alias_tok: str) -> set[str]:
    out = {alias_tok}
    if len(alias_tok) > 3 and alias_tok.endswith("s") and not alias_tok.endswith(("ss", "us", "is")):
        out.add(alias_tok[:-1])
    return out


def _tok_match(word: str, alias_tok: str) -> bool:
    return alias_tok in _cands(word) or word in _alias_bases(alias_tok)


@dataclass(frozen=True)
class Alias:
    gloss: str
    raw: str
    toks: tuple[str, ...]


class Index:
    def __init__(self, vocabulary: Sequence["gloss_llm.VocabEntry"]):
        self.vocab = list(vocabulary)
        self.glosses = {v.gloss for v in vocabulary}
        self.aliases: list[Alias] = []
        for v in vocabulary:
            for w in v.words:
                toks = _alias_tokens(w)
                if toks:
                    self.aliases.append(Alias(v.gloss, w, toks))
        self.longest = max((len(a.toks) for a in self.aliases), default=1)
        self.equiv = [(e["gloss"], _alias_tokens(e["phrase"]), e) for e in EQUIVALENTS
                      if e["gloss"] in self.glosses]
        self.rules: dict[tuple[str, str], dict] = {}
        for r in POLICY["rules"]:
            self.rules[(r["gloss"], r["alias"])] = r
        self.clause_glosses = set(POLICY["clause_glosses"]["glosses"])
        self.question_glosses = set(POLICY.get("question_glosses", []))
        self.person_glosses = set(POLICY["person_glosses"])
        self.negation_gloss = POLICY["negation_gloss"]

    def alias_for(self, gloss: str, words: Sequence[str]) -> Optional[tuple[Alias, str]]:
        """The listed alias of `gloss` that `words` is, or an inflection of."""
        for a in self.aliases:
            if a.gloss != gloss or len(a.toks) != len(words):
                continue
            if all(_tok_match(w, t) for w, t in zip(words, a.toks)):
                exact = tuple(words) == a.toks
                return a, "listed" if exact else "inflection"
        return None

    def equivalent_for(self, gloss: str, words: Sequence[str]) -> Optional[dict]:
        for g, toks, entry in self.equiv:
            if g == gloss and len(toks) == len(words) and all(_tok_match(w, t) for w, t in zip(words, toks)):
                return entry
        return None


# --- result types --------------------------------------------------------------

@dataclass
class Proposal:
    gloss: str
    start: int                 # token index, inclusive
    end: int                   # token index, exclusive
    origin: str                # "llm" | "rules"
    claimed: str = ""


@dataclass
class Result:
    input: str
    source: str
    glosses: list[str]
    trace: list[dict] = field(default_factory=list)
    unsupported: list[dict] = field(default_factory=list)
    elided: list[dict] = field(default_factory=list)
    rejected: list[dict] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    meaning: list[dict] = field(default_factory=list)
    fidelity: str = "none"

    def as_dict(self) -> dict:
        return {
            "input": self.input, "source": self.source, "glosses": self.glosses,
            "trace": self.trace, "unsupported": self.unsupported, "elided": self.elided,
            "rejected": self.rejected, "warnings": self.warnings, "meaning": self.meaning,
            "fidelity": self.fidelity,
        }


# --- proposing -----------------------------------------------------------------

def rules_candidates(s: Sentence, i: int, idx: Index) -> list[Proposal]:
    """Every listed match starting at token `i` of sentence `s`, longest first.

    The caller licenses them in order and takes the first that passes. That is
    what lets "you understand" fall back to YOU when DO_YOU_UNDERSTAND is refused
    for a statement, instead of losing both words.
    """
    words = [t.norm for t in s.toks]
    out: list[Proposal] = []
    for length in range(min(idx.longest, len(words) - i), 0, -1):
        span = words[i:i + length]
        seen: set[str] = set()
        pools = [(a.gloss, a.toks) for a in idx.aliases] + [(g, toks) for g, toks, _e in idx.equiv]
        for gloss, toks in pools:
            if len(toks) == length and gloss not in seen and all(_tok_match(w, x) for w, x in zip(span, toks)):
                seen.add(gloss)
                out.append(Proposal(gloss, s.toks[i].i, s.toks[i].i + length, "rules"))
    return out


def _find_span(words: list[str], all_toks: list[Tok], used: set[int]) -> Optional[tuple[int, int]]:
    n = len(words)
    for s in all_toks:
        j = s.i
        if j + n > len(all_toks):
            break
        seg = all_toks[j:j + n]
        if len({t.sent for t in seg}) != 1 or any(t.i in used for t in seg):
            continue
        if [t.norm for t in seg] == words:
            return j, j + n
    return None


def parse_llm_signs(reply: str) -> Optional[list[dict]]:
    if "</think>" in reply:
        reply = reply.split("</think>", 1)[1]
    a, b = reply.find("{"), reply.rfind("}")
    if a < 0 or b <= a:
        return None
    try:
        data = json.loads(reply[a:b + 1])
    except json.JSONDecodeError:
        return None
    signs = data.get("signs")
    if not isinstance(signs, list):
        return None
    return [s for s in signs if isinstance(s, dict)]


def llm_prompt(text: str, vocabulary: Sequence["gloss_llm.VocabEntry"]) -> str:
    listing = "\n".join(f"  {v.gloss} — {', '.join(v.words)}" for v in vocabulary)
    return f"""You are matching an English sentence to signs an avatar can perform. You are a MATCHER, not a translator: you never rephrase, reorder, summarise or guess.

The avatar can perform ONLY these signs. Each line is a gloss and the English words listed for it:

{listing}

For every sign you use, copy the EXACT words from the sentence that it stands for.

A sign is allowed only when the words you copied are
  - one of the words listed for that gloss ("licence": "listed"), or
  - a regular inflection of a listed word - tense, plural, -ing ("licence": "inflection"), or
  - a different wording of the SAME WHOLE meaning as that gloss ("licence": "equivalent").
A word that is merely related, nearby, or the same topic is NOT allowed. Never choose a sign because it is available.

Rules:
- Keep the sentence's own word order. Do not reorder.
- Never produce a sign for a word that is not in the sentence.
- Do not sign a negative sentence as if it were affirmative, or a question as if it were a statement.
- Words with no allowed sign are simply left out. Do not substitute anything for them; the program reports them to the user.
- If nothing can be signed, return an empty list.

Reply with JSON only: {{"signs": [{{"words": "thank you", "gloss": "THANK_YOU", "licence": "listed"}}]}}

Sentence: {text}"""


# --- licensing -----------------------------------------------------------------

def _license(p: Proposal, sents: list[Sentence], all_toks: list[Tok], idx: Index
             ) -> tuple[Optional[str], Optional[str], Optional[str]]:
    """-> (licence, warning, refusal reason). Exactly one of licence / reason is set."""
    span = all_toks[p.start:p.end]
    words = [t.norm for t in span]
    text = " ".join(t.raw for t in span)
    if p.gloss not in idx.glosses:
        return None, None, f"'{p.gloss}' is not a sign in the vocabulary"

    sent = sents[span[0].sent]
    clause = [t for t in sent.toks if t.clause == span[0].clause]
    found = idx.alias_for(p.gloss, words)
    licence: str
    alias_raw = "*"
    warning = None
    if found:
        alias, licence = found
        alias_raw = alias.raw
    else:
        eq = idx.equivalent_for(p.gloss, words)
        if eq is None:
            return None, None, (f"no word listed for {p.gloss} covers '{text}'"
                                + (" (proposed as an equivalent; it is not in equivalents.json and equivalents are unreviewed)"
                                   if p.claimed == "equivalent" else ""))
        licence = "equivalent"
        warning = f"'{text}' accepted as a whole-phrase equivalent of {p.gloss} (unreviewed)"
        if eq.get("loses"):
            warning += f"; loses {eq['loses']}"

    rule = idx.rules.get((p.gloss, alias_raw)) or idx.rules.get((p.gloss, "*"))
    if rule:
        kind = rule["rule"]
        if kind == "approximate":
            return None, None, f"'{text}' is only near {p.gloss}, not the same meaning - {rule['why']}"
        if kind == "standalone" and len(words) != len(sent.toks):
            return None, None, f"'{text}' counts as {p.gloss} only when it is the whole utterance - {rule['why']}"
        if kind == "question" and not sent.is_question:
            return None, None, f"{p.gloss} is a question sign but this sentence is not a question - {rule['why']}"
        if kind == "first_person":
            allowed = ARTICLES | COPULA | INTENSIFIERS | {"i", "am", "please"}
            others = [t for t in clause if (t.i < p.start or t.i >= p.end) and t.norm not in allowed]
            if others:
                return None, None, (f"{p.gloss} is first-person ('I'm hungry') but the clause has other words "
                                    f"around it ('{others[0].raw}'), so the subject cannot be assumed to be "
                                    f"the signer - {rule['why']}")
        if kind == "role_shift":
            warning = f"'{text}' signed as {p.gloss}: {rule['why']}"

    if p.gloss in idx.clause_glosses:
        if any(t.norm in NEGATORS for t in clause):
            return None, None, (f"{p.gloss} is an affirmative clause but the clause is negated; "
                                "signing it would state the opposite")
        if p.gloss in idx.question_glosses and not sent.is_question:
            return None, None, f"{p.gloss} is a question but the sentence is a statement"
        if p.gloss not in idx.question_glosses and sent.is_question and p.gloss != "IM_HUNGRY":
            return None, None, f"{p.gloss} is a statement but the sentence is a question"
        if p.gloss == "IM_HUNGRY" and sent.is_question:
            return None, None, "IM_HUNGRY is a statement but the sentence is a question"

    if p.gloss == "IT" and _dummy_it(span[0], sent):
        return None, None, "'it' here has no referent (weather, time, etc.); it is not a thing to point at"
    return licence, warning, None


def _person_gloss(t: Tok, idx: Index) -> Optional[str]:
    for g in idx.person_glosses:
        for a in idx.aliases:
            if a.gloss == g and len(a.toks) == 1 and _tok_match(t.norm, a.toks[0]):
                return g
    return None


def _dummy_it(tok: Tok, sent: Sentence) -> bool:
    if tok.norm != "it":
        return False
    rest = [t.norm for t in sent.toks if t.i > tok.i][:3]
    return any(w in DUMMY_IT_PRED for w in rest)


# --- accounting ----------------------------------------------------------------

def _classify(t: Tok, sent: Sentence, idx: Index) -> tuple[str, str, str]:
    """-> (kind, severity, reason) for a token that is not part of any sign."""
    n = t.norm
    if n in NEGATORS:
        return "negation", "major", (f"negation '{t.raw}' has no sign here"
                                     + (" ('never', 'nobody', 'nothing' are not the same as 'not')"
                                        if n not in {"not", "no"} else ""))
    if n in WH:
        return "question_word", "major", f"question word '{t.raw}' has no sign here"
    if n in PAST_MARK or n in FUTURE_MARK:
        return "tense", "major", f"time reference '{t.raw}' cannot be signed (the only time sign is TODAY)"
    if n in TIME_WORDS:
        return "time", "major", f"time word '{t.raw}' cannot be signed (the only time sign is TODAY)"
    if n in LOGIC:
        return "logic", "major", f"'{t.raw}' expresses a condition, cause or contrast that no sign carries"
    if n in MODALS:
        return "modal", "major", f"'{t.raw}' (ability, obligation, wish or future) has no sign"
    if n in QUANTITY:
        return "quantity", "major", f"quantity word '{t.raw}' has no sign"
    if n in NUMBERS or n.isdigit():
        return "number", "major", f"number '{t.raw}' has no sign (this pipeline has no number or letter clips)"
    if n in RELATION_PREPS:
        return "relation", "major", f"'{t.raw}' marks a relation (direction, company, topic) that is not signed"
    if n in INTENSIFIERS:
        return "intensity", "minor", f"intensifier '{t.raw}' is not marked"
    if n in NEUTRAL_PREPS:
        return "function", "minor", f"'{t.raw}' is not signed"
    if t.raw[:1].isupper() and not t.initial and t.norm != "i":
        return "name", "major", (f"name '{t.raw}' cannot be signed or fingerspelled here "
                                 "(this pipeline has no letter clips)")
    return "word", "major", f"no sign for '{t.raw}'"


def _account(all_toks: list[Tok], sents: list[Sentence], accepted: list[Proposal],
             refusals: dict[int, str], idx: Index) -> tuple[list[dict], list[dict], list[str]]:
    covered = {i for p in accepted for i in range(p.start, p.end)}
    unsupported: list[dict] = []
    elided: list[dict] = []
    warnings: list[str] = []
    for t in all_toks:
        sent = sents[t.sent]
        if t.i in covered:
            continue
        if t.norm in ARTICLES:
            elided.append({"text": t.raw, "index": t.i, "reason": "article (the project assumes articles are not signed; unreviewed)"})
            continue
        if t.norm in COPULA:
            elided.append({"text": t.raw, "index": t.i, "reason": "present-tense copula (assumed not signed; unreviewed)"})
            continue
        if t.norm in AUX_PLAIN:
            if sent.is_question:
                elided.append({"text": t.raw, "index": t.i, "reason": "question auxiliary; the question is carried by the question marker, not a sign"})
            else:
                unsupported.append({"text": t.raw, "index": t.i, "kind": "function", "severity": "minor",
                                    "reason": f"'{t.raw}' is not signed"})
            continue
        if t.norm == "it" and _dummy_it(t, sent):
            elided.append({"text": t.raw, "index": t.i, "reason": "dummy 'it' with no referent"})
            continue
        kind, sev, reason = _classify(t, sent, idx)
        if t.i in refusals:
            reason = refusals[t.i]
            sev = "major"
        unsupported.append({"text": t.raw, "index": t.i, "kind": kind, "severity": sev, "reason": reason})
    # A possessive 's the signs do not mark is a lost relationship, not a copula.
    for t in all_toks:
        if t.poss_after:
            if t.norm in COPULA_HOST or _inside_one_span(t.i, accepted):
                continue
            unsupported.append({"text": t.raw + "'s", "index": t.i, "kind": "relation", "severity": "major",
                                "reason": f"possessive \"{t.raw}'s\" - whose it is is not marked, so the signs alone do not say"})
    unsupported.sort(key=lambda u: u["index"])
    return unsupported, elided, warnings


def _inside_one_span(i: int, accepted: list[Proposal]) -> bool:
    """The 's after token i sits between two words of ONE sign ("today's lecture")."""
    return any(p.start <= i and i + 1 < p.end for p in accepted)


def _regular_past(s: Sentence, idx: Index) -> bool:
    """A regular -ed form of a vocabulary verb ("helped", "stopped", "thanked")."""
    singles = [a.toks[0] for a in idx.aliases if len(a.toks) == 1]
    return any(t.norm.endswith("ed") and t.norm not in singles
               and any(_tok_match(t.norm, a) for a in singles) for t in s.toks)


# --- the pipeline --------------------------------------------------------------

def analyse(text: str, vocabulary: Sequence["gloss_llm.VocabEntry"],
            llm_signs: Optional[list[dict]] = None, source: str = "rules") -> Result:
    idx = Index(vocabulary)
    sents = tokenize(text)
    all_toks = [t for s in sents for t in s.toks]
    for s in sents:
        if s.tense == "unmarked" and _regular_past(s, idx):
            s.tense = "past"
    result = Result(input=text, source=source, glosses=[])
    result.meaning = [{"text": s.text, "type": "question" if s.is_question else "statement",
                       "negated": s.negated, "tense": s.tense} for s in sents]

    rejected: list[dict] = []
    accepted: list[Proposal] = []
    refusals: dict[int, str] = {}
    shifted = False

    def attempt(p: Proposal) -> bool:
        nonlocal shifted
        licence, warning, reason = _license(p, sents, all_toks, idx)
        words = " ".join(t.raw for t in all_toks[p.start:p.end])
        if reason:
            if not any(r["gloss"] == p.gloss and r["words"] == words and r["reason"] == reason for r in rejected):
                rejected.append({"words": words, "gloss": p.gloss, "origin": p.origin, "reason": reason})
            for i in range(p.start, p.end):
                refusals[i] = reason
            return False
        accepted.append(p)
        result.trace.append({"words": words, "gloss": p.gloss, "licence": licence, "origin": p.origin,
                             "start": p.start, "end": p.end})
        if warning:
            result.warnings.append(warning)
            if licence != "equivalent":
                shifted = True
        return True

    # 1. The deterministic matcher goes first, so the same listed words give the
    #    same signs whether or not a model answered.
    for s in sents:
        base, i = s.toks[0].i, 0
        while i < len(s.toks):
            taken = next((p for p in rules_candidates(s, i, idx) if attempt(p)), None)
            i += (taken.end - taken.start) if taken else 1
        assert base == s.toks[0].i
    # 2. The model is consulted only for what is left over, and its proposals
    #    face exactly the same licence. A refusal frees its words (it does not
    #    reserve them), and is recorded for a reviewer.
    if llm_signs is not None:
        covered = {i for p in accepted for i in range(p.start, p.end)}
        for s in llm_signs:
            words = re.findall(r"[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*", _expand(str(s.get("words", ""))).lower())
            gloss = str(s.get("gloss", ""))
            if not words or not gloss:
                continue
            span = _find_span(words, all_toks, covered)
            if span is None:
                if _find_span(words, all_toks, set()) is None:
                    rejected.append({"words": s.get("words"), "gloss": gloss, "origin": "llm",
                                     "reason": "those words are not in the sentence (untraceable proposal)"})
                continue  # already signed by the matcher: nothing to add
            if attempt(Proposal(gloss, span[0], span[1], "llm", str(s.get("licence", "")))):
                covered.update(range(*span))

    accepted.sort(key=lambda q: q.start)
    result.trace.sort(key=lambda r: r["start"])
    if any(r["origin"] == "llm" for r in result.trace):
        result.source = "llm"

    # Negation: a negated clause is only faithful if the negation is SIGNED.
    signed_negation = {p.start for p in accepted if p.gloss == idx.negation_gloss}
    for s in sents:
        if s.negated and not any(t.i in signed_negation for t in s.toks):
            result.warnings.append(f"negation in \"{s.text}\" is not represented by any sign")
        if s.tense in ("past", "future", "mixed"):
            result.warnings.append(f"\"{s.text}\" refers to the {s.tense if s.tense != 'mixed' else 'past and future'}; "
                                   "the signs carry no tense")
        if s.is_question:
            result.warnings.append(f"\"{s.text}\" is a question; the signs alone do not mark it "
                                   "(carried by the question marker, see /expression)")

    result.unsupported, result.elided, w2 = _account(all_toks, sents, accepted, refusals, idx)
    result.warnings += w2
    if signed_negation:
        result.warnings.append("negation is signed with NO in the sentence's own position; where ISL puts it is unreviewed")

    seq: list[str] = []
    for p in accepted:
        if not seq or seq[-1] != p.gloss:
            seq.append(p.gloss)
    result.glosses = seq
    result.rejected = rejected

    major = any(u["severity"] == "major" for u in result.unsupported)
    broken = bool(rejected) or shifted or any(s.negated for s in sents) and not signed_negation
    if not seq:
        result.fidelity = "none"
    elif major or broken or any(s.tense != "unmarked" for s in sents):
        result.fidelity = "partial"
    else:
        result.fidelity = "complete"
    return result


def translate_semantic(text: str, vocabulary: Sequence["gloss_llm.VocabEntry"],
                       ask: Optional[Callable[[str], Optional[str]]] = None) -> Result:
    """Model-assisted when a provider answers, deterministic otherwise.

    `ask` is injectable so tests can supply a scripted "model" - including a
    badly behaved one - without a network or a GPU.
    """
    if ask is None:
        which = gloss_llm.provider()
        if which is not None:
            def ask(prompt: str, _w=which) -> Optional[str]:  # type: ignore[misc]
                try:
                    return (gloss_llm._ask_anthropic(prompt, 400) if _w == "anthropic"
                            else gloss_llm._ask_ollama(prompt, 400))
                except Exception as e:  # noqa: BLE001
                    print(f"[gloss] {_w} unavailable, using rules: {type(e).__name__}: {e}")
                    return None
    signs = None
    if ask is not None and text.strip():
        reply = ask(llm_prompt(text, vocabulary))
        signs = parse_llm_signs(reply) if reply else None
    return analyse(text, vocabulary, signs, "llm" if signs is not None else "rules")


def check_batch_row(text: str, glosses: list[str], vocabulary: Sequence["gloss_llm.VocabEntry"]
                    ) -> tuple[list[str], list[dict]]:
    """Guard a lecture-batch row, which carries glosses but no spans.

    Each gloss must have SOME span in the sentence that licenses it. Returns the
    glosses that survive (in source order) and the refusals.
    """
    idx = Index(vocabulary)
    sents = tokenize(text)
    all_toks = [t for s in sents for t in s.toks]
    pool = [p for s in sents for i in range(len(s.toks)) for p in rules_candidates(s, i, idx)]
    kept: list[Proposal] = []
    refused: list[dict] = []
    for g in dict.fromkeys(glosses):
        cands = [p for p in pool if p.gloss == g]
        if not cands:
            refused.append({"gloss": g, "reason": "no listed word in the sentence licenses it"})
            continue
        ok = None
        why = None
        for p in cands:
            licence, _w, reason = _license(p, sents, all_toks, idx)
            if reason:
                why = reason
            else:
                ok = p
                break
        if ok:
            kept.append(ok)
        else:
            refused.append({"gloss": g, "reason": why or "refused"})
    kept.sort(key=lambda p: p.start)
    return [p.gloss for p in kept], refused
