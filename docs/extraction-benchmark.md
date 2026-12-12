# Offline extraction benchmark

`hfs-extract-benchmark` measures the existing HTML-processing components without
HTTP requests. It is an optional developer tool; `HFS_BUILD_BENCHMARKS` defaults
to `OFF` and does not change `hfs-crawler` behavior or its output contract.

From the repository root, with the usual GCC runtime on `PATH`:

```powershell
cmake --preset release -DHFS_BUILD_BENCHMARKS=ON
cmake --build --preset release --target hfs-extract-benchmark --parallel 2
./build/release/crawler/benchmarks/hfs-extract-benchmark.exe crawler/benchmarks/fixtures/article.html 2000
```

On Linux/macOS, omit `.exe`; macOS configuration still needs the compiler,
OpenSSL and SDK overrides described in the README. A build with
`-DBUILD_TESTING=OFF` does not require Python or GoogleTest for this tool.
Turn the option off again during configuration to remove the optional target.

With both `BUILD_TESTING` and `HFS_BUILD_BENCHMARKS` enabled, CTest includes
`crawler.extraction_benchmark`: five Python scenarios verify exact input/text
hashes, deterministic result accounting, BOM handling, argument errors and bad
inputs. There are no timing thresholds. All three OS workflows enable this option,
so their suite contains 193 CTest entries; the default non-benchmark suite has 192.
Run the tool's smoke checks alone with:

```powershell
ctest --preset release -R '^crawler.extraction_benchmark$' --output-on-failure
```

The positional arguments are one local UTF-8 HTML file (at most 2 MiB) and an
optional iteration count from 1 to 100000, default 1000. Five warmup iterations
precede measurement. Each iteration constructs and destroys a new DOM; the tool
does not reuse a parsed document. Empty extracted text is an error. Language is
analyzed without applying English-only admission, so any nonempty accepted HTML
can exercise the components. No URL is fetched, including the fixed identity URL
`https://benchmark.invalid/page`.

Successful output is one JSON report on stdout. Invalid arguments exit with code
2; input/processing errors exit with code 1 and a diagnostic on stderr, without
a successful report. The input SHA-256 covers the exact in-memory file bytes;
`result` records text bytes/hash, link candidate count and serialized JSONL bytes.
The tool checks these result values against warmup on every measured iteration.
This detects drift in the recorded values; correctness remains covered by tests.

`elapsed_ms` sums complete processing calls, including object cleanup and timing
instrumentation. File reading, input fingerprinting, warmup, result comparisons
and final report construction/output are excluded. `stages_ms` contains summed
wall-clock milliseconds across measured iterations:

| Stage | Work |
| --- | --- |
| `validate` | HTTP content-type/encoding and full UTF-8 input validation |
| `parse` | BOM removal and creation of a Lexbor DOM |
| `extract` | Title and semantic main-text extraction |
| `links` | Candidate extraction and disposal, before URL resolution |
| `language` | Existing CLD2 wrapper, including text validation/counting |
| `identity` | URL normalization and URL/text SHA-256 |
| `jsonl` | Existing JSONL writer into a temporary in-memory stream |
| `destroy_dom` | Destruction of the Lexbor document |

Divide stage totals by `iterations` for the mean per iteration. Their sum is
slightly below the overall duration because setup/cleanup between stages is
included only in the overall timer. `iterations_per_second` and
`input_mib_per_second` describe repeated processing of the same resident input.
They are not website crawl rates. This harness excludes sockets, TLS, robots,
host delays, retries, frontier URL admission, deduplication and disk writes.

`peak_process_memory_bytes` is the process high-water mark observed after the
measured loop, including libraries, the input, setup and warmup. It is not the
per-page allocation count, a heap profile or a leak detector. Windows reports
[`PeakWorkingSetSize`](https://learn.microsoft.com/en-us/windows/win32/api/psapi/ns-psapi-process_memory_counters)
and `memory_metric: peak_working_set`. Linux/macOS report `peak_rss` from
`getrusage(RUSAGE_SELF)`, converting Linux KiB to bytes and retaining Darwin's
byte count. See the [Linux manual](https://man7.org/linux/man-pages/man2/getrusage.2.html)
and [Darwin implementation](https://github.com/apple-oss-distributions/xnu/blob/main/bsd/kern/kern_resource.c).
Other platforms report `null`/`unavailable`. Compare memory on the same OS with
the same build/input/iteration count; these OS metrics are not interchangeable.

## First local baseline, 2026-12-11

Windows x64, Intel Core i7-7820HQ, GCC 15.2.0, CMake 4.2.1, Release, extractor
`semantic-text-v6`. The committed fixture is synthetic library prose, not a
representative web corpus. The larger cases repeat only its `<main>` contents,
retaining one document shell, navigation and footer. This Python snippet creates
the same workloads under ignored `build/` when run from the repository root:

```python
from pathlib import Path
raw = Path("crawler/benchmarks/fixtures/article.html").read_bytes()
prefix, opening, rest = raw.partition(b"<main>")
content, closing, suffix = rest.partition(b"</main>")
output = Path("build/extraction-baseline")
output.mkdir(parents=True, exist_ok=True)
for scale in (1, 64, 512):
    (output / f"article-{scale}.html").write_bytes(
        prefix + opening + content * scale + closing + suffix)
```

Each case ran in three separate processes, serially, after builds/tests ended.
The time column is the median mean-per-iteration; memory is the range of three
process peaks. Counts were 2000/200/30 iterations for scales 1/64/512.

| Scale | Input bytes | Text bytes | Time per iteration, ms | Peak memory, MiB |
| --- | ---: | ---: | ---: | ---: |
| 1 | 1280 | 658 | 0.209 | 5.64–5.66 |
| 64 | 57539 | 42175 | 3.762 | 6.03–6.04 |
| 512 | 457603 | 337407 | 28.747 | 11.08–11.10 |

The scale-512 median language stage was 12.817 ms per iteration, about 45% of
the overall time; DOM parsing was 4.672 ms and extraction 3.262 ms. This identifies
language analysis as a useful next profiling target on this workload. It does
not establish a bottleneck on arbitrary pages or justify relaxing language checks.

LF input SHA-256 values (without the `sha256:` prefix) for the recorded workloads:

| Scale | Input SHA-256 |
| --- | --- |
| 1 | `baa9dfb14bd912139a5719c60f55e471d86a809efb8524c9e1b3b81ea82d35c8` |
| 64 | `67ec5e648a132ae0a54037d0e72c5907fab413c02ae7d139606b8659449e606b` |
| 512 | `027b690c618f52a2c0183815de5d5551cda6cbe9d71fb3419a4811ab89e3d13b` |

Checkout line-ending conversion changes input bytes/hashes. For an A/B comparison,
keep exactly the same files and confirm matching input hashes, iteration counts,
compiler/build type and hardware. Repeat processes and compare medians, rather
than treating one short run or a shared CI runner's timing as a performance gate.
No optimization has been applied in this baseline step.
The subsequent [bounded language-counting change](language-performance.md) records
its own correctness checks and controlled comparison against that baseline.
