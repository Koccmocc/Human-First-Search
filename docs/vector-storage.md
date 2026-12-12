# Transactional chunk/vector storage

Storage schema 3 adds `embedding_profiles`, `semantic_pages` and
`semantic_chunks`. Existing schema-1/2 databases upgrade inside one transaction;
page records and the keyword index remain intact. Exact cosine page search is
available through `search_semantic` as described below.

## Save precomputed embeddings

```python
from retrieval import E5Encoder, PageStore

encoder = E5Encoder("build/models/e5-small-v2")
chunks = encoder.split(page["text"])
vectors = encoder.encode_passages([chunk.text for chunk in chunks])
with PageStore("data/search.sqlite3") as store:
    fingerprint = store.upsert_indexed(page, encoder.profile, chunks, vectors)
    assert fingerprint == encoder.fingerprint
```

Encoding happens before the write transaction. `upsert_indexed` commits the full
page record, FTS changes and its new embeddings together. A failed validation,
iteration or SQL write leaves the previous complete page/index state intact.
It returns the canonical profile's SHA-256 fingerprint, using the same JSON
serialization as the E5 adapter.

To backfill an existing page without overwriting its record, call
`save_embeddings(page_id, text_hash, profile, chunks, vectors)`. The method checks
the source hash before preparation and again inside the write transaction. If a
page changes or disappears while embeddings are computed, the stale write fails.
`embedding_count(page_id, fingerprint)` returns `None` when that profile is not
ready, zero for an explicitly completed empty result, otherwise the chunk count.
The count is a status observation, not an atomic permission to skip future writes.

## Consistency rules

- Each profile records canonical configuration JSON and a positive dimension;
  only L2-normalized finite vectors are accepted. Different fingerprints are
  stored separately, never merged into one vector space.
- Each chunk stores its index, original character bounds, input token count and
  little-endian float32 BLOB. Chunk text is read from the parent page, not copied.
  The store verifies exact source slices, ordered coverage, dimension, vector
  count, finite float32 values and unit length. Tokenization/model provenance
  still belongs to the encoder; storage does not recompute the model.
- Replacement removes prior chunks for that page/profile, including extra old
  tail chunks. Other profiles of unchanged text can coexist for comparisons.
- A body/hash change invalidates every profile for that page in the page write's
  transaction. A title/timestamp-only change preserves body-only embeddings.
- Deleting a page cascades through completion markers and chunks. Small unused
  profile descriptions are retained; they contain no vectors or page text.
- Ordinary JSONL import remains valid: changed bodies become unindexed until
  embeddings are rebuilt. An interrupted or failed import rolls back invalidation
  along with the page/FTS writes. Snapshot absence does not delete anything.

These guarantees apply to writes through `PageStore`. Its connections enable
SQLite foreign keys; manual writes that disable foreign keys/triggers can break
invariants. See [SQLite foreign-key actions](https://www.sqlite.org/foreignkeys.html).

## Exact cosine page search

```python
query_vector = encoder.encode_query("How can I undo database changes?")
with PageStore("data/search.sqlite3") as store:
    hits = store.search_semantic(query_vector, encoder.fingerprint, top_k=10)
```

Results are immutable `SemanticPage` objects with `page_id`, `url`, `title`,
plain-text `excerpt`, cosine `score` and the winning `chunk_index` / character
bounds. Each page appears once, ranked by its maximum chunk cosine. Equal chunk
scores choose the earliest chunk; equal page scores choose ascending `page_id`.
Scores lie in [-1, 1], including negative matches, and are not probabilities.
The excerpt is the first 400 characters of the winning source chunk, with an
ellipsis when needed. The stored coordinates still cover the whole chunk.

The query must have the profile's dimension and finite unit-length components.
Unknown profiles fail explicitly; no different model's vectors are substituted.
Known profiles without current chunks return no results. `top_k` is an integer
from 0 to 1000; fewer than K matches are not padded. Validation still applies
when K is zero. Ranking and hydration use one read transaction, preserving a
consistent snapshot if another connection updates or deletes a page.

The first implementation scans only the requested profile's current chunks,
decodes portable float32 values and computes exact cosine with the standard
library. There is no approximate index or in-memory cache to become stale.
Work is O(CD + P log P) for C chunks, dimension D and P matched pages. Benchmark
before choosing NumPy matrix caching or FAISS for larger corpora. Maximum-chunk
aggregation can favor longer pages; relevance evaluation remains necessary.

## Validation

Ten standard-library tests use explicit small unit vectors to verify portable
bytes, reopen, replacement, independent profiles, invalidation, cascades, invalid
inputs, rollback, stale backfills and schema-2 upgrades/failure rollback. These
geometry fixtures are not semantic relevance tests. An additional real E5
integration test saves actual 384-dimensional vectors, reopens the database and
checks metadata/body/delete lifecycle behavior offline. Six additional geometric
search tests cover ranking/deduplication, ties, limits, profile isolation, stale
result removal, excerpts and a concurrent WAL writer/read-snapshot scenario.
A ninth real-model test saves database/astronomy/baking passages, reopens SQLite
and retrieves the database passage first for an undo-transaction query. This is
a functional sanity check, not a relevance benchmark on the real 500-page corpus.
