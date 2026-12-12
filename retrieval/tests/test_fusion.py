"""Offline ranking tests; these do not evaluate an embedding model."""

from dataclasses import FrozenInstanceError
from fractions import Fraction
import unittest

from retrieval import reciprocal_rank_fusion


class ReciprocalRankFusionTest(unittest.TestCase):
    def test_known_scores_and_source_ranks(self):
        results = reciprocal_rank_fusion(["a", "b"], ["b", "c"])
        self.assertEqual([page.page_id for page in results], ["b", "a", "c"])
        self.assertAlmostEqual(results[0].score, float(Fraction(1, 62) + Fraction(1, 61)))
        self.assertAlmostEqual(results[1].score, float(Fraction(1, 61)))
        self.assertAlmostEqual(results[2].score, float(Fraction(1, 62)))
        self.assertEqual(
            [(page.keyword_rank, page.semantic_rank) for page in results],
            [(2, 1), (1, None), (None, 2)],
        )

    def test_duplicate_ids_neither_gain_votes_nor_consume_ranks(self):
        expected = reciprocal_rank_fusion(["a", "b"], ["b", "c"])
        actual = reciprocal_rank_fusion(["a", "a", "b", "b"], ["b", "b", "c"])
        self.assertEqual(actual, expected)

    def test_ties_are_deterministic_and_do_not_favor_a_source(self):
        forward = reciprocal_rank_fusion(["b", "a"], ["a", "b"])
        reverse = reciprocal_rank_fusion(["a", "b"], ["b", "a"])
        self.assertEqual([page.page_id for page in forward], ["a", "b"])
        self.assertEqual(
            [(page.page_id, page.score) for page in forward],
            [(page.page_id, page.score) for page in reverse],
        )
        # Equal RRF scores can also have different best source ranks.
        results = reciprocal_rank_fusion(
            ["b", "d", "a"], ["c", "e", "a"], rank_constant=1
        )
        self.assertEqual([page.page_id for page in results], ["b", "c", "a", "d", "e"])

    def test_empty_and_single_sources(self):
        self.assertEqual(reciprocal_rank_fusion([], []), [])
        for keyword, semantic in ((["b", "a"], []), ([], ["b", "a"])):
            with self.subTest(keyword=keyword):
                self.assertEqual(
                    [page.page_id for page in reciprocal_rank_fusion(keyword, semantic)],
                    ["b", "a"],
                )

    def test_top_k_truncates_without_padding(self):
        results = reciprocal_rank_fusion(["a", "b"], ["b", "c"], top_k=1)
        self.assertEqual([page.page_id for page in results], ["b"])
        self.assertEqual(len(reciprocal_rank_fusion(["a"], [], top_k=100)), 1)

    def test_zero_top_k_does_not_consume_inputs(self):
        def unexpected_read():
            raise AssertionError("Ranking was consumed")
            yield "a"

        self.assertEqual(reciprocal_rank_fusion(unexpected_read(), unexpected_read(), top_k=0), [])

    def test_generators_and_inputs_are_supported_without_mutation(self):
        source = ["a", "b", "a"]
        expected = reciprocal_rank_fusion(source, ["b"])
        self.assertEqual(reciprocal_rank_fusion(iter(source), (x for x in ["b"])), expected)
        self.assertEqual(source, ["a", "b", "a"])

    def test_page_ids_are_preserved_exactly(self):
        ids = ["0001", "page:two", " страница "]
        self.assertEqual([page.page_id for page in reciprocal_rank_fusion(ids, [])], ids)

    def test_results_are_immutable(self):
        result = reciprocal_rank_fusion(["a"], [])[0]
        with self.assertRaises(FrozenInstanceError):
            result.score = 0

    def test_invalid_integer_parameters(self):
        for name in ("top_k", "rank_constant"):
            for value in (True, False, 1.5, "2", None):
                with self.subTest(name=name, value=value), self.assertRaises(TypeError):
                    reciprocal_rank_fusion([], [], **{name: value})
        for kwargs in ({"top_k": -1}, {"rank_constant": 0}, {"rank_constant": -1},
                       {"top_k": 0, "rank_constant": 0}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                reciprocal_rank_fusion([], [], **kwargs)

    def test_invalid_rankings_are_rejected_in_either_source(self):
        for ranking, error in (("abc", TypeError), (b"abc", TypeError),
                               ([1], TypeError), ([None], TypeError),
                               ([""], ValueError), ([" \t"], ValueError)):
            for keyword, semantic in ((ranking, []), ([], ranking)):
                with self.subTest(keyword=keyword, semantic=semantic), self.assertRaises(error):
                    reciprocal_rank_fusion(keyword, semantic)


if __name__ == "__main__":
    unittest.main()
