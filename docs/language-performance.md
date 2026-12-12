# Bounded scalar counting before language detection

Language admission still uses `cld2-compact-v1`, the same pinned compact model,
200-scalar minimum, 2 MiB cap and checked detection API. The optimization changes
the work needed to establish the minimum, without changing classification rules.

Previously Lexbor decoded and counted every Unicode scalar before calling CLD2.
For eligible inputs, CLD2 then scanned the complete UTF-8 buffer again. The wrapper
now counts at most 200 scalars with Lexbor. Shorter inputs are fully decoded and
retain the original `too_short` versus `invalid_text` behavior. Longer inputs go
to the existing `ExtDetectLanguageSummaryCheckUTF8`, with the original buffer
and byte length. Its [pinned implementation](https://github.com/CLD2Owners/cld2/blob/b56fa78a2fe44ac2851bae5bf4f4693a0644da7b/internal/compact_lang_det.cc#L317)
calls `SpanInterchangeValid` before detection; a rejected suffix still produces
`invalid_text` through the wrapper's existing `valid_prefix` check.

A separate full-buffer NUL search preserves rejection even after the counted
prefix. The byte cap is checked before either scan. A short valid Unicode input
containing a CLD2-restricted interchange scalar still returns `too_short` before
the detector is called. No text is sampled, truncated or repaired.

Nine wrapper tests include mixed ASCII/2/3/4-byte threshold boundaries, corruption
after long ASCII runs and Unicode transitions, and short/eligible interchange
restrictions. The full suite has 193 CTest entries with the optional benchmark,
or 192 without it. A separate local comparison linked the baseline wrapper from
`a4c6c792f6d0507f02ec968f38106718e2335385` and the optimized wrapper against the
same libraries: status, language code and percentage matched on all 6192 cases.
These included all 500 texts in the frozen v6 corpus, every single-byte insertion
at three positions in English prose, multilingual boundaries and seeded random
bytes. These are regression checks, not a language-accuracy evaluation. The
corpus and temporary comparison programs remain under ignored local directories.

## Local measurements, 2026-12-11

Windows x64, i7-7820HQ, GCC 15.2.0, Release; inputs are the unchanged synthetic
workloads from [the extraction benchmark](extraction-benchmark.md). An initial
component probe put the full Lexbor count around 1.3 ms for the 337407-byte text;
the checked detector took most of the language stage's time.

Separate-executable timings fluctuated substantially, including slower results
on the tiny input. For a more controlled comparison, a private build of the
existing benchmark linked both wrappers into one executable. A process-local
switch selected the wrapper; both paths used the same detection code and tables,
DOM, JSONL writer and instrumentation. Each process was pinned to the same
logical CPU, with seven pairs in alternating before/after order. Only those
temporary measurement processes had their CPU affinity changed.

The table gives medians of the mean language-stage time per iteration; five
warmup iterations precede each process's measured loop:

| Input bytes | Iterations per process | Baseline language, ms | Optimized language, ms |
| ---: | ---: | ---: | ---: |
| 1280 | 5000 | 0.043420 | 0.039664 |
| 57539 | 300 | 1.844831 | 1.613004 |
| 457603 | 50 | 14.392662 | 13.359468 |

The largest case reduced this stage by about 7%. Its median paired reduction in
overall processing time was about 3%; four of seven pairs improved, so this is
a local observation rather than a universal speedup claim. All pairs retained
identical input hashes and reported result values. The separate 6192-case check
compared full language metadata, which the benchmark's result fingerprint does
not include. Network delays, host scheduling and disk output remain outside this
harness. There is no CI timing threshold; CI checks correctness on all three OSes.
