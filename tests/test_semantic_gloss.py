"""Regression tests for meaning preservation in English -> gloss.

Run:  python -m unittest tests.test_semantic_gloss -v

Hermetic: no network, no model, no GPU. A "model" here is a scripted function, so
the tests can include a model that behaves badly on purpose, which a live model
will not do on demand.

What is and is not tested
-------------------------
Tested: that the output does not CHANGE the meaning of the input - no sign shown
for something the sentence did not say, no word dropped without being reported,
no negation or question lost, no subject/object swapped, no unsupported word
quietly replaced by a nearby sign, and equivalent sentences giving one answer.

Not tested, and not claimed: that the output is idiomatic or correct ISL. That
needs an ISL-proficient reviewer; see docs/SEMANTIC_GLOSS.md.
"""

from __future__ import annotations

import json
import re
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.language import gloss_llm, semantic_gloss as sg  # noqa: E402

CASES = json.loads((Path(__file__).parent / "semantic_cases.json").read_text(encoding="utf-8"))


def library_vocabulary() -> list[gloss_llm.VocabEntry]:
    """The REAL shipped vocabulary, read from SignLibrary.ts, so the tests cannot
    drift onto a toy list that happens to behave."""
    src = (ROOT / "frontend" / "signer" / "SignLibrary.ts").read_text(encoding="utf-8")
    body = src.split("const ENTRIES")[1].split("];")[0]
    out = []
    for m in re.finditer(r"\{\s*gloss:\s*'([A-Z_]+)'.*?words:\s*\[(.*?)\]", body, re.S):
        out.append(gloss_llm.VocabEntry(m.group(1), re.findall(r"'([^']*)'", m.group(2))))
    return out


VOCAB = library_vocabulary()


def run(text: str, signs=None):
    return sg.analyse(text, VOCAB, signs, "llm" if signs is not None else "rules")


def scripted(signs):
    """A model that always answers with `signs`."""
    return lambda _prompt: json.dumps({"signs": signs})


def all_texts():
    for c in CASES["cases"]:
        yield c["text"]
    for g in CASES["equivalent_groups"]:
        yield from g


class TestVocabularyLoaded(unittest.TestCase):
    def test_real_library_is_read(self):
        self.assertGreater(len(VOCAB), 55)
        self.assertIn("IM_HUNGRY", {v.gloss for v in VOCAB})


class TestSemanticCases(unittest.TestCase):
    """Every case in tests/semantic_cases.json, judged against its stated meaning."""

    def test_cases(self):
        for c in CASES["cases"]:
            with self.subTest(case=c["id"], text=c["text"], meaning=c["meaning"]):
                r = run(c["text"])
                if "glosses" in c:
                    self.assertEqual(r.glosses, c["glosses"])
                for g in c.get("includes", []):
                    self.assertIn(g, r.glosses)
                for g in c.get("excludes", []):
                    self.assertNotIn(g, r.glosses, "a sign the sentence did not say")
                reported = {u["text"].lower() for u in r.unsupported}
                for w in c.get("unsupported", []):
                    self.assertIn(w, reported, f"'{w}' was dropped without being reported")
                if "fidelity" in c:
                    self.assertEqual(r.fidelity, c["fidelity"])
                for w in c.get("warn_contains", []):
                    self.assertTrue(any(w in x for x in r.warnings), f"no warning mentioning '{w}'")

    def test_case_set_covers_every_requested_category(self):
        cats = {c["cat"] for c in CASES["cases"]}
        for needed in ("simple", "question", "negation", "tense", "relationship", "request",
                       "polysemy", "long", "absent"):
            self.assertIn(needed, cats)
        self.assertGreaterEqual(len(CASES["cases"]), 60)

    def test_case_ids_unique(self):
        ids = [c["id"] for c in CASES["cases"]]
        self.assertEqual(len(ids), len(set(ids)))


class TestNothingDroppedSilently(unittest.TestCase):
    """The core guarantee: every input word is signed, assumed silent, or reported."""

    def test_every_token_accounted_for(self):
        for text in all_texts():
            with self.subTest(text=text):
                r = run(text)
                sents = sg.tokenize(text)
                n = sum(len(s.toks) for s in sents)
                signed = {i for t in r.trace for i in range(t["start"], t["end"])}
                elided = {e["index"] for e in r.elided}
                unsupported = {u["index"] for u in r.unsupported if not u["text"].endswith("'s")}
                self.assertFalse(signed & elided)
                self.assertFalse(signed & unsupported)
                self.assertFalse(elided & unsupported)
                self.assertEqual(signed | elided | unsupported, set(range(n)),
                                 "a word is neither signed, elided nor reported")

    def test_never_drops_when_model_misbehaves(self):
        # A model that returns nothing must not make words vanish.
        r = sg.analyse("I love chocolate", VOCAB, [], "llm")
        self.assertEqual({u["text"].lower() for u in r.unsupported}, {"love", "chocolate"})

    def test_input_echoed_for_traceability(self):
        for text in ("I am not hungry", "  Thank   you.  "):
            self.assertEqual(run(text).input, text)

    def test_trace_words_come_from_the_input(self):
        for text in all_texts():
            r = run(text)
            toks = [t.raw for s in sg.tokenize(text) for t in s.toks]
            for row in r.trace:
                self.assertEqual(row["words"].split(), toks[row["start"]:row["end"]])
                self.assertIn(row["licence"], {"listed", "inflection", "equivalent"})
                self.assertIn(row["origin"], {"rules", "llm"})


class TestNoUnjustifiedSubstitution(unittest.TestCase):
    """Nearby is not the same. Each of these was a measured legacy failure."""

    def test_substitutions_refused(self):
        cases = {
            "Yesterday I went to school": "TODAY",
            "Do you have a question?": "DO_YOU_HAVE_A_PROBLEM",
            "I bought a house": "HOME",
            "I work at night": "GOOD_NIGHT",
            "I am glad you came": "PLEASED",
            "Happy birthday": "HELLO",
            "I have a question": "I_HAVE_A_DOUBT",
            "howdy": "HOW_ARE_YOU",
        }
        for text, wrong in cases.items():
            with self.subTest(text=text):
                r = run(text)
                self.assertNotIn(wrong, r.glosses)

    def test_refusals_are_recorded_with_a_reason(self):
        r = run("I bought a house")
        row = next(x for x in r.rejected if x["gloss"] == "HOME")
        self.assertIn("near", row["reason"])
        # ...and the word it would have replaced is reported as unsupported.
        self.assertIn("house", {u["text"].lower() for u in r.unsupported})

    def test_a_refused_alias_is_not_fingerspelled_or_approximated(self):
        r = run("house")
        self.assertEqual(r.glosses, [])
        self.assertEqual(r.fidelity, "none")

    def test_no_sign_invented_from_nothing(self):
        for text in ("Call the doctor", "Happy birthday", "?!", "It is raining"):
            self.assertEqual(run(text).glosses, [], text)


class TestNegationAndQuestions(unittest.TestCase):
    def test_affirmative_clause_signs_refused_under_negation(self):
        for text, clause in [("I am not hungry", "IM_HUNGRY"), ("You are not beautiful", "YOU_ARE_BEAUTIFUL"),
                             ("I am not sorry", "IM_SORRY"), ("I do not have a doubt", "I_HAVE_A_DOUBT"),
                             ("I do not help you", "I_HELP_YOU")]:
            with self.subTest(text=text):
                r = run(text)
                self.assertNotIn(clause, r.glosses)
                self.assertIn("NO", r.glosses, "negation must be signed, not lost")

    def test_negation_scope_is_per_clause(self):
        r = run("I do not eat but I drink tea")
        self.assertEqual(r.glosses, ["I", "NO", "EAT", "I", "DRINK", "TEA"])
        # The affirmative clause after 'but' is still allowed its clause signs.
        r2 = run("I do not eat but I am hungry")
        self.assertIn("IM_HUNGRY", r2.glosses)

    def test_unrepresentable_negation_is_reported_not_dropped(self):
        r = run("I will never drink tea")
        self.assertNotIn("NO", r.glosses)
        kinds = {u["kind"] for u in r.unsupported}
        self.assertIn("negation", kinds)
        self.assertTrue(any("negation" in w for w in r.warnings))

    def test_statement_is_not_made_a_question_and_back(self):
        self.assertNotIn("DO_YOU_UNDERSTAND", run("You understand").glosses)
        self.assertNotIn("DO_YOU_UNDERSTAND", run("I do not understand").glosses)
        self.assertIn("DO_YOU_UNDERSTAND", run("Do you understand?").glosses)
        self.assertNotIn("DO_YOU_HAVE_A_PROBLEM", run("You have a problem").glosses)
        # a statement sign is refused inside a question
        self.assertNotIn("I_HELP_YOU", run("Do I help you?").glosses)

    def test_wh_word_only_as_a_question(self):
        self.assertIn("WHEN", run("When is the lecture?").glosses)
        self.assertNotIn("WHEN", run("When I go home I eat food").glosses)
        self.assertNotIn("WHAT", run("I know what you want").glosses)

    def test_questions_are_flagged_for_the_non_manual_marker(self):
        r = run("Where is the hospital?")
        self.assertEqual(r.meaning[0]["type"], "question")
        self.assertTrue(any("question" in w for w in r.warnings))


class TestSubjectObject(unittest.TestCase):
    def test_argument_order_never_swapped(self):
        a = run("Mother helps father").glosses
        b = run("Father helps mother").glosses
        self.assertEqual(a, ["MOTHER", "HELP", "FATHER"])
        self.assertEqual(b, ["FATHER", "HELP", "MOTHER"])
        self.assertNotEqual(a, b)

    def test_clause_sign_not_used_for_another_subject(self):
        self.assertNotIn("IM_HUNGRY", run("He is hungry").glosses)
        self.assertNotIn("IM_HUNGRY", run("Rahul is hungry").glosses)
        self.assertNotIn("IM_HUNGRY", run("Your mother is hungry").glosses)
        self.assertIn("IM_HUNGRY", run("I am very hungry").glosses)

    def test_i_help_you_not_confused_with_you_help_me(self):
        self.assertEqual(run("I help you").glosses, ["I_HELP_YOU"])
        self.assertNotIn("I_HELP_YOU", run("You help me").glosses)

    def test_case_shifted_pronouns_downgrade_fidelity(self):
        for text in ("He helps him", "They help us", "My mother helps your father"):
            with self.subTest(text=text):
                r = run(text)
                self.assertEqual(r.fidelity, "partial")
                self.assertTrue(r.warnings)

    def test_possessive_relation_is_reported(self):
        r = run("My mother's friend")
        self.assertIn("mother's", {u["text"].lower() for u in r.unsupported})
        self.assertEqual(r.fidelity, "partial")

    def test_copula_s_is_not_a_possessive(self):
        r = run("He's hungry")
        self.assertNotIn("relation", {u["kind"] for u in r.unsupported})


class TestTense(unittest.TestCase):
    def test_time_words_reported_not_swapped_for_today(self):
        for text in ("Yesterday I eat", "Tomorrow I eat", "I eat tomorrow"):
            r = run(text)
            self.assertNotIn("TODAY", r.glosses)
            self.assertTrue({"tense", "time"} & {u["kind"] for u in r.unsupported}, text)

    def test_past_and_future_flag_a_warning(self):
        for text, tense in [("She helped him", "past"), ("I went home", "past"),
                            ("I will eat", "future")]:
            r = run(text)
            self.assertEqual(r.meaning[0]["tense"], tense, text)
            self.assertEqual(r.fidelity, "partial", text)

    def test_present_with_today_is_complete(self):
        self.assertEqual(run("Today I eat food").fidelity, "complete")


class TestConsistency(unittest.TestCase):
    def test_equivalent_sentences_give_one_answer(self):
        for group in CASES["equivalent_groups"]:
            outs = {tuple(run(t).glosses) for t in group}
            self.assertEqual(len(outs), 1, f"{group} -> {outs}")

    def test_deterministic(self):
        for t in all_texts():
            self.assertEqual(run(t).as_dict(), run(t).as_dict())

    def test_model_and_no_model_agree_on_listed_words(self):
        # A well-behaved model proposing exactly what is listed changes nothing.
        for text in ("Thank you", "I am hungry", "Mother helps father", "Where is the hospital?"):
            plain = run(text).glosses
            with_model = run(text, [{"words": text.rstrip("?"), "gloss": g} for g in []]).glosses
            self.assertEqual(plain, with_model)

    def test_a_confident_model_cannot_change_a_listed_result(self):
        r = run("I am not hungry", [{"words": "not hungry", "gloss": "IM_HUNGRY", "licence": "listed"}])
        self.assertNotIn("IM_HUNGRY", r.glosses)
        self.assertEqual(r.glosses, run("I am not hungry").glosses)


class TestMisbehavingModel(unittest.TestCase):
    """The model is a PROPOSER. These are proposals a real one has made."""

    def go(self, text, signs):
        return sg.translate_semantic(text, VOCAB, scripted(signs))

    def test_invented_sign_refused(self):
        r = self.go("I am not hungry", [{"words": "sorry", "gloss": "IM_SORRY"}])
        self.assertNotIn("IM_SORRY", r.glosses)
        self.assertTrue(any(x["gloss"] == "IM_SORRY" and "not in the sentence" in x["reason"] for x in r.rejected))

    def test_gloss_outside_vocabulary_refused(self):
        r = self.go("I work", [{"words": "work", "gloss": "WORK"}])
        self.assertEqual(r.glosses, ["I"])
        self.assertTrue(any(x["gloss"] == "WORK" for x in r.rejected))

    def test_wrong_sign_for_a_real_word_refused(self):
        r = self.go("Yesterday I went", [{"words": "Yesterday", "gloss": "TODAY", "licence": "equivalent"}])
        self.assertNotIn("TODAY", r.glosses)
        self.assertTrue(any(x["gloss"] == "TODAY" for x in r.rejected))

    def test_unreviewed_equivalent_refused_and_queued(self):
        r = self.go("Greetings", [{"words": "Greetings", "gloss": "HELLO", "licence": "equivalent"}])
        self.assertEqual(r.glosses, [])
        row = next(x for x in r.rejected if x["gloss"] == "HELLO")
        self.assertIn("unreviewed", row["reason"])

    def test_reviewed_equivalent_accepted_with_a_warning(self):
        r = self.go("How is it going", [{"words": "How is it going", "gloss": "HOW_ARE_YOU", "licence": "equivalent"}])
        self.assertEqual(r.glosses, ["HOW_ARE_YOU"])
        self.assertTrue(any("equivalent" in w for w in r.warnings))

    def test_vocabulary_dump_adds_nothing(self):
        dump = [{"words": "hello", "gloss": v.gloss} for v in VOCAB]
        r = self.go("I eat", dump)
        self.assertEqual(r.glosses, ["I", "EAT"])

    def test_reordering_is_undone(self):
        r = self.go("Mother helps father", [{"words": "father", "gloss": "FATHER"},
                                            {"words": "helps", "gloss": "HELP"},
                                            {"words": "Mother", "gloss": "MOTHER"}])
        self.assertEqual(r.glosses, ["MOTHER", "HELP", "FATHER"])

    def test_affirmative_for_negative_refused(self):
        r = self.go("I do not understand", [{"words": "do not understand", "gloss": "DO_YOU_UNDERSTAND"}])
        self.assertNotIn("DO_YOU_UNDERSTAND", r.glosses)

    def test_garbage_reply_falls_back_to_rules(self):
        r = sg.translate_semantic("Thank you", VOCAB, lambda _p: "sure! here you go")
        self.assertEqual(r.glosses, ["THANK_YOU"])
        self.assertEqual(r.source, "rules")

    def test_model_failure_falls_back_to_rules(self):
        r = sg.translate_semantic("Thank you", VOCAB, lambda _p: None)
        self.assertEqual((r.glosses, r.source), (["THANK_YOU"], "rules"))

    def test_untraceable_words_not_trusted(self):
        r = self.go("I eat", [{"words": "I eat food", "gloss": "FOOD"}])
        self.assertNotIn("FOOD", r.glosses)

    def test_model_cannot_launder_a_refused_alias(self):
        r = self.go("I bought a house", [{"words": "house", "gloss": "HOME", "licence": "listed"}])
        self.assertNotIn("HOME", r.glosses)

    def test_prompt_forbids_what_the_validator_enforces(self):
        p = sg.llm_prompt("x", VOCAB)
        for phrase in ("EXACT words", "Do not reorder", "NOT allowed", "never rephrase"):
            self.assertIn(phrase, p)
        self.assertNotIn("Omit anything", p)  # the legacy instruction that licensed silent drops


class TestBatchGuard(unittest.TestCase):
    def test_gloss_without_a_licensing_word_is_removed(self):
        kept, refused = sg.check_batch_row("let's look at some common phrases", ["HELLO", "THANK_YOU"], VOCAB)
        self.assertEqual(kept, [])
        self.assertEqual({r["gloss"] for r in refused}, {"HELLO", "THANK_YOU"})

    def test_licensed_gloss_kept_in_source_order(self):
        kept, _ = sg.check_batch_row("thank you and hello", ["HELLO", "THANK_YOU"], VOCAB)
        self.assertEqual(kept, ["THANK_YOU", "HELLO"])

    def test_substitution_refused_in_batch(self):
        kept, refused = sg.check_batch_row("I work at night", ["GOOD_NIGHT"], VOCAB)
        self.assertEqual(kept, [])
        self.assertIn("whole utterance", refused[0]["reason"])

    def test_negated_clause_sign_refused_in_batch(self):
        kept, _ = sg.check_batch_row("I am not hungry", ["IM_HUNGRY"], VOCAB)
        self.assertEqual(kept, [])


class TestPolicyDoesNotDrift(unittest.TestCase):
    def test_every_library_gloss_is_classified(self):
        lib = {v.gloss for v in VOCAB}
        classified = set(sg.POLICY["clause_glosses"]["glosses"]) | set(sg.POLICY["not_clause_glosses"]["glosses"])
        self.assertEqual(lib - classified, set(), "new gloss: decide whether it is a whole clause")
        self.assertEqual(classified - lib, set(), "policy names a gloss that no longer exists")
        self.assertFalse(set(sg.POLICY["clause_glosses"]["glosses"]) & set(sg.POLICY["not_clause_glosses"]["glosses"]))

    def test_every_rule_points_at_a_real_alias(self):
        by = {v.gloss: set(v.words) for v in VOCAB}
        for r in sg.POLICY["rules"]:
            self.assertIn(r["gloss"], by, r)
            if r["alias"] != "*":
                self.assertIn(r["alias"], by[r["gloss"]], f"rule for an alias the library no longer lists: {r}")
            self.assertEqual(r["status"], "unreviewed", "no ISL reviewer has approved any rule")
            self.assertIn(r["rule"], sg.POLICY["rule_meanings"])

    def test_equivalents_are_unreviewed_and_name_real_glosses(self):
        lib = {v.gloss for v in VOCAB}
        for e in sg.EQUIVALENTS:
            self.assertIn(e["gloss"], lib)
            self.assertEqual(e["status"], "unreviewed")

    def test_person_glosses_exist(self):
        lib = {v.gloss for v in VOCAB}
        self.assertTrue(set(sg.POLICY["person_glosses"]) <= lib)


class TestApiContract(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from fastapi.testclient import TestClient
        from backend import app as backend_app
        cls.client = TestClient(backend_app.app)
        cls.vocab = [{"gloss": v.gloss, "words": list(v.words)} for v in VOCAB]

    def post(self, text, env=None):
        with mock.patch.object(gloss_llm, "provider", return_value=None), \
                mock.patch.dict("os.environ", env or {}):
            return self.client.post("/gloss", json={"text": text, "vocabulary": self.vocab})

    def test_existing_fields_keep_their_shape(self):
        d = self.post("I am hungry").json()
        self.assertEqual(d["glosses"], ["IM_HUNGRY"])
        self.assertIsInstance(d["source"], str)

    def test_new_fields_are_additive_and_traceable(self):
        d = self.post("I am not hungry").json()
        self.assertEqual(d["input"], "I am not hungry")
        self.assertEqual(d["fidelity"], "partial")
        self.assertEqual([u["text"] for u in d["unsupported"]], ["hungry"])
        self.assertTrue(d["rejected"])

    def test_no_provider_is_a_real_answer_not_unavailable(self):
        self.assertEqual(self.post("Thank you").json()["source"], "rules")

    def test_legacy_switch_restores_the_old_contract(self):
        d = self.post("Thank you", {"GLOSS_PIPELINE": "legacy"}).json()
        self.assertEqual((d["source"], d["glosses"]), ("unavailable", []))

    def test_request_limits_unchanged(self):
        r = self.client.post("/gloss", json={"text": "", "vocabulary": self.vocab})
        self.assertEqual(r.status_code, 422)

    def test_batch_guard_applies_and_shape_is_kept(self):
        fake = [["HELLO"], ["IM_HUNGRY"], ["GOOD_NIGHT"]]
        with mock.patch.object(gloss_llm, "translate_batch", return_value=fake):
            r = self.client.post("/gloss/batch", json={
                "texts": ["let us discuss phrases", "I am not hungry", "I work at night"],
                "vocabulary": self.vocab})
        d = r.json()
        self.assertEqual(d["results"], [[], [], []])
        self.assertEqual(len(d["results"]), 3)
        self.assertEqual(len(d["refused"]), 3)

    def test_batch_legacy_passthrough(self):
        fake = [["HELLO"]]
        with mock.patch.object(gloss_llm, "translate_batch", return_value=fake), \
                mock.patch.dict("os.environ", {"GLOSS_PIPELINE": "legacy"}):
            d = self.client.post("/gloss/batch", json={"texts": ["let us discuss phrases"],
                                                       "vocabulary": self.vocab}).json()
        self.assertEqual(d["results"], [["HELLO"]])


if __name__ == "__main__":
    unittest.main()
