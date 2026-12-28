import unittest

from opentelemetry.proto.trace.v1.trace_pb2 import Span

from clientops.diagnosis import analyze
from clientops.telemetry import contract_evidence
from deploy.pilots import CASES, candidate


class Pilots(unittest.TestCase):
    def test_candidate_requires_unique_matching_value(self):
        for _, _, _, kind, expected, _ in CASES:
            source = f"{kind.upper()} = 42\n"
            self.assertEqual(
                candidate(source, kind, 42, expected), source.replace("42", str(expected))
            )
            for invalid in (source * 2, source.replace("42", "41"), source.replace("42", "42 + 1")):
                with self.assertRaises(ValueError):
                    candidate(invalid, kind, 42, expected)

    def test_contract_requires_bounded_unique_fields_and_matching_failure(self):
        for _, _, _, kind, expected, status in CASES:
            span = Span()
            span.attributes.add(key="contract.kind").value.string_value = kind
            span.attributes.add(key="contract.expected").value.int_value = expected
            attr = span.attributes.add(key="contract.actual")
            for value in [-1, 1000001, expected]:
                attr.value.int_value = value
                detail = {}
                contract_evidence(span, detail)
                self.assertEqual(detail, {})
            attr.value.int_value = 42
            detail = dict(span="a", http=status)
            contract_evidence(span, detail)
            row = dict(trace_id="b", signal="traces", failed=True, service="example", detail=detail)
            self.assertIn("declared contract", analyze([row], True)["root_cause"]["probable"])
            self.assertIsNone(analyze([row], False)["root_cause"])
            detail["http"] = 400
            self.assertIsNone(analyze([row], True)["root_cause"])
            span.attributes.add(key="contract.actual").value.int_value = 43
            other = {}
            contract_evidence(span, other)
            self.assertEqual(other, {})
