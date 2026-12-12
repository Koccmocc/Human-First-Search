# Transactional chunk/vector storage

Storage schema 3 adds `embedding_profiles`, `semantic_pages` and
`semantic_chunks`. Existing schema-1/2 databases upgrade inside one transaction;
page records and the keyword index remain intact. Vector search is the next
increment; this step establishes persistence and lifecycle guarantees.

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

## Validation

Ten standard-library tests use explicit small unit vectors to verify portable
bytes, reopen, replacement, independent profiles, invalidation, cascades, invalid
inputs, rollback, stale backfills and schema-2 upgrades/failure rollback. These
geometry fixtures are not semantic relevance tests. An additional real E5
integration test saves actual 384-dimensional vectors, reopens the database and
checks metadata/body/delete lifecycle behavior offline.
