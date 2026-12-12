# Indexing and hybrid retrieval

## Scope and current state

The additional assignment covers durable page storage, add/update/delete,
keyword and semantic search, ranking fusion and a Top-K page result. The crawler
already produces the [schema 1 JSONL input](indexer-handoff.md). Its C++20 code
remains the producer; the new `retrieval` package uses Python 3.11+ to simplify
embedding model support and a later FastAPI adapter.

**Implemented:** page-level reciprocal rank fusion (RRF), its immutable result
type, transactional SQLite page storage, JSONL import, BM25 keyword search and
offline tests. The optional [E5 CPU encoder](e5-encoder.md) now computes embeddings;
[transactional vector storage](vector-storage.md) is available. The complete
hybrid query-to-pages engine is pending.

Token-aware source-preserving chunking is also implemented. See the
[E5 model choice, chunk contract and validation limits](semantic-chunking.md).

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
`encode_document` interfaces. E5-small-v2 is the chosen English baseline at a
pinned revision, with verified local weights and a working CPU adapter. Full-corpus
embedding cost and retrieval relevance remain to be measured.

The planned flow is:

```mermaid
flowchart LR
    J[Crawler JSONL import: implemented] --> D[(SQLite pages: implemented)]
    D --> B[FTS5 / BM25: implemented]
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
3. **Done:** FTS5 synchronization, safe user-query handling, BM25 and page excerpts.
4. **Encoder/chunking done:** real E5 CPU vectors, token-aware source spans and
   a configuration fingerprint and transactional chunk/vector persistence.
   Body-only embeddings remain valid only for unchanged exact input/config.
5. **Semantic retrieval done:** exact cosine, maximum chunk score per page and
   hydrated semantic Top-K. Next: corpus indexing/RRF orchestration. Updates remove
   stale chunks/vectors; deletion removes all page representations.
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

The database has a separate application ID and storage schema version 3 (not
the corpus schema). Existing owned version-1/2 databases are upgraded atomically
on opening, including FTS backfill for version 1. Failed
migrations roll back. Opening an unrelated or unsupported database is rejected.
Use the connection only on the creating thread; a future API adapter must manage
its own connection lifetime. FTS triggers keep the keyword index in the same
transaction as page writes. Body changes invalidate embeddings in that same transaction.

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

## BM25 keyword search

After import, search an existing database:

```sh
python -B -m retrieval search-keyword "sqlite transaction" --database data/search.sqlite3 --top-k 5
```

The command returns `{"mode": "keyword", "results": [...]}`. Each result contains
`page_id`, `url`, `title`, `excerpt` and `score`. The Python API is
`store.search_keyword(query, top_k=10)`, returning immutable `KeywordPage` objects
in best-first order. Pass their IDs to RRF when the semantic retriever is ready.
This command is keyword search only; it does not claim semantic or hybrid search.

Query behavior:

- Normalize the query to NFC and split into Unicode words, treating punctuation
  and underscores as separators. Repeated exact words receive one query entry.
  Documents matching any word are candidates (OR); no phrase/boolean syntax is exposed.
- Quote each term for FTS and bind the final expression as an SQL parameter.
  `OR`, `NOT`, `NEAR` and field names in user input are ordinary search words.
- Index title/body with `unicode61 remove_diacritics 2`; matching ignores case and
  Latin accents. No stemming, synonyms or typo correction are implemented.
  Punctuation-heavy names such as C++ are reduced to word tokens.
- Require a string of at most 4096 characters and 64 distinct query words.
  Empty/punctuation-only queries return no results. `top_k` must be an integer
  from 0 to 1000; fewer than K matches are returned without padding.

The baseline BM25 weights are 2 for title and 1 for body; they need relevance
evaluation rather than assuming these are optimal. SQLite's lower-is-better
BM25 value is negated for the returned higher-is-better `score`. Score ties use
ascending exact `page_id`. The score is not a probability or an authorship score.
[SQLite's FTS5 documentation](https://www.sqlite.org/fts5.html) describes its BM25
and external-content trigger requirements.

Excerpts come from the body around matching words, approximately 32 tokens, with
ellipsis and no inserted HTML markup. A title-only match uses a body excerpt.
Treat excerpts as plain text in the eventual UI.

FTS5 is required in the Python interpreter's SQLite build. The external-content
index stores postings against an internal integer page key; title/body remain
in `pages` without an additional full-text copy. This internal key is stable
across `VACUUM`; it does not replace the crawler's public string `page_id`.
Insert/update/delete triggers maintain the index transactionally. Metadata-only
changes do not rebuild postings, and failed imports restore both pages and index.
Upgrading a v1 database creates/backfills FTS; current storage schema 3 also
adds semantic profile/chunk tables.
Use the application API for writes; modifying internal keys or disabling triggers
outside it can invalidate the index. Search CLI refuses a missing database path
instead of creating an empty store by mistake. Opening an old store may migrate it.

## Tests

No third-party Python packages, network or model download are needed. Python's
SQLite library must include FTS5:

```sh
python -B -m unittest discover -s retrieval/tests -v
```

The same tests run as `retrieval.fusion`, `retrieval.store`, `retrieval.ingest` and
`retrieval.keyword` in the existing CTest suite and Windows, Linux and macOS
workflows. Fusion tests cover arithmetic,
rank provenance, duplicate handling, deterministic ties, empty inputs and Top-K.
Store tests use temporary on-disk databases to check reopening, full replacement,
metadata preservation, idempotent deletion, invalid records, batch rollback after
validation/iteration/SQL errors and rejection of unrelated/future databases.
Import tests exercise malformed JSON/UTF-8, physical line diagnostics, full-file
rollback, empty/repeated imports, file alias protection and the actual CLI.
Keyword tests check BM25 ordering, title weighting, excerpts, literal queries,
limits, stale-match removal, atomic import rollback, migration/backfill, failed
migration rollback, `VACUUM` stability and the search CLI.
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

The BM25 acceptance check created a version-1 database using the previous store
implementation, saved all 500 real corpus records and upgraded it with the new
code. Every record still matched exactly, and FTS5's external-content integrity
check passed. The CLI returned three distinct, score-ordered results for each of
`python dictionary`, `sqlite transaction` and `postgresql index`; the source hash
above stayed unchanged. These are functional checks, not a relevance benchmark.
In particular, `python dictionary` placed unrelated GNU/RFC pages first. This
baseline has no measured Recall/MRR/nDCG, and the sample exposes a real quality
gap to investigate with corpus coverage and query labels before tuning or claiming
that semantic fusion improves it.
