# Indexing and hybrid retrieval

## Scope and current state

The additional assignment covers durable page storage, add/update/delete,
keyword and semantic search, ranking fusion and a Top-K page result. The crawler
already produces the [schema 1 JSONL input](indexer-handoff.md). Its C++20 code
remains the producer; the new `retrieval` package uses Python 3.11+ to simplify
embedding model support and a later FastAPI adapter.

**Implemented:** page-level reciprocal rank fusion (RRF), its immutable result
type, transactional SQLite page storage, a JSONL import API/command and offline
tests. BM25 retrieval, embeddings and a query-to-pages search engine are pending.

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
    J[Crawler JSONL import: implemented] --> D[(SQLite pages: implemented)]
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
2. **Done:** SQLite page schema, transactional upsert/delete, restart tests and
   JSONL file import. Preserve crawler `page_id`; importing a partial
   crawl must not delete absent pages.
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

## Page storage

`PageStore` accepts crawler-style mappings and stores the five core string fields
(`page_id`, `url`, `title`, `text`, `text_hash`) in columns. All remaining fields,
including `schema_version` and unknown additive provenance metadata, are stored
as JSON. The text is stored once. No ORM, separate server or third-party Python
package is needed; see the [Python SQLite interface](https://docs.python.org/3/library/sqlite3.html).

```python
from retrieval import PageStore

# `page` is an already parsed crawler schema-1 record.
# Create the parent directory first; keep local databases under ignored data/.
with PageStore("data/search.sqlite3") as store:
    store.upsert(page)
    assert store.get(page["page_id"]) == page
    print(store.count())
    # store.delete(page["page_id"])  # True if present, False if already absent.
```

`upsert` replaces the complete record at the same exact `page_id`. A metadata-only
change is saved even if the body hash is unchanged; removed metadata keys do not
survive replacement. Different URLs with identical text remain separate pages at
this layer. A search-time duplicate policy can be evaluated independently.

`upsert_many(records)` streams a finite iterable within one transaction and
returns the number of input records, including repeated IDs. The last occurrence
of an ID wins. Invalid records, input iteration errors and SQL failures roll back
the entire call, including replacements of existing pages. Unmentioned pages
remain. Each write method commits before returning; the `with PageStore(...)`
context closes the connection and does not wrap its body in a transaction.

The boundary checks integer corpus schema 1, core string types, nonblank URL/text,
and both SHA-256 fingerprints against the exact UTF-8 bytes. Empty titles are
allowed. Unknown metadata must be JSON serializable; NaN/Infinity are rejected.
This is not a replacement for the crawler audit: HTTP URL canonicalization,
language/provenance semantics and manifest/journal consistency still require
the [handoff verification](indexer-handoff.md). It neither normalizes text nor
recanonicalizes URLs. Returned records are detached copies.

The database has a separate application ID and storage schema version 1 (not
the corpus schema). Opening an unrelated or unsupported database is rejected.
Use the connection only on the creating thread; a future API adapter must manage
its own connection lifetime. Search indexes/chunks/vectors do not exist yet;
their consistency and invalidation will be implemented with those components.

## Import crawler JSONL

Run from the repository root with Python 3.11+; create the database's parent
directory first. For the existing local snapshot:

```sh
python -B -m retrieval import-jsonl data/v6-500-20261128T215127Z-corpus.jsonl --database data/search.sqlite3
```

On success, stdout contains one JSON report and the exit code is 0:

```json
{"records_imported": 500, "total_pages": 500}
```

`records_imported` counts input records, including repeated IDs, not newly created
rows. Reimporting the same file updates existing pages without adding duplicates.
`total_pages` is the store's total after commit and can include earlier imports.
An invalid record rolls back this entire import; stderr gives `path:line: reason`,
with physical lines counted from 1. Expected import failures exit 1 without a
success report or traceback; invalid command arguments exit 2.

The Python API keeps ownership of the store with its caller:

```python
from retrieval import PageStore, import_jsonl

with PageStore("data/search.sqlite3") as store:
    count = import_jsonl(store, "data/corpus.jsonl")
```

The importer reads one physical line at a time as strict UTF-8, without loading
the whole corpus. Each line must contain one object. Blank lines, a UTF-8 BOM,
duplicate JSON keys (also in nested metadata), NaN/Infinity and invalid core
fields/fingerprints are rejected. LF and CRLF are accepted, as is a final record
without a newline. An empty file imports zero records and removes nothing.
Repeated page IDs use the store's last-record-wins policy; snapshot absence never
deletes a page. An unsuccessful first import may leave an initialized empty DB;
existing page changes still roll back. The CLI requires a persistent database
path and rejects a database that aliases its source, including hard links.

The import checks individual records and does not replace the handoff's
manifest/journal audit or certify content quality. Run the existing verifier
before ingestion when accepting a crawler handoff.

## Tests

No third-party Python packages, network or model download are needed:

```sh
python -B -m unittest discover -s retrieval/tests -v
```

The same tests run as `retrieval.fusion`, `retrieval.store` and `retrieval.ingest`
in the existing CTest suite and Windows, Linux and macOS workflows. Fusion tests cover arithmetic,
rank provenance, duplicate handling, deterministic ties, empty inputs and Top-K.
Store tests use temporary on-disk databases to check reopening, full replacement,
metadata preservation, idempotent deletion, invalid records, batch rollback after
validation/iteration/SQL errors and rejection of unrelated/future databases.
Import tests exercise malformed JSON/UTF-8, physical line diagnostics, full-file
rollback, empty/repeated imports, file alias protection and the actual CLI.
They do not measure semantic or hybrid search quality.

A local acceptance check also saved all 500 records from the existing
`v6-500-20261128T215127Z-corpus.jsonl`, closed/reopened the database and compared
every field of every record. Repeating the upsert still left exactly 500 pages,
and a second reopen preserved them. The input file was unchanged (SHA-256
`240dd2cfb46be2ea6746c703624b0caddbdbe7c6c5748febe646edee7a2c81fa`).
The initial check used a local reader calling `upsert_many`. The supported CLI
was then run twice against a fresh database with the same corpus: both reports
returned 500 input records and 500 stored pages, and every record matched after
closing/reopening the database on each run. The input hash remained unchanged.
Corpus data and test databases stay local.
