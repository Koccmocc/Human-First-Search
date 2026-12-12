# Semantic model choice and token-aware chunks

`split_text` and its `TextChunk` result prepare source-preserving passages. The
[optional E5 CPU encoder](e5-encoder.md) now computes real query/passage embeddings.
[Storage schema 3](vector-storage.md) now persists chunks/vectors transactionally.

## First model

Choose [intfloat/e5-small-v2](https://huggingface.co/intfloat/e5-small-v2) as the
initial English retrieval encoder. Its model card declares MIT licensing,
384-dimensional embeddings and a 512-token input limit. It requires `query: `
for queries and `passage: ` for documents, followed by normalized embeddings.
This is a baseline choice; relevance on our corpus has not been evaluated.
MiniLM-L6-v2 was also considered as a smaller general sentence encoder.

Pin revision `ffb93f3bd4047442299a41ebb6fa998a38507c52` instead of `main`.
The [pinned tokenizer file](https://huggingface.co/intfloat/e5-small-v2/blob/ffb93f3bd4047442299a41ebb6fa998a38507c52/tokenizer.json)
is the intended offset tokenizer. No model files or weights are committed.
Ukrainian/Russian retrieval needs a multilingual encoder and separate validation.

The encoder fingerprints revision, artifact hashes, runtime versions,
pooling/normalization, prefixes and chunking settings. Future vector storage must
save that configuration, plus each chunk's parent `page_id` and `text_hash`.

## Chunk contract

`split_text(text, tokenizer, max_tokens=512, overlap_tokens=64, prefix="passage: ")`
returns ordered immutable `TextChunk` objects containing a zero-based `index`,
`start_char`, exclusive `end_char`, exact source `text` and `token_count`.
The count includes the prefix and special tokens, not just the body.

The tokenizer must expose `encode(text, add_special_tokens=...)`, token IDs and
ordered character offsets. Disable padding and truncation. Adjacent tokens may
share overlapping source spans: E5 normalization expands some Hangul characters
into several tokens. Such spans are grouped and never split between chunks.
Offsets must have nondecreasing starts/ends; byte-offset tokenizers are unsupported.

The body budget reserves the tokenizer's actual prefix/special-token count.
Overlap is measured in original body tokens and rounded to whole source-span
groups; fully covered redundant windows are skipped. The final `prefix + slice` is
tokenized again: cutting at a WordPiece continuation can increase its standalone
token count. Oversized windows shrink until they fit. The next window still
advances when shrinking reduces the available overlap. An impossible single span
raises an error rather than returning truncated content.

The splitter preserves source slices, including whitespace gaps; decoding token
IDs could normalize the original text. Empty/whitespace-only/tokenizer-empty
bodies yield no chunks. With zero overlap, tokenizer-visible bodies reconstruct
exactly by joining their chunks. Overlap must be smaller than the body budget;
booleans/nonintegers/negative limits and invalid offsets are rejected. A future
model adapter must enforce E5's 512-token maximum even though this independent
splitter accepts other budgets for other tokenizers.

## Optional tokenizer environment

Core unit tests use the standard library. For the Rust tokenizer, use standard
CPython 3.11+ with a compatible binary wheel, rather than Windows MinGW Python.
Create an isolated environment under ignored `build/` and install:

```sh
python -m venv build/semantic-venv
# On Windows use build/semantic-venv/Scripts/python.exe instead.
build/semantic-venv/bin/python -m pip install -r retrieval/requirements-tokenizer.txt
```

Once the pinned `tokenizer.json` has been downloaded into `build/e5-tokenizer.json`:

```python
from tokenizers import Tokenizer
from retrieval import split_text

tokenizer = Tokenizer.from_file("build/e5-tokenizer.json")
tokenizer.no_truncation()
tokenizer.no_padding()
chunks = split_text(page["text"], tokenizer)
assert all(chunk.token_count <= 512 for chunk in chunks)
```

Importing `retrieval` never fetches a model or imports optional packages. The
pinned tokenizer requirement is not a full environment lockfile; record the
actual dependency versions for reproduction.

## Validation and limits

Ten offline tests cover source preservation, overlap, prefix/special-token
accounting, exact boundaries, window shrinking, impossible spans, empty input
and invalid parameters/offsets, plus a Hangul expansion regression. They test window invariants with an explicit
character tokenizer, not embedding quality, and run as `retrieval.chunking`.

The separate local Rust WordPiece check uses a deliberately tiny test vocabulary
to exercise continuation retokenization and Unicode offsets. It is not the E5
tokenizer and does not establish E5 budget compatibility on the corpus.
The initial E5 download stalled; the pinned tokenizer and weights are now
downloaded and verified. All 500 saved pages produced 3849 chunks, each at most
512 tokens including the four prefix/special tokens. Every slice matched source
text, and both the raw Rust tokenizer and the encoder's Transformers tokenizer
agreed on input lengths. The original corpus SHA-256 remained unchanged.
Vector storage and exact cosine retrieval are implemented. Corpus-wide semantic/
hybrid relevance evaluation remains.
