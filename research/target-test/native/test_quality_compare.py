"""Failed, missing and unverified completions must not disappear from scores."""
import unittest

from quality_compare import compare, indexed


def row(case, frames, verified=True):
    return dict(case=case, seed=11, returncode=0, best_frames=frames,
                suite_sha256='suite', case_sha256='origin-' + case, executable_sha256='executable',
                best_replay=dict(agrees=verified, stop_reason='completed', match_frames=frames))


class ComparisonTests(unittest.TestCase):
    def test_speedup_does_not_hide_missing_attempt(self):
        report = compare([row('a', 100), row('b', 200)], [row('a', 50)], [('a', 11), ('b', 11)])
        self.assertEqual(report['median_ratio_common_completions'], .5)
        self.assertEqual(report['candidate_completions'], 1)
        self.assertEqual(report['missing_candidate'], 1)
        self.assertEqual(report['outcomes']['missing_pair'], 1)
        self.assertEqual(report['outcomes']['lost_completion'], 0)

    def test_unverified_claim_is_not_completion(self):
        report = compare([], [row('a', 50, False)], [('a', 11)])
        self.assertEqual(report['candidate_completions'], 0)
        self.assertIsNone(report['median_ratio_common_completions'])

    def test_duplicate_seed_rejected(self):
        with self.assertRaises(ValueError):
            indexed([row('a', 10), row('a', 20)])

    def test_backstop_is_not_equal_proposal_budget(self):
        baseline = dict(row('a', 100), program_ticks=10_000_000)
        candidate = dict(row('a', 90), program_ticks=20_000_000)
        report = compare([baseline], [candidate], [('a', 11)])
        self.assertEqual(report['common_completions'], 1)
        self.assertEqual(report['both_budget_common_completions'], 0)
        self.assertIsNone(report['median_ratio_both_budget_common_completions'])

    def test_actual_failure_is_lost_completion(self):
        failed = dict(row('a', None), best_replay={})
        report = compare([row('a', 100)], [failed], [('a', 11)])
        self.assertEqual(report['outcomes']['lost_completion'], 1)

    def test_incompatible_evidence_rejected(self):
        for field in ('suite_sha256', 'case_sha256', 'executable_sha256'):
            with self.subTest(field=field), self.assertRaises(ValueError):
                compare([row('a', 100)], [dict(row('a', 90), **{field: 'different'})], [('a', 11)])


if __name__ == '__main__':
    unittest.main()
