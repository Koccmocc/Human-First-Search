# Reusing language metadata for admitted text

Each `crawl()` call now maps an admitted text SHA-256 to its owning
`LanguageResult`, extending the existing fingerprint index. A later valid HTML
page with the same extracted-text fingerprint reuses that classification.
The first representative is still exported once; duplicates still supply links
and count against the target budget. Page IDs, text hashes, language rules,
corpus/journal schemas and processing-version tags are unchanged.

Language policy is applied to either the fresh or reused result before deciding
whether the page is a text duplicate. In English-only mode, German or unknown
text remains a language rejection on every occurrence. In any-language mode,
admitted non-English/unknown text can be deduplicated and retain its exact
status, optional code and percentage in the journal. Only admitted fingerprints
enter the index; export exclusions and empty text bypass it entirely.

The map is local to one session and stores no page text or DOM. Entry count is
bounded by the admitted-page budget, as before. It adds one `LanguageResult`
per entry: 56 bytes of value payload on the measured Windows build, excluding
container/alignment overhead. Metadata is copied into events and page records,
so consumers can retain or modify their own copies independently.

Identity calculation is lazy. An empty index cannot yield a hit, so text rejected
before the first admission does not incur hashing for a cache search. Once the
index is nonempty, lookup requires a text fingerprint before classification,
including for text that is subsequently rejected. The identity is computed at
most once per target and reused if that target is admitted. This trades extra
hashing on some misses for avoiding the more expensive language analysis on hits.

## Verification and local measurements, 2026-12-11

The crawl suite now has 38 GoogleTest scenarios inside the existing grouped
CTest entry. New checks cover owning metadata on English duplicates, unknown
results and session reset, repeated German rejection/admission, and export
exclusions after an existing admission. The whole benchmark-enabled suite remains
187 CTest entries because these cases belong to the existing crawl group.

A temporary comparison program linked the baseline `crawl.cpp` from
`3688ffa18330a8558a2e482942fc3f995226e6fa` and this implementation against the
same libraries. A counting wrapper called the real `detect_language()`; no mock
classifier or public test hook was added. Both versions performed real HTTP
requests to an ephemeral loopback server and serialized pages/events in memory.
Fixed fetch timestamps and scheduling clocks allowed byte-for-byte comparison of
the exported JSONL and journal, plus all summary/admission counters.

Windows x64, i7-7820HQ, GCC 15.2.0, Release; seven before/after pairs alternated
execution order. Every scenario processed 40 distinct URLs, with zero host delay
and depth zero. Long bodies repeated synthetic English/German prose 1000 times.
All 49 paired scenario comparisons retained identical exports, journals and
counters. Times below are medians, in milliseconds:

| Workload | Detector calls before → after | Time before → after, ms |
| --- | ---: | ---: |
| Same English text, 39 duplicates | 40 → 1 | 716.874 → 375.556 |
| Forty unique English texts | 40 → 40 | 749.355 → 761.168 |
| Only German rejections, index empty | 40 → 40 | 681.859 → 686.767 |
| One English admission, then German rejections | 40 → 40 | 662.735 → 710.862 |
| Same short text, any-language mode | 40 → 1 | 114.435 → 97.081 |
| Export-excluded pages | 0 → 0 | 178.030 → 178.447 |
| Empty extracted text | 0 → 0 | 107.541 → 69.613 |

Counts refer to wrapper calls; short text does not invoke CLD2 itself. The repeat
workload shows about 48% lower local elapsed time. The mixed rejection case was
about 7% slower, illustrating lookup hashing with an already populated index.
Loopback scheduling and startup add noise, as the empty-text control also shows.
This is a duplicate-heavy synthetic demonstration, not a live HTTPS throughput
claim or a guarantee for unique/rejection-heavy corpora. Public-site delays,
server behavior and TLS are outside this comparison. Raw comparison programs and
outputs remain under ignored `build/crawl-perf/`; no corpus was recrawled.
