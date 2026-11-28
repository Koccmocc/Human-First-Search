# Control-label filtering: semantic-text-v6

The v5 SQLite documentation snapshot still included "Search Documentation Search
Changelog" inside its selected content. These strings came from a form's select
options, rather than article prose.

## Bounded rule

Semantic text extraction now omits entire HTML `button` and `select` subtrees.
The shared filter applies to all selection branches, candidate emptiness checks,
heading scans and the heading/title-container byte gates. Control labels cannot
make an otherwise empty main region or short heading region qualify.

An omitted control contributes pending whitespace, so `Before<button>Copy</button>after`
becomes `Before after`. Existing newlines take precedence, and leading/trailing
controls produce no extra whitespace. Forms and their normal text remain;
textarea contents remain because they can contain code examples. No site, class,
ID, action URL, CSS or language-specific label rule is involved.

Basic `body_text()` keeps its previous output, including control labels. Link
discovery still visits the whole document, including links inside omitted
buttons. Title extraction and URL normalization are unchanged.

This is a corpus-selection heuristic, not a browser visibility or accessibility
implementation. Some button/option labels can carry useful information, and
dropping them is an explicit tradeoff. Text inside other controls or unmarked
menus can remain. The rule does not establish article completeness or quality.

## Controlled comparison

Both v5 and v6 processed the identical bytes of all 21 locally saved HTML files
from the [previous review](title-container-fallback.md). Original HTML SHA-256
values were checked, and the fresh v5 results matched the earlier v5 outputs.
Six texts changed, fifteen were unchanged, and every source label stayed the same.

| Page | v5 text bytes | v6 text bytes |
| --- | ---: | ---: |
| SQLite `/index.html` | 1629 | 1591 |
| SQLite `/docs.html` | 16610 | 16572 |
| SQLite `/copyright.html` | 4246 | 4208 |
| SQLite `/support.html` | 1977 | 1939 |
| SQLite `/mostdeployed.html` | 2436 | 2398 |
| PostgreSQL `/` | 5380 | 5168 |

Each changed SQLite text lost the same 38-byte search-option line and its
separator. PostgreSQL lost 212 bytes of button labels and their separators,
including "Learn More", "Subscribe" and "Submit a Bug". The retained prose and
section headings were inspected. These are observations on these snapshots,
not a general extraction-accuracy measurement. Raw snapshots, extracted texts
and the comparison remain under ignored `build/controls-review-v6/` and
`build/body-review-v4/`; no HTTP recrawl was performed.

## Export and compatibility

New exports use `extractor_version: "semantic-text-v6"`. Corpus schema 1, field
types, source labels and URL-based page IDs are unchanged. Text/hash values can
change for the same URL, and language admission or deduplication can consequently
change. Preserve processing provenance and use the usual content-update path.
The saved 500-page handoff remains its original v4 snapshot.

GoogleTest cases cover main/article/body filtering, retention of form prose and
textarea contents, unchanged body/link APIs, inline word boundaries, empty main
fallback and heading gates. A loopback CLI case checks exported text/hash/version,
link discovery inside a skipped button and verification of the saved manifest.
All 183 CTest entries passed in Debug and Release on MinGW GCC 15.2.0. The saved
500-page/six-host v4 run also passed the current verifier with minimums enabled.
