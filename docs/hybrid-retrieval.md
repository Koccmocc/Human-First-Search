# Indexing and hybrid retrieval

## Scope and current state

The additional assignment covers durable page storage, add/update/delete,
keyword and semantic search, ranking fusion and a Top-K page result. The crawler
already produces the [schema 1 JSONL input](indexer-handoff.md). Its C++20 code
remains the producer; the new `retrieval` package uses Python 3.11+ to simplify
embedding model support and a later FastAPI adapter.

**Implemented in this increment:** page-level reciprocal rank fusion (RRF),
its immutable result type and offline unit tests. There is no page database,
BM25 retriever, embedding model or query-to-pages search engine yet.

The inspected `team/main` revision was
`3761240` (2026-12-12): `/api/search` returns example results. This component
does not modify that backend or assume the reverted search service is active.

## Method choices

| Problem | Alternatives considered | Initial choice and reason |
| --- | --- | --- |
| Keyword relevance | TF-IDF; BM25 | SQLite FTS5 with BM25: an inverted index with term frequency and document length handling, in the same local database as page storage. |
| Semantic relevance | Exact vector search; approximate nearest neighbor indexes such as FAISS/HNSW | Sentence Transformers encoder and exact cosine comparison first. Measure actual chunk counts, memory and latency before adding an approximate index. |
| Combine rankings | Weighted raw scores; calibrated/normalized scores; RRF | Equal-weight RRF uses positions, avoiding direct comparison of BM25 and cosine magnitudes. Evaluate weights/alternatives after a labeled baseline exists. |
| Persistence | Separate page/vector files; database | SQLite as the source of truth for pages and later chunks/vectors, with transactional updates and deletes. |

[SQLite FTS5](https://www.sqlite.org/fts5.html) supplies the keyword index and
`bm25()` function. SQLite sorts its BM25 values with smaller values first.
[Sentence Transformers](https://www.sbert.net/examples/sentence_transformer/applications/semantic-search/README.html)
documents asymmetric query-to-passage search and the `encode_query` /
`encode_document` interfaces. The concrete model, revision, license and CPU cost
will be checked when that adapter is implemented; no model is downloaded now.

The planned flow is:

```mermaid
flowchart LR
    J[Crawler JSONL] --> D[(SQLite pages)]
    D --> B[FTS5 / BM25]
    D --> C[Token chunks and embeddings]
    Q[Query] --> B
    Q --> S[Semantic cosine search]
    C --> S
    B --> F[RRF: implemented primitive]
    S --> A[Aggregate chunks to pages]
    A --> F
    F --> K[Load Top-K pages]
```

## Fusion contract and example

Run from the repository root:

```python
from retrieval import reciprocal_rank_fusion

pages = reciprocal_rank_fusion(
    keyword_ranking=["page-a", "page-b"],
    semantic_ranking=["page-b", "page-c"],
    top_k=2,
)
assert [page.page_id for page in pages] == ["page-b", "page-a"]
assert pages[0].keyword_rank == 2
assert pages[0].semantic_rank == 1
```

Each source is a finite, best-first iterable of exact, nonblank string page IDs.
It supplies rankings, not raw scores. Remove chunk-level duplicates by aggregating
to pages before calling this function. As an additional safeguard, repeated IDs
within a source receive one vote and do not consume positions: `[a, a, b]` is
equivalent to `[a, b]`. IDs are never converted to numbers or normalized.

For every page, sum `1 / (rank_constant + rank)` over sources containing it;
ranks start at 1 and the default constant is 60. See
[the RRF formula](https://www.elastic.co/docs/reference/elasticsearch/rest-apis/reciprocal-rank-fusion).
The result includes `page_id`, `score`, `keyword_rank` and `semantic_rank`.
Missing source ranks are `None`. Larger fused scores come first; exact float
ties use the best source rank and then the page ID in ascending order.

`top_k` is a nonnegative integer; `rank_constant` is a positive integer. Booleans
are rejected. `top_k=0` returns an empty list without consuming or validating
rankings. Otherwise invalid ID types or blank IDs raise an error. Empty sources
are supported and results are never padded to K. Callers choose candidate windows
before fusion, typically larger than the requested final K. Work is
O(N + U log U), with O(U) memory for N input IDs and U distinct pages.

The score is a ranking signal, not a relevance probability or an AI-authorship
score. Supporting an empty source does not establish a silent fallback policy
for a failed embedding service; the future search engine must report its mode.

## Small implementation steps

1. **Done:** independent fusion primitive, deterministic ties and validation.
2. SQLite page schema, transactional upsert/delete, restart tests and JSONL import.
   Preserve crawler `page_id`; importing a partial crawl must not delete absent pages.
3. FTS5 synchronization, safe user-query handling, BM25 and page excerpts.
4. Real encoder, token-aware chunks and persisted vectors. Store a fingerprint
   of model revision, dimension, prompts, normalization and chunking settings.
   Start with body-only embeddings; reuse only for unchanged exact input/config.
5. Exact cosine retrieval, maximum chunk score per page, RRF and hydrated Top-K
   results. Updates remove stale chunks/vectors; deletion removes all representations.
6. Relevance evaluation comparing keyword, semantic and hybrid results, then an
   API adapter and end-to-end corpus import/update/delete/search demonstration.

Each step gets its own reviewable commit. Crawler changes take priority only
when they block ingestion or reveal a correctness defect. English corpus/query
evaluation is the initial baseline; multilingual behavior requires a suitable
model and separate evaluation. The API's `aiScore` remains a separate classifier
output and must not be derived from retrieval scores.

## Tests

No third-party Python packages, network or model download are needed:

```sh
python -B -m unittest discover -s retrieval/tests -v
```

The same tests run as `retrieval.fusion` in the existing CTest suite and Windows,
Linux and macOS workflows. They verify fusion arithmetic, rank provenance,
duplicate handling, deterministic ties, empty inputs, Top-K bounds and invalid
arguments. They do not measure semantic or hybrid search quality.
