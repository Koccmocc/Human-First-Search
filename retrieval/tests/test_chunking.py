"""Tokenizer-independent window invariants; this does not test semantic quality."""

from dataclasses import dataclass
import unittest

from retrieval.chunking import split_text


@dataclass
class Encoded:
    ids: list[int]
    offsets: list[tuple[int, int]]


class CharacterTokenizer:
    """Transparent unit-test tokenizer: one character per token plus two specials."""

    def encode(self, text, *, add_special_tokens=True):
        ids = [ord(character) for character in text]
        offsets = [(i, i + 1) for i in range(len(text))]
        if add_special_tokens:
            ids = [-1, *ids, -2]
            offsets = [(0, 0), *offsets, (0, 0)]
        return Encoded(ids, offsets)


class ChunkingTest(unittest.TestCase):
    def assert_coverage(self, text, chunks):
        self.assertEqual(chunks[0].start_char, 0)
        self.assertEqual(chunks[-1].end_char, len(text))
        for i, chunk in enumerate(chunks):
            self.assertEqual(chunk.index, i)
            self.assertEqual(chunk.text, text[chunk.start_char:chunk.end_char])
            if i:
                self.assertGreater(chunk.start_char, chunks[i - 1].start_char)
                self.assertLessEqual(chunk.start_char, chunks[i - 1].end_char)
                self.assertGreater(chunk.end_char, chunks[i - 1].end_char)

    def test_short_text_is_one_exact_span(self):
        text = "  Привіт 🙂\n"
        tokenizer = CharacterTokenizer()
        chunks = split_text(text, tokenizer, max_tokens=50, overlap_tokens=2, prefix="p:")
        self.assertEqual(len(chunks), 1)
        self.assert_coverage(text, chunks)
        self.assertEqual(chunks[0].token_count, len(text) + 4)

    def test_overlap_and_budget_include_prefix_and_special_tokens(self):
        text = "abcdefghijklmnopqrstuvwxyz"
        tokenizer = CharacterTokenizer()
        chunks = split_text(text, tokenizer, max_tokens=10, overlap_tokens=2, prefix="p:")
        self.assert_coverage(text, chunks)
        for chunk in chunks:
            self.assertEqual(chunk.token_count, len(tokenizer.encode("p:" + chunk.text).ids))
            self.assertLessEqual(chunk.token_count, 10)
        for left, right in zip(chunks, chunks[1:]):
            self.assertEqual(left.end_char - right.start_char, 2)

    def test_no_overlap_reconstructs_source_exactly(self):
        text = "code:\n  x = 1\n\t🙂 end  "
        chunks = split_text(text, CharacterTokenizer(), max_tokens=10, overlap_tokens=0, prefix="")
        self.assert_coverage(text, chunks)
        self.assertEqual("".join(chunk.text for chunk in chunks), text)

    def test_exact_budget_has_no_redundant_tail(self):
        chunks = split_text("abcdef", CharacterTokenizer(), max_tokens=10,
                            overlap_tokens=2, prefix="p:")
        self.assertEqual(len(chunks), 1)
        self.assertEqual(chunks[0].token_count, 10)

    def test_retokenization_growth_shrinks_windows_without_losing_text(self):
        class GrowingTokenizer(CharacterTokenizer):
            def encode(self, text, *, add_special_tokens=True):
                encoded = super().encode(text, add_special_tokens=add_special_tokens)
                if add_special_tokens and text.startswith("p:") and len(text) > 2:
                    encoded.ids += [999, 999]
                return encoded

        tokenizer = GrowingTokenizer()
        text = "abcdefghijklmno"
        chunks = split_text(text, tokenizer, max_tokens=10, overlap_tokens=3, prefix="p:")
        self.assert_coverage(text, chunks)
        self.assertTrue(all(chunk.token_count <= 10 for chunk in chunks))

    def test_impossible_span_raises_instead_of_truncating(self):
        class ImpossibleTokenizer(CharacterTokenizer):
            def encode(self, text, *, add_special_tokens=True):
                encoded = super().encode(text, add_special_tokens=add_special_tokens)
                if add_special_tokens and text == "x":
                    encoded.ids += [999] * 100
                return encoded

        with self.assertRaisesRegex(ValueError, "cannot fit"):
            split_text("x", ImpossibleTokenizer(), max_tokens=4, overlap_tokens=0, prefix="")

    def test_empty_and_whitespace_bodies_have_no_chunks(self):
        for text in ("", " \t\r\n"):
            with self.subTest(text=text):
                self.assertEqual(split_text(text, CharacterTokenizer()), [])

    def test_invalid_parameters(self):
        for name in ("max_tokens", "overlap_tokens"):
            for value in (True, 1.5, None):
                with self.subTest(name=name, value=value), self.assertRaises(TypeError):
                    split_text("text", CharacterTokenizer(), **{name: value})
        for options in ({"max_tokens": 0}, {"overlap_tokens": -1},
                        {"max_tokens": 8, "prefix": "too long"},
                        {"max_tokens": 10, "overlap_tokens": 6, "prefix": "p:"}):
            with self.subTest(options=options), self.assertRaises(ValueError):
                split_text("text", CharacterTokenizer(), **options)
        with self.assertRaises(TypeError):
            split_text(None, CharacterTokenizer())
        with self.assertRaises(TypeError):
            split_text("text", CharacterTokenizer(), prefix=None)

    def test_invalid_offsets_are_rejected(self):
        class BadTokenizer(CharacterTokenizer):
            def encode(self, text, *, add_special_tokens=True):
                encoded = super().encode(text, add_special_tokens=add_special_tokens)
                if not add_special_tokens:
                    encoded.offsets = [(1, 2), (0, 1)]
                return encoded

        with self.assertRaisesRegex(ValueError, "ordered"):
            split_text("ab", BadTokenizer())

    def test_normalization_expansion_keeps_shared_source_characters_together(self):
        class ExpandingTokenizer(CharacterTokenizer):
            def encode(self, text, *, add_special_tokens=True):
                ids, offsets = [], []
                for i, character in enumerate(text):
                    count = 3 if character in "한국" else 1
                    ids.extend([ord(character)] * count)
                    offsets.extend([(i, i + 1)] * count)
                if add_special_tokens:
                    ids = [-1, *ids, -2]
                    offsets = [(0, 0), *offsets, (0, 0)]
                return Encoded(ids, offsets)

        tokenizer = ExpandingTokenizer()
        text = "한a한국b"
        for overlap in (0, 2):
            with self.subTest(overlap=overlap):
                chunks = split_text(text, tokenizer, max_tokens=8, overlap_tokens=overlap, prefix="p:")
                self.assert_coverage(text, chunks)
                self.assertTrue(all(chunk.token_count <= 8 for chunk in chunks))
                if overlap == 0:
                    self.assertEqual("".join(chunk.text for chunk in chunks), text)


if __name__ == "__main__":
    unittest.main()
