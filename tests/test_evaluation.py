"""Verify the eval harness can detect ranking and grouping regressions."""

import json
import unittest
from unittest.mock import patch

from evals.audit import audit
from evals.run import family_metrics, pairs, precision_recall, retrieval


class ScoringTest(unittest.TestCase):
    def test_snapshot_audit_flags_integrity_and_reports_only_aggregates(self):
        source = {"origin": "human", "file": "/private/session.jsonl", "record": 2, "session_id": "one"}
        original = {"id": "1", "text": "private prompt", "sources": [source]}
        groups = [
            {"family": "Private workflow", "template": "Handle {{private input}}", "representative_ids": ["1"],
             "prompts": [original, {"id": "2", "text": "second private prompt",
                                    "sources": [{**source, "session_id": "two"}]}]},
            {"family": "", "template": "Handle {{private input}}", "representative_ids": ["unknown"],
             "prompts": [{**original, "sources": []}]},
        ]
        result = audit(groups)
        self.assertEqual(result["unique_originals"], 2)
        self.assertEqual(result["browse_only_clusters"], 1)
        self.assertEqual(result["reusable_clusters_supported_by_multiple_human_sessions"], 1)
        self.assertEqual(result["issues"], {"invalid_representative_sets": 1, "originals_without_provenance": 1,
                                            "duplicate_original_assignments": 1})
        self.assertNotIn("private", json.dumps(result).casefold())

    def test_pair_metrics_penalize_both_false_merges_and_splits(self):
        expected = pairs([["a", "b", "c"], ["d", "e"]])
        actual = pairs([["a", "b", "d"], ["c"], ["e"]])
        self.assertEqual(precision_recall(expected, actual), {"precision": 1 / 3, "recall": 1 / 4})

    def test_family_merge_cannot_hide_a_browse_only_prompt(self):
        groups = [
            {"family": "Goal loop", "prompts": [{"text": "start"}, {"text": "stop"}, {"text": "bullets"}]},
            {"family": "PRs", "prompts": [{"text": "rank"}]},
        ]
        expected = {"start": "goal", "stop": "goal", "bullets": None, "rank": "pr"}
        actual = family_metrics(groups, {text: text for text in expected}, expected)
        self.assertEqual(actual, {"precision": 1 / 3, "recall": 1.0, "correct_retrieval_visibility": 3})

    def test_top_three_mrr_abstention_and_duplicates_are_independent(self):
        wrong = {"family": "Same", "examples": [{"text": "unrelated"}]}
        relevant = {"family": "Same", "examples": [{"text": "match"}]}
        responses = [json.dumps(hits) for hits in ([wrong, relevant], [], [wrong])]
        with patch("evals.run.cli", side_effect=responses):
            actual = retrieval("unused", {"unrelated": "other", "match": "target"},
                               {"target": ["useful"], None: ["unrelated", "near miss"]})
        self.assertEqual(actual["top_1"], 1)
        self.assertEqual(actual["correct_abstentions"], 1)
        self.assertEqual(actual["out_of_scope_count"], 2)
        self.assertEqual(actual["in_scope_recall_at_3"], 1.0)
        self.assertEqual(actual["in_scope_mrr_at_3"], .5)
        self.assertEqual(actual["duplicate_families"], 1)
