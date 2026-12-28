import asyncio
import json
import unittest

import httpx

from clientops.decision import rule
from clientops.evaluation import (
    MODEL,
    OLLAMA,
    UNKNOWN,
    corpus,
    evaluate,
    ground,
    model_prompt,
    score,
    summarize,
)


class Evaluation(unittest.TestCase):
    def test_cases_and_replay(self):
        cases = list(corpus())
        self.assertEqual(len({c.signals for c in cases}), 38)
        self.assertEqual(len({c.name for c in cases}), 38)
        result = asyncio.run(evaluate())
        self.assertNotIn("ollama", result)
        for strategy in ("rules", "workflow"):
            all_cases = result[strategy]["all"]
            self.assertEqual(result[strategy]["held_out"]["cases"], 12)
            self.assertEqual(all_cases["accuracy"]["passed"], 38)
            self.assertEqual(all_cases["citation_support"]["fraction"], 1)
            self.assertEqual(all_cases["abstention_precision"]["fraction"], 1)
        self.assertEqual(result["workflow"]["all"]["tool_selection"]["passed"], 38)
        self.assertIsNone(result["rules"]["all"]["tool_selection"]["fraction"])

    def test_reject_bad_citations_and_wrong_tool(self):
        case = next(corpus())
        review = rule(case.rows())
        review.evidence_ids.append("south:obs:0")
        result = score(case, review, ["obs", "obs"])
        self.assertFalse(result["supported"])
        self.assertFalse(result["tools_correct"])
        review.verdict = UNKNOWN
        metrics = summarize([dict(expected=case.expected, ms=5, tokens=0, **score(case, review))])
        self.assertEqual(metrics["abstention_precision"]["fraction"], 0)
        self.assertIsNone(metrics["abstention_recall"]["fraction"])

    def test_citation_grounding_never_changes_one_diagnosis_into_another(self):
        for case in corpus():
            for verdict in ("release_config", "shared_dependency", "checkout_failure", UNKNOWN):
                with self.subTest(case=case.name, verdict=verdict):
                    checked = ground(verdict, case.rows())
                    if verdict == case.expected and verdict != UNKNOWN:
                        self.assertTrue(score(case, checked)["supported"])
                    else:
                        self.assertEqual(checked.verdict, UNKNOWN)
                        self.assertEqual(checked.evidence_ids, [])

    def test_saved_model_run(self):
        from pathlib import Path

        model = json.loads((Path(__file__).parents[1] / "docs/evaluation.json").read_text())[
            "ollama"
        ]
        self.assertGreater(model["all"]["raw_accuracy"]["fraction"], 0.90)
        self.assertGreater(model["all"]["diagnosis"]["passed"], 0)
        self.assertEqual(model["all"]["abstention_recall"]["fraction"], 1)
        self.assertEqual(model["all"], summarize(model["records"]))
        for case, row in zip(corpus(), model["records"], strict=True):
            self.assertEqual(row["signals"], list(case.signals))
            self.assertEqual(row["model_prompt"], model_prompt(case.rows()))
            self.assertEqual(row["raw_correct"], row["raw_verdict"] == case.expected)
            for k, v in score(case, ground(row["raw_verdict"], case.rows())).items():
                self.assertEqual(row[k], v)

    def test_normalized_inputs(self):
        cases = list(corpus())
        self.assertEqual(model_prompt(cases[10].rows()), model_prompt(cases[14].rows()))
        self.assertIn("Color two: BLUE", model_prompt(cases[12].rows()))
        self.assertIn("Color two: RED", model_prompt(cases[10].rows()))
        self.assertIn("none", model_prompt(cases[11].rows()))

    def test_raw_model_errors_are_scored_before_validation(self):
        seen = []

        def respond(request):
            self.assertEqual(request.url.host, "127.0.0.1")
            if request.url.path == "/api/tags":
                return httpx.Response(200, json={"models": [{"name": MODEL, "digest": "demo"}]})
            prompt = json.loads(request.content)["prompt"]
            seen.append(prompt)
            return httpx.Response(
                200,
                json={
                    "response": json.dumps({"verdict": "release_config"}),
                    "prompt_eval_count": 9,
                    "eval_count": 3,
                },
            )

        with httpx.Client(base_url=OLLAMA, transport=httpx.MockTransport(respond)) as client:
            result = asyncio.run(evaluate(client))
        self.assertEqual(seen, [model_prompt(c.rows()) for c in corpus()])
        first = result["ollama"]["records"][0]
        wrong = result["ollama"]["records"][2]
        self.assertFalse(wrong["raw_correct"])
        self.assertTrue(wrong["correct"])
        self.assertEqual(wrong["raw_verdict"], "release_config")
        self.assertEqual(first["citations"], [r.id for r in next(corpus()).rows()])
        self.assertEqual(result["ollama"]["records"][1]["verdict"], UNKNOWN)
        self.assertEqual(result["ollama"]["all"]["tokens"], 38 * 12)
        self.assertEqual(
            result["workflow"]["records"][0]["case"], result["ollama"]["records"][0]["case"]
        )
