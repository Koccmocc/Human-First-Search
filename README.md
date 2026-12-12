# Human-first Search

Local university proof of concept. The C++ crawler supports bounded traversal
from explicit seeds and allowed hosts, with robots.txt, request delays and UTF-8
HTML validation. The CLI prints discovered page URLs and session statistics,
and can export draft JSONL records with semantic content selection and session
text deduplication. Reliable English detection is required by default. Initial
real-site pilots cover five hosts; broader corpus quality review remains necessary.
Development is independent of the team's Python/API/UI.

The new Python indexing/retrieval component provides RRF ranking fusion and
transactional SQLite page storage with add/update/delete and JSONL import.
Its BM25 keyword search returns Top-K pages and stays synchronized with page
updates/deletions. See [the retrieval design and next steps](docs/hybrid-retrieval.md)
for usage, current limits and the planned semantic search pipeline.

The semantic component provides token-aware source-preserving
[text chunking](docs/semantic-chunking.md) and an optional
[E5 CPU encoder](docs/e5-encoder.md) with verified model artifacts. Vector
storage and exact cosine page search are [available](docs/vector-storage.md).
Corpus indexing and hybrid orchestration are the next steps.

For indexer development, start with [the handoff guide](docs/indexer-handoff.md):
input fields, stable IDs, updates/chunks and verification of the local development
snapshot. The export contract is schema 1; current extraction is `semantic-text-v6`.

The [current v6 corpus report](docs/v6-corpus-2026-11-28.md) records a verified
500-page snapshot across six hosts, its provenance and sampled quality limits.

A short Ukrainian presentation of the crawler is available as
[PDF](docs/presentation/crawler-short.pdf) and editable
[PowerPoint](docs/presentation/crawler-short.pptx), with
[speaker notes](docs/presentation/speaker-notes.md) for a 3–4 minute talk.

## Build and run

Run these commands from the repository root (`Search-Engine`):

```powershell
cmake --preset debug
cmake --build --preset debug
ctest --preset debug
./build/debug/crawler/hfs-crawler.exe --help
./build/debug/crawler/hfs-crawler.exe --version
```

Release uses the same sequence with the `release` preset. On Linux the executable
has no `.exe` suffix. CTest runs the executable for you on either platform.

Requirements: CMake 3.30+, Ninja, and GCC with C++20 support.
The initial environment uses MinGW-w64 GCC 15.2.0,
CMake 4.2.1 and Ninja 1.13.2. These tools must be on `PATH`; on Windows the GCC
`bin` directory must also remain on `PATH` when running executables so their
runtime DLLs can be found. Do not mix different MinGW installations.

Presets select `g++` from `PATH`, without machine-specific absolute paths.
All project targets use standard C++20 without GNU language extensions.
Git and network access are needed on first configuration to download the pinned
Lexbor HTML parser. It is built from C with `gcc`; the crawler uses `g++`.
See [the parser decision](docs/html-parser.md) for the version, license and offline override.
With `BUILD_TESTING=ON` (the preset default), configuration also downloads the
pinned GoogleTest 1.18.0 source. It is not needed by the application itself.
Python 3.11+ with SQLite FTS5 is required for tests: its standard library hosts the
loopback HTTP fixture and tests the retrieval component.
Configuration also downloads the pinned libcurl source described below.
The robots.txt parser and its Abseil dependency are also fetched at pinned revisions.
JSONL export additionally uses the pinned nlohmann/json header library.

### Windows continuous integration

[Crawler Windows](.github/workflows/crawler-windows.yml) builds and tests the
Debug and Release presets separately on `windows-2025` x64. The pinned
[MSYS2 setup action](https://github.com/msys2/setup-msys2) installs GCC, native
Windows CMake, Ninja and Python from the UCRT64 environment, together with Git
for FetchContent. A minimal inherited `PATH` keeps unrelated compiler/runtime
installations out of the job. The setup checks that Python uses `win32` paths.

These are native Windows builds: curl selects Schannel and SHA-256 selects
Windows CNG (`bcrypt`). MSYS2 supplies the build shell and toolchain; it does not
change the crawler's Windows code paths. The current MSYS2 packages are updated
on each job; actual tool versions are printed in the log rather than assumed.

The workflow runs on pushes and pull requests targeting `main` or `crawler`,
and supports `workflow_dispatch`. Jobs use a fresh checkout, no package/build
cache and no FetchContent source overrides. CTest uses loopback HTTP fixtures,
without a public crawl or a local corpus. JUnit, CTest and CMake configuration
logs are saved for seven days when present, including after a failure.

See **Actions → Crawler Windows** for the result of a specific commit.
Verification of `2dfca75c488a74dca4d41ac31d0989259ae7c0e0` passed all
183 CTest entries in both Debug and Release in
[the original repository](https://github.com/Koccmocc/Human-First-Search/actions/runs/48792540429)
and [the team repository](https://github.com/Grompesto/human-first-search/actions/runs/48792550846).
Those fresh jobs used MSYS2 GCC 16.2.0, CMake 4.5.1, Ninja 1.13.2 and native
Python 3.14.10. Downloaded artifacts from all four jobs contain the complete
183-test JUnit report without failures/skips, CTest logs and CMake configuration
logs. Pinned Abseil/CLD2 sources still emit third-party compiler warnings.
This verifies the recorded Windows x64/UCRT64 configuration; MSVC and Windows
ARM64 are outside this job's scope.

### Linux continuous integration

[Crawler Linux](.github/workflows/crawler-linux.yml) runs on pushes and pull
requests targeting `main` or `crawler`. It builds the existing Debug and Release
presets separately on Ubuntu 24.04 with GCC 14, Ninja and OpenSSL development
headers, then runs the full CTest suite. Python's loopback fixtures provide HTTP
responses; the tests do not crawl public sites or require a local corpus.

Every job starts from a fresh checkout and downloads the pinned FetchContent
revisions. There is no dependency/build cache or machine-specific source override.
The runner's CMake must meet the project's 3.30 minimum; the toolchain step prints
the actual versions. Compiler overrides select `gcc-14`/`g++-14` explicitly.

Open the repository's **Actions → Crawler Linux** page for the result of a
specific commit. Each job saves JUnit results, CTest logs and CMake configuration
logs as a seven-day artifact when those files exist, including after a failure.
The workflow also declares `workflow_dispatch` for manual runs where GitHub
exposes it; that requires the workflow to exist on the repository's default branch.
GitHub actions are pinned to full commit SHAs and the token has read-only contents
permission. A configured workflow alone is not evidence that a Linux run passed.

Initial verification of `c33aa1fb94e8c0157854d9ecf41354cb972e4b52` passed all
183 CTest entries in both Debug and Release in
[the original repository](https://github.com/Koccmocc/Human-First-Search/actions/runs/48784788203)
and [the team repository](https://github.com/Grompesto/human-first-search/actions/runs/48784792662).
Those fresh jobs used GCC 14.2.0, CMake 3.31.6 and OpenSSL 3.0.13, including the
non-Windows SHA-256 implementation and automatic dependency downloads. This
verifies Ubuntu 24.04 x64 builds/tests. See the following section for the separate
macOS verification; other unlisted toolchains remain unverified.

### macOS continuous integration

[Crawler macOS](.github/workflows/crawler-macos.yml) builds and tests the same
Debug and Release presets on the `macos-15` hosted runner. It installs Homebrew
`gcc@15`, `ninja` and `openssl@3`, then explicitly selects the versioned GNU
compiler paths. The system `gcc`/`g++` aliases are not the requested GNU toolchain.

Configuration receives `OPENSSL_ROOT_DIR` from `brew --prefix openssl@3` and
`CMAKE_OSX_SYSROOT` from `xcrun --sdk macosx --show-sdk-path`. This avoids hard-coded
Intel/Apple Silicon Homebrew prefixes and makes the SDK choice visible in logs.
The job prints macOS/CPU and tool versions. The current standard `macos-15`
runner uses Apple Silicon; this job does not verify Intel or cross-compilation.

Triggers, read-only checkout, pinned action revisions, fresh dependency retrieval,
loopback tests and seven-day diagnostic artifacts match the Linux workflow.
See **Actions → Crawler macOS** for the result of a specific commit.

The first successful [macOS run](https://github.com/Grompesto/human-first-search/actions/runs/48790328473)
for `5bf97eb8a6b1c48910a415cd588f61f689bf0805` passed all 183 CTest entries
in both Debug and Release on macOS 15 arm64 with GCC 15.3.0 and CMake 4.5.1.
The runner images used OpenSSL 3.5.9/3.5.10 and Python 3.15.2. The earlier run
caught a test that canonicalized temporary paths through `/var` symlinks, contrary
to the manifest's lexical-path contract. The expectation now preserves symlinks;
exact file sizes and SHA-256 comparisons remain enforced. No C++ behavior changed.
This verifies the recorded native GNU/Apple Silicon configuration, not Intel,
Clang or cross-compilation. Run status in each repository remains independent.

For a local Mac with Homebrew and Xcode Command Line Tools installed:

```bash
brew install cmake ninja gcc@15 openssl@3 python
cmake --preset debug \
  -DCMAKE_C_COMPILER="$(brew --prefix gcc@15)/bin/gcc-15" \
  -DCMAKE_CXX_COMPILER="$(brew --prefix gcc@15)/bin/g++-15" \
  -DOPENSSL_ROOT_DIR="$(brew --prefix openssl@3)" \
  -DCMAKE_OSX_SYSROOT="$(xcrun --sdk macosx --show-sdk-path)"
cmake --build --preset debug --parallel 2
ctest --preset debug --parallel 2
```

Use the same compiler/OpenSSL/SDK overrides when configuring `release`.

### Offline performance measurements

The optional [extraction benchmark](docs/extraction-benchmark.md) measures HTML
validation, DOM parsing, text/links, language detection, hashing and in-memory
JSONL serialization, with a process peak-memory reading. It runs without a
network or corpus and is disabled by default. The guide includes build commands,
metric limits and a first local baseline on three synthetic input sizes.

## Run a bounded crawl

Example of a small live crawl, subject to the site's robots rules:

```powershell
./build/debug/crawler/hfs-crawler.exe crawl --seed https://example.org/ --allow-host example.org --max-pages 5 --max-targets 20 --max-depth 1
```

Without `--config`, `--seed URL` and `--allow-host HOST` are both required and repeatable. Seeds must
be absolute HTTP(S) URLs without credentials. Hosts contain no scheme, path or
port; bracketed IPv6 is accepted. Host names and seeds are canonicalized using
the existing URL module. Repeated host names are collapsed. Subdomains require
their own explicit allowance. Every seed is checked against the complete host
list before crawling, regardless of argument order. An out-of-scope seed rejects
the entire command before any request occurs.

| Option | Default | Meaning |
| --- | --- | --- |
| `--max-pages N` | 1000 | Maximum delivered HTML records with distinct text fingerprints |
| `--max-targets N` | 5000 | Maximum popped queue entries, including failures |
| `--max-duration-ms N` | 1800000 | Elapsed-time budget before starting another queue target |
| `--max-depth N` | 3 | Maximum link depth; seeds have depth zero |
| `--max-pending N` | 1000 | Pending queue capacity |
| `--max-pending-per-host N` | disabled | Optional positive pending cap per canonical host across all depths |
| `--max-urls N` | 5000 | Total admitted unique URL budget |
| `--delay-ms N` | 1000 | Per-host interval, shared by robots and page requests |
| `--language en\|any` | en | Admit detected English; any enables diagnostic exports of all nonempty text |

Pass options and values as separate arguments (`--max-pages 5`). Numbers must
be unsigned decimal integers in range. Only depth and delay may be zero; use
zero delay for local fixtures. Repeated numeric options, unknown arguments,
missing values and malformed inputs are errors. The CLI retains the library's
default HTTP/robots options and redirect limit of five; those are not CLI flags
yet. `--help`, `-h`, `--version`, and `crawl --help` are also available. No arguments
display help.

Stdout contains one final URL per delivered HTML page. With `--output PATH`, the
same callback also writes each page as a JSONL record. The parent directory must
exist; destinations already present at the preflight check are rejected. Stderr
contains a single session summary such as:

```text
crawl: stop=queue_empty pages=3 targets=4 fetch_failures=1 skipped_responses=0 empty_texts=0 duplicate_pages=0 duplicate_texts=0 non_english_pages=0 unknown_language_pages=0 rejected_seeds=0 pending_urls=0 admission_added=4 admission_duplicate=2 admission_invalid_url=0 admission_out_of_scope=1 admission_depth_limit=0 admission_queue_full=0 admission_url_limit=0 admission_host_queue_full=0
```

Exit `0` means the session completed normally, including a configured limit or
zero delivered pages. Inspect the summary for failures and skipped responses;
exit `0` does not promise that a desired corpus size was reached. Invalid arguments
exit `2` before crawling. Fatal runtime or output errors exit `1`; pages printed
before such an error remain partial output. Help/version use stdout and argument
or runtime diagnostics use stderr.

Argument unit tests cover canonicalization, ownership, numeric boundaries and
invalid inputs. `crawler.cli_crawl` uses the real executable against the local
fixture to verify discovery, limits, validation before requests and failed-page
statistics. It needs no internet.

The CLI summary and run manifest also expose `admission_*` counters for
completed seed/link offers: added, duplicate, invalid URL, out of scope, depth
limit, queue full, total URL limit and the optional host cap. Repeated rejected offers count separately;
they do not count unique lost pages. See [frontier admission](docs/frontier-admission.md)
for check priority and accounting rules. These counters explain queue pressure
without changing the crawl policy.

`--max-pending-per-host` bounds one host's backlog while global space is still
available for others. It is disabled unless supplied. The
[host-cap contract](docs/pending-host-cap.md) explains cross-depth accounting and
the capacity tradeoff; `config/pilot-100-host-cap.json` enables 200 per host in
the existing 100-page diagnostic scope.

## Run from a saved configuration

`config/pilot.json` stores the first live pilot's ordered seeds, allowed hosts and
limits. Choose new output files to repeat those parameters:

```powershell
./build/release/crawler/hfs-crawler.exe crawl --config config/pilot.json --output data/config-pilot-corpus.jsonl --log data/config-pilot-log.jsonl --manifest data/config-pilot-run.json
```

Create the output directory first. With `--config`, only `--output`, `--log` and `--manifest`
may be added; direct seed, host and limit options cannot be mixed with it. File
parameters use the same URL/scope/numeric validation as direct CLI mode. Unknown
or duplicate keys, wrong types and files over 64 KiB are rejected before output
creation or requests. Config errors exit 2. The source file is read-only.

The [configuration contract](docs/crawl-config.md) lists supported keys and
defaults. Saved settings are the first step toward reproducible runs; they do
not replace a content snapshot.

`--manifest PATH` records effective settings (including defaults), processing and
dependency versions, timing and the complete session summary. After closing
corpus and journal files, the CLI hashes their exact bytes in 64 KiB chunks and
stores byte counts and SHA-256 fingerprints. Existing manifest destinations are
rejected before HTTP. Read the manifest after exit `0`; fatal errors can leave
empty/partial outputs. See the [manifest contract](docs/run-manifest.md) for
fields, replaying its configuration and remaining reproducibility limits.

Verify saved results independently with the Python standard library:

```powershell
python tools/verify_run.py data/config-pilot-run.json
python tools/verify_run.py data/config-pilot-run.json --check-pages
```

The read-only tool checks artifact SHA-256/byte counts, JSONL framing and schema
versions, record totals and journal outcome counts against the manifest. A
changed or incomplete result exits 1. Use `--corpus PATH` and `--log PATH` when
files have moved. This verifies integrity and accounting; content quality still
needs a separate review. Details are in the manifest contract above.

`--check-pages` additionally recomputes every URL/text SHA-256, rejects duplicate
IDs or texts, checks page/request-chain hosts against the saved allowlist, and
checks processing versions, depth, status, source and language-policy metadata.
Its JSON report adds counts by host and text source. It needs a saved corpus
and the manifest's configuration/processing metadata; it does not rerun the
language model or assess extraction quality.

Require a minimum corpus size/coverage when accepting a snapshot:

```powershell
python tools/verify_run.py data/pilot-500-20261116T181730Z-run.json --min-pages 500 --min-hosts 5
```

Both options take positive integers and automatically enable page audit. Counts
come from verified corpus records, including only hosts that delivered pages.
A normal completed run below either minimum exits 1. Without these options,
smaller valid snapshots remain accepted. See the [acceptance rules](docs/run-manifest.md#minimum-corpus-requirements).

Create a portable indexer archive from a completed run with saved corpus and journal:

```powershell
python tools/package_run.py data/indexer-v4-20261116T164822Z-run.json --output data/indexer-handoff.zip --source-commit b2a706069df65a4d91d5de6219d59ffd3c716053
```

This example uses the local v4 pilot; select the producing commit for your actual
snapshot. The tool audits copied artifacts, includes a standalone verifier and
public docs, and refuses existing destinations. It performs no HTTP requests.
See the [handoff guide](docs/indexer-handoff.md#create-a-handoff-archive) for path
overrides, contents and the limits of caller-declared source provenance.

For a wider diagnostic sample, use `--config config/pilot-five-hosts.json` with
fresh output paths. The [five-host pilot report](docs/five-host-pilot-2026-11-13.md)
records the initial 20-page sample, a redirect duplicate, a German language
rejection and body-fallback noise on SQLite/PostgreSQL. The later
[host scheduling review](docs/frontier-scheduling.md) records the improved
5/3/5/4/3 distribution under the same config. These remain diagnostic samples;
the original two-host `config/pilot.json` stays available.

`config/pilot-100-pages.json` provides the next diagnostic step: 100 pages on the
same five hosts, with a five-minute scheduling budget and depth 2. The
[100-page pilot report](docs/pilot-100-pages-2026-11-16.md) records a verified
21/19/21/20/19 page distribution, typed failures, queue saturation and remaining
content-quality work. These 100 records are an intermediate local corpus.

`config/pilot-500-pages.json` targets the next corpus size: 500 pages, 1500
targets and a fifteen-minute scheduling budget. It retains the original five
allowed hosts and adds Linux Kernel documentation, with 3000 global pending
slots and a 500-entry host cap. Delay, robots and English admission stay enabled.
The [500-page report](docs/pilot-500-pages-2026-11-16.md) records actual coverage,
artifact identities, content samples and the indexer handoff.

## Export JSONL records

To keep selected URL categories out of the corpus while retaining their links,
use repeatable `--exclude-export "https://example.org/jobs/*"` or a config's
`export_exclusions` array. Rules apply to the final URL after a normal checked
fetch; exact URLs and directory `/*` are supported. See
[export selection](docs/export-selection.md) for matching, accounting and the
trial `config/pilot-500-filtered.json` profile.

The [filtered corpus report](docs/filtered-corpus-2026-11-16.md) records the saved
500-page/six-host run: 106 excluded targets, zero exported URL-rule matches,
comparison with the unfiltered baseline and sampled remaining noise.

Choose a new output file and run from the repository root:

```powershell
New-Item -ItemType Directory -Force data | Out-Null
./build/debug/crawler/hfs-crawler.exe crawl --seed https://example.org/ --allow-host example.org --max-pages 5 --max-depth 1 --output data/corpus.jsonl
```

The file contains one compact UTF-8 JSON object per LF-terminated line, without
a BOM. Pages stream to disk as they arrive. An empty result creates an empty
file. The CLI checks open, write and close failures and exits `1` on fatal output
errors; a failed run can leave partial output. Stdout remains the URL list and
stderr remains the summary. See [the draft corpus format](docs/corpus-format.md)
for fields, unknown metadata and current extraction limits.

`cmake/Json.cmake` pins nlohmann/json 3.12.0 to commit
`55f93686c01528224f448c19128836e7df245f72`. Its
[MIT license](https://github.com/nlohmann/json/blob/55f93686c01528224f448c19128836e7df245f72/LICENSE.MIT)
must accompany redistributed library code. Upstream tests/install are disabled;
its headers remain private to serialization and its own tests. Offline configuration
can use `FETCHCONTENT_SOURCE_DIR_NLOHMANN_JSON` pointing to a verified checkout.
The local MinGW checks used this override; Linux CI verifies automatic
FetchContent downloading. The library adds no runtime DLL.

JSONL unit tests cover schema fields, escaping, repeatability, invalid UTF-8 and
stream failures. The CLI fixture independently reads exports with Python `json`,
verifies IDs/text hashes with `hashlib`, checks real UTC capture times and stable
fields across repeated live exports, and covers multiple/empty outputs and failures
before HTTP requests. Fixed-record
unit tests still verify byte-for-byte serialization, including the captured time.

## Write a crawl journal

Use `--log PATH` to save the outcomes of completed queue targets:

```powershell
./build/debug/crawler/hfs-crawler.exe crawl --seed https://example.org/ --allow-host example.org --max-pages 5 --output data/corpus.jsonl --log data/crawl.jsonl
```

Create the parent directory first and choose new file names. `--log` also works
without `--output`; stdout still lists delivered URLs and stderr contains the
session summary. Each log line identifies the queued URL, depth, outcome, known
final URL/status and typed input or fetch error. Unknown fields are `null`.
The [log format](docs/crawl-log-format.md) documents the fields and boundaries.

The corpus contains accepted pages; the journal also records empty texts,
duplicates, response skips and fetch failures. In a normally completed run its
line count equals `targets` in the summary. It excludes pending targets, rejected
seeds/links and individual HTTP/robots requests. Event timestamps and mappings
from text duplicates to representatives remain future work.

Existing destinations are rejected before requests; corpus and log cannot share
a file. Files are opened sequentially, so a failure opening the second file may
leave the first file empty. Serialization, write or close failures are fatal and
can leave partial output; check exit status before treating either file as complete.
Unit tests cover names, error categories, escaping, repeatability and stream
failures. Python CLI tests independently read the journal, reconcile summary and
corpus records, and check log-only runs and invalid destinations.

## Structure and decisions

### VS Code IntelliSense

Open `Search-Engine` as the workspace folder. The committed `.vscode/settings.json`
selects C++20 and reads compiler flags, defines and include paths from
`build/debug/compile_commands.json`. Run `cmake --preset debug` to generate it.
The compiler and public include directory are also specified as fallbacks for
headers that are not yet associated with a translation unit. System include paths
are discovered from `g++`; do not copy standard library headers into the project.

After changing editor settings, run **C/C++: Reset IntelliSense Database** from
the Command Palette. If diagnostics remain stale, run **Developer: Reload Window**.
Use **C/C++: Log Diagnostics** to check the selected compiler and language standard.
When opening a parent folder instead, its workspace settings must point to the
nested project's compilation database; nested `.vscode` settings are not applied.

### Source layout

- `CMakeLists.txt`: project version, required language standard and CTest setup.
- `CMakePresets.json`: separate Debug/Release directories and Ninja/GCC selection.
- `crawler/include/hfs/`: public interfaces of the crawler library.
- `crawler/src/cli.cpp`: argument handling, independent of console output.
- `crawler/src/main.cpp`: process entry point, output and exit codes.
- `crawler/tests/cli_test.cmake`: help/version and argument-error process checks.
- `crawler/tests/cli_crawl_test.py`: local crawl checks against the built executable.
- `docs/corpus-format.md`: draft JSONL corpus contract.
- `docs/crawl-log-format.md`: crawl-event JSONL journal contract.
- `config/pilot.json`: saved parameters for a small live crawl.
- `config/pilot-five-hosts.json`: wider diagnostic crawl with a negative language probe.
- `config/pilot-100-pages.json`: larger diagnostic crawl on the same five hosts.
- `config/pilot-100-host-cap.json`: comparison profile with 200 pending URLs per host.
- `docs/crawl-config.md`: configuration schema and CLI file-loading rules.
- `docs/run-manifest.md`: run metadata, effective settings and artifact fingerprints.
- `tools/verify_run.py`: independent, read-only verification of saved run artifacts.
- `tools/package_run.py`: audited ZIP handoff for offline indexer ingestion.

`crawler_core` is a static library so future URL, extraction and export logic can
be tested without going through `main`. `CliResult` uses `std::variant` to hold
either a `CliAction`, an owning `CrawlCommand` or a `CliError`, keeping commands and errors mutually exclusive
without exceptions for ordinary argument errors. Console output uses standard
streams, requiring no additional terminal-support library.
Exit codes and stream usage are described in the CLI section above.
No arguments display help.
Unsupported arguments fail rather than starting an unintended operation.

Warnings are enabled on our targets only. They are not treated as errors yet:
diagnostic changes between GCC versions should not prevent a fresh build.
CTest is available in both Debug and Release; checks do not rely on `assert`,
which is normally disabled in Release. `compile_commands.json` is generated in
each build directory for editor tooling. Local overrides belong in the ignored
`CMakeUserPresets.json`; generated builds and corpus data are also ignored.

`hfs::HtmlDocument` now owns a Lexbor DOM inside `crawler_core`. Its public header
does not expose Lexbor types. Construct it from UTF-8 HTML and call `title()` for
an owning string with decoded entities and normalized title whitespace. Missing
titles return an empty string. The input buffer may be released after construction.
Lexbor failures throw `std::runtime_error`; C++ allocation may throw `std::bad_alloc`.
Malformed markup is handled by the HTML parser and is not automatically a failure.

Documents cannot be copied, but can be moved. A moved-from document has an empty
title and can be destroyed or assigned to. An opaque `Impl` keeps the C API private;
its `unique_ptr` releases the DOM on normal exit and on construction failure.
Tests cover input/title lifetimes, moves, absent titles, whitespace and entities.

### Unit tests

`cmake/Testing.cmake` pins GoogleTest 1.18.0 to commit
`063de7e9578f82b369302001269680b4b1553359`. Its
[BSD-3-Clause license](https://github.com/google/googletest/blob/063de7e9578f82b369302001269680b4b1553359/LICENSE)
must be preserved when redistributing the dependency. GoogleMock is disabled.
GoogleTest is downloaded and configured only when `BUILD_TESTING` is enabled.
For offline configuration, supply `FETCHCONTENT_SOURCE_DIR_GOOGLETEST` pointing
to a verified checkout of that revision, as with the Lexbor source override.

`TEST(HtmlDocument, CaseName)` defines one independent scenario. `EXPECT_EQ` and
`EXPECT_TRUE` report failures without stopping the scenario; use `ASSERT_*` when
continuing after a failed prerequisite would be invalid. `GTest::gtest_main`
provides the test runner, so these tests need no custom `main` or failure counter.
`gtest_discover_tests` registers each case with CTest; both Debug and Release run
the same checks. The direct Lexbor smoke test and CLI process test are unchanged.

```powershell
ctest --preset debug -R HtmlDocument
```

### Body text

`HtmlDocument::body_text()` returns an owning UTF-8 string from the body DOM.
It skips comments and entire `script`, `style` and `template` subtrees. Text nodes
already contain decoded HTML entities. HTML ASCII whitespace and UTF-8 NBSP are
collapsed; a fixed set of block elements, table cells and `br` introduce one
newline. Leading/trailing separators are omitted. Inline markup inserts no space,
so `Hel<b>lo</b>` remains `Hello`. Even `pre` whitespace is normalized for this
search-oriented representation. Other Unicode spacing characters are preserved.

Traversal follows DOM parent/sibling links without recursion or DOM mutation.
Empty and moved-from documents return an empty string. Tests cover formatting,
excluded subtrees, UTF-8 entities, result ownership, moves and deep nesting.

This is structural body text, not article selection or browser-visible text:
navigation, footers and hidden elements may remain. CSS is not evaluated and no
JavaScript is executed. The crawler uses the semantic selection API below for
corpus text; this low-level getter retains its original behavior.

### Semantic content selection

`HtmlDocument::main_text()` returns owning `HtmlText` with `text` and an
`HtmlTextSource` value (`main`, `article`, `main_role`, `heading`, `title_container` or `body`). It chooses the
first nonempty HTML `main`, then the first nonempty HTML `article`, then an HTML
element with exact `role="main"`, then a heading fallback, then a title-container
fallback, then filtered body.
Each scan follows DOM order.
Emptiness is checked after normalization and filtering. Candidates
inside ignored subtrees are not considered.

All paths share the body's whitespace/entity handling, additionally skipping
HTML `nav`, `aside`, `footer`, `button`, `select` and elements with a `hidden`
attribute. Headers are retained because content headings/bylines often live
inside them. Body fallback
also applies these filters. `body_text()` remains available as the basic body
extraction primitive with its original skip rules.
Omitted controls separate adjacent words. Forms, ordinary form instructions and
textarea contents remain available. See the [control-label review](docs/control-label-filter.md)
for the bounded rule and its observed effects on saved HTML.

The selector walks DOM links iteratively. Empty candidates' subtrees are not
rescanned for the same tag, keeping deeply nested empty markup from causing
repeated extraction passes. Only HTML-namespace elements qualify. Role matching
trims HTML ASCII whitespace and requires the single lowercase value `main`.
Role lists and uppercase values are outside this limited heuristic; this is not
a full ARIA role resolver. Empty and moved-from documents return empty text with
source `body`.

The heading fallback requires one HTML `h1` outside skipped subtrees, or one HTML
`h2` when no h1 exists. A present unusable/ambiguous h1 does not fall through to h2.
The chosen heading is
directly inside a `body`, `div` or `section`. It selects the nonempty heading and
its following siblings in that parent, requiring at least 200 normalized UTF-8
bytes after the heading. Earlier siblings and content outside the parent are
excluded. Multiple h1s, short teasers and isolated title wrappers reject this
heading branch. This is a byte gate for extraction, independent of language detection.
See the [heading fallback review](docs/heading-fallback.md) for examples and limits.

The next fallback selects a unique direct body div/section beginning with the
full document title in a block wrapper, with 200 UTF-8 bytes after its leading
child. One nested leading title wrapper is supported, preserving its TOC and the
container's introductory/section text. See the
[title-container review](docs/title-container-fallback.md) for guards, tests and
identical-HTML comparisons. `body_text()` and all-document links are unchanged.

The crawl loop hashes and deduplicates the selected text. JSONL labels the policy
`semantic-text-v6` and records `text_source` so fallback selection is visible. Changing
selection rules can change `text_hash` while URL-based `page_id` stays stable.
Link discovery still uses `links()` across the whole document, including outside
the selected container and on pages skipped as text duplicates.

This is a structural heuristic without article-quality scoring. CSS visibility, class-name heuristics,
other ARIA semantics and JavaScript rendering are not evaluated. Unmarked boilerplate
can remain, especially on body fallback, which also retains a site's header.
Heading selection can also omit useful content outside the chosen range or keep
unmarked navigation inside it; it is not a complete readability algorithm.
The [first live pilot](docs/live-pilot-2026-11-13.md) found and verified the
role-main fallback on Python.org. Broader real-site quality evaluation remains.

Ten unit scenarios cover priorities, empty/hidden/inert/foreign candidates, role-main selection,
filtered fallback, headings, deep nesting, moves and owning results. Local crawl
and Python JSONL checks verify content-based hashes/deduplication while navigation
links outside the chosen container still lead to new pages.

### Link candidates

`HtmlDocument::links()` returns owning strings from `href` on HTML `a` and `area`
elements, in DOM order. Missing attributes are skipped; empty and valueless
attributes produce empty strings. Duplicates and attribute whitespace are retained.
HTML entities are decoded by Lexbor. Templates and foreign elements such as SVG
anchors are excluded; resource elements such as `link` and `img` are not crawled.
Moved-from documents return an empty vector.

These are raw link candidates, not validated crawl targets. Relative references,
fragments and non-HTTP schemes remain unchanged. The method does not apply `base`,
resolve URLs, deduplicate, check robots.txt or enforce allowed domains. A URL layer
must do that before any link enters the crawl queue. No network requests occur.

### URL resolution

`hfs::resolve_http_url(base, reference)` uses Lexbor's URL parser, returning an
owning absolute HTTP(S) URL or `std::nullopt` when parsing fails or the scheme or
credentials are rejected. The base must itself be an absolute HTTP(S) URL without
credentials, even when the reference is absolute. Parser initialization and
serialization failures throw; C++ allocation failures can also propagate.

The serializer removes fragments, normalizes scheme/host and default ports, and
resolves dot segments. It preserves path case, query parameter order and repeated
parameters. Empty and fragment-only references resolve to the current page, so a
future visited-URL set must handle them. This is a stable parser serialization,
not a guarantee that different URLs identify different or identical resources.

This function does not check allowed hosts, robots.txt, resolve DNS, apply HTML
`base` elements or make requests. Callers still need crawl-scope validation.
Tests live in `crawler/tests/url_test.cpp`; run them with:

```powershell
ctest --preset debug -R crawler.Url
```

### Allowed hosts

`http_url_host(url)` extracts a canonical host from an absolute, credential-free
HTTP(S) URL. It returns no port: `https://EXAMPLE.org:8443/path` yields `example.org`.
IDNs are serialized as ASCII, IPv6 literals retain brackets. Invalid URLs and
unsupported schemes return `std::nullopt`; initialization/serialization failures
can throw, as with URL resolution.

`is_allowed_host(url, allowed_hosts)` compares that parsed host to an explicit
list of canonical host strings. Prepare entries with `http_url_host` rather than
passing full URLs, wildcards or unnormalized names. Empty lists deny all hosts.
Subdomains must be listed separately; `example.org.evil.com` and `example.org.`
do not match `example.org`. Path, query and user-info cannot supply a match.

This is a host-only policy: both HTTP and HTTPS and all ports of an allowed host
are accepted. It does not inspect DNS/IP destinations, robots.txt or redirects.
The crawler will need to apply scope checks before each request, including every
redirect target. No requests or queue integration are implemented in this step.

### HTTP transport dependency

`cmake/HttpTransport.cmake` pins curl/libcurl 8.23.0 to commit
`3163ec065643ba20709f190111f42c3e1fe95273` and builds a static library from source.
The command-line curl tool, upstream tests and manuals are disabled. Generic
CMake options are scoped inside a function so curl does not disable our tests.
Optional compression, HTTP/2 and third-party SSH/PSL/IDN dependencies are disabled
for the initial build. Additional protocols may remain compiled in; the HTTP
client explicitly restricts transfers to HTTP(S) and disables automatic redirects.

On Windows TLS uses Schannel and the system certificate store. On other platforms
the configuration selects OpenSSL, requiring matching development headers and
libraries; that path has not been tested here. The client explicitly enables
certificate and hostname verification. The [live pilot](docs/live-pilot-2026-11-13.md)
verified real HTTPS requests with the Windows Schannel build.

The dependency uses the [curl license](https://github.com/curl/curl/blob/3163ec065643ba20709f190111f42c3e1fe95273/COPYING).
Preserve its copyright and permission notice when distributing copies.
For a verified local checkout, configure with `FETCHCONTENT_SOURCE_DIR_CURL`.
Initial local verification uses that override on MinGW-w64 GCC 15.2.0;
Linux CI also verifies automatic FetchContent network retrieval.

`crawler/tests/curl_test.cpp` checks global initialization, handle creation,
HTTP/HTTPS capabilities and the Windows TLS backend without network requests.
libcurl is also a private dependency of `crawler_core` for the HTTP client below.

### Single-request HTTP client

`http_get(url, options)` performs one synchronous GET. Defaults are a 3-second
connection timeout, 10-second total timeout and a 2 MiB body limit. Options must
be positive. URLs pass through the HTTP(S) resolver, which rejects credentials
and removes fragments. Redirects and retries are disabled. Proxy environment
variables are intentionally ignored for this initial direct-connection transport.
The User-Agent is `HumanFirstSearch/<project version>`.

`HttpResult` holds either `HttpResponse` (status, body bytes, Content-Type and
optional redirect Location) or
`HttpError` (invalid request, timeout, body limit or transport failure). HTTP
4xx/5xx are responses, not transport failures. Interrupted/oversized transfers
return an error without exposing a partial body as a complete response. The body
limit is checked before appending, including when Content-Length is absent.
It does not bound all libcurl allocations or response headers. Body bytes are
not decompressed or converted to UTF-8 here; the crawl input gate supplies HTML/type/encoding checks.

libcurl global initialization is shared inside the module; each call owns and
releases its easy handle. Configuration/initialization errors and C++ allocation
failures can throw; callback exceptions are captured and rethrown after libcurl
returns, never unwound through C frames.

This is a transport primitive: the caller must enforce host scope, robots.txt
and per-host delays before requesting a URL. The CLI uses it through the crawl session.
`HttpResponse::redirect_location` copies the first Location header from
301/302/303/307/308 responses, using libcurl's response-header API. It is absent
when no header is present or the status is not one of these redirects. The value
is not a validated absolute URL: resolve it against the requested URL with
`resolve_http_url`, then check host scope and robots.txt before another request.
Unsupported schemes and credentials remain visible for validation instead of
being silently accepted. `http_get` itself still performs exactly one request;
the optional redirect layer below performs controlled transitions.

`crawler/tests/http_fixture.py` starts a loopback server on an OS-selected port,
runs thirty-two GoogleTest scenarios and shuts down the server. Tests cover normal and
empty responses, 404/302, an unfollowed redirect, unknown-length body limits, a
timeout, a truncated response, invalid arguments and redirect metadata across
301/302/303/307/308. They also cover missing Location and non-redirect statuses.
They require no internet or
third-party Python packages; local socket access is required.

### Controlled redirect fetching

`fetch_http(url, permission, options, max_redirects)` wraps `http_get`. Supply a
`RequestPermission` callback accepting a canonical absolute URL and returning
whether a request is allowed. It runs before every request, including the initial
one; an empty callback denies all. For now the caller can use `is_allowed_host`.
`PageFetcher` combines host scope and cached robots decisions in the page request
policy. `load_robots` retrieves origin-specific rules and `robots_allows` evaluates
their text. A shared host timer spaces permitted request attempts. Policy exceptions propagate.

The default is at most five transitions (six requests). Zero allows only the
initial request. Repeated canonical URLs, invalid targets and denied requests stop
the chain before another request. URL normalization removes fragments, so a
fragment-only cycle is detected too. HTTP responses without redirect metadata,
including 4xx/5xx or a 302 without Location, terminate the chain normally.

`FetchResult` contains a `FetchResponse` (final URL, response and ordered requested
URLs), the original `HttpError`, or a `FetchError` describing policy denial, invalid
URL, a redirect cycle or the hop limit. Failed chains do not expose a successful
partial result. Timeout/body limits apply to each request independently, not to the
whole chain. There are no retries or HTTPS-downgrade restrictions yet.
Tests exercise an allowed chain, denied initial/redirect requests,
cross-host denial, transition limits, cycles and transport-error propagation.

### Robots.txt parser dependency

`cmake/RobotsParser.cmake` builds Google's robots.txt parser/matcher at commit
`22b355ff855419e6a3ff8ff09c0ad7fdb17116f9` with Abseil 20250814.2 at commit
`0cf0a5c9d12cc3783363ab20f11613e69fd04c9a`. Both use Apache-2.0:
[parser license](https://github.com/google/robotstxt/blob/22b355ff855419e6a3ff8ff09c0ad7fdb17116f9/LICENSE),
[Abseil license](https://github.com/abseil/abseil-cpp/blob/0cf0a5c9d12cc3783363ab20f11613e69fd04c9a/LICENSE).
Preserve license/copyright notices in distributed copies and document modifications
if upstream files are changed. Our integration builds unmodified source.

Upstream parser CMake bootstraps dependencies through ExternalProject, so we skip
that build script via FetchContent's SOURCE_SUBDIR and define a small static target
using `robots.cc`, `absl::base`, `absl::strings` and `absl::fixed_array`. This keeps
dependency revisions explicit and avoids upstream executables/install rules.

Verified locally with MinGW GCC 15.2.0 using exact checkouts through
`FETCHCONTENT_SOURCE_DIR_ROBOTSTXT` and `FETCHCONTENT_SOURCE_DIR_ABSEIL` overrides.
Linux CI verifies automatic FetchContent downloads. Abseil emits MinGW
warnings for MSVC pragmas, a type-range comparison and a `%zu` diagnostic in its
Base64 error path. They remain visible; our smoke tests do not establish correctness
of all Abseil functionality or full robots-protocol conformance.

`robots_parser_test.cpp` covers empty rules, Disallow, more-specific Allow, agent
selection, wildcard/end patterns, comments and query matching. The matcher expects
normalized URLs; normalization remains our URL module's responsibility.
The dependency is now used privately by `crawler_core` through `robots_allows`.
Robots retrieval and HTTP-result handling live in `load_robots`. Successfully
retrieved empty rules permit access under matching rules. Download failures produce
an explicit blocking state. `RobotsCache` retains these states between page checks.
`PageFetcher` shares per-host timing between robots retrieval and page requests.

```powershell
ctest --preset debug -R crawler.RobotsParser --output-on-failure
```

### Matching robots rules through our interface

`hfs::robots_allows(robots_txt, url)` evaluates known robots.txt text for the
`HumanFirstSearch` product token. `crawler_identity.hpp` defines this token once
for both matching and the HTTP User-Agent (`HumanFirstSearch/<version>`).
The wrapper normalizes an absolute HTTP(S) URL with our URL module first, removing
fragments and resolving dot segments. Invalid URLs and credentials are denied.
Only standard C++ types appear in the public header; Google and Abseil stay private.

Each call creates its own Google matcher and reparses the supplied text; no shared
matcher state or parsed-rule cache is maintained. Allocation/normalization errors
can throw. Empty rules permit valid URLs, so callers must supply text only for a
known rules state and must never convert a network failure into an empty document.
The wrapper does not fetch anything or associate text with an origin: callers
must select the correct rules for the URL's scheme, host and port. It does not
check our host allowlist, interpret HTTP statuses or implement Crawl-delay.

`robots_test.cpp` covers the product group, URL normalization including percent
encoding, invalid inputs, empty rules and independence between calls. The local
HTTP fixture verifies that requests send the shared product token. `load_robots`
provides origin binding and download-result states used by `RobotsCache`.

### Locating robots.txt

`robots_txt_url(page_url)` returns the canonical HTTP(S) address of `/robots.txt`
at the page's scheme, host and port, following the location rule in
[RFC 9309 section 2.3](https://www.rfc-editor.org/rfc/rfc9309.html#section-2.3).
It uses the existing URL resolver to replace the page path, query and fragment.
For example, `https://example.org:8443/dir/page?x=1` produces
`https://example.org:8443/robots.txt`.

The result identifies a cache entry: HTTP and HTTPS and non-default
ports stay separate, while equivalent default-port spellings share one key.
This differs from the host-only allowlist, which intentionally ignores ports.
Invalid/relative URLs, unsupported schemes and credentials return `std::nullopt`.
The helper performs no request and does not decide access. Tests cover origin
separation, canonical spellings, IPv6/IDN and invalid inputs. The loader below uses
this address to retrieve rules for each origin.

### Loading robots rules

`load_robots(page_url, bootstrap_permission, options)` obtains the origin's
robots.txt through `fetch_http`, with up to five controlled redirects. The
permission callback checks the configured network scope before each robots request.
Use a bootstrap permission callback independent of the rules being retrieved.

`RobotsDocument` holds the initial robots URL, rules text, terminal HTTP status
and a failure explanation. `allows(page_url)` first checks the page's scheme,
host and port against that initial source, including after a cross-origin redirect.
Its state determines the access decision.

| State | Retrieval result | Access decision |
| --- | --- | --- |
| `rules` | HTTP 200 or 204 | Evaluate the obtained text |
| `unavailable` | HTTP 404 or 410 | Permit the initial origin |
| `unreachable` | Other statuses, denied requests or transfer/redirect errors | Deny |

The project chooses 404/410 as the statuses that permit access without rules.
403, 429, 5xx and unexpected statuses block access. This uses the discretion for
unavailable files and the server/network-failure rule described in
[RFC 9309 access results](https://www.rfc-editor.org/rfc/rfc9309.html#section-2.3.1).
Future changes to this policy should update the loader tests together.

The body limit must be at least 500 KiB, following the protocol's minimum parsing
capacity. The default remains 2 MiB. Timeouts and body limits apply per request.
Transport/setup exceptions propagate as described for `fetch_http`.
Content-Type and encoding validation are future steps. `RobotsCache` retains these
origin-specific states as described below.

Six scenarios in `robots_loading_test.cpp` use the loopback server to cover rules,
empty/missing files, HTTP failures, download limits/timeouts, origin binding and
redirect failures. The HTTP CTest entry executes both client and robots-loading
scenarios.

### In-memory robots cache

`RobotsCache` owns the bootstrap request policy, HTTP options and origin-keyed
documents. `get(page_url)` returns a copy of fresh rules or calls `load_robots`
when the entry is missing or expired. Call `get` for each page permission decision
and combine `document.allows(page_url)` with the current host allowlist.

Defaults are 24 hours for `rules`/`unavailable` and one minute for `unreachable`.
`RobotsCacheOptions` accepts positive lifetimes with
`retry_after <= ttl <= 24 hours`. The TTL cap follows the caching guidance in
[RFC 9309 section 2.4](https://www.rfc-editor.org/rfc/rfc9309.html#section-2.4).
An expired entry refreshes at the next lookup. A failed refresh replaces the old
rules with the blocking result until the retry interval expires.

Freshness uses `steady_clock` starting when loading completes. Tests inject a
clock to check expiry boundaries without sleeping. Invalid page URLs produce a
blocking document and leave the cache intact. Returned values own their text,
so changing a returned document leaves cached rules intact. Loading exceptions
propagate before replacing an expired entry, allowing another attempt on the next lookup.

The cache supports a single-threaded crawl and lives for one process. Call `clear()`
to force reloads, including after changes to state captured by the bootstrap policy.
Fixed lifetimes currently govern expiry. HTTP cache validators, Cache-Control and
Retry-After handling can be added separately. Tests cover reuse across page paths,
origin isolation, missing-file caching, error recovery, failed refreshes and clear.

### Fetching pages under crawl policy

`PageFetcher` owns canonical allowed host names and a `RobotsCache` for a
single-threaded session. Construct it with host names produced by `http_url_host`.
Each page request checks host scope first, then the cached robots decision.
`fetch_http` applies that policy to the initial page and each redirect destination.
The cache uses the same host scope when retrieving robots files and following
their redirects. Host names are owned by the policy closure.

```cpp
hfs::PageFetcher pages{{"example.org", "docs.example.org"}};
auto result = pages.fetch("https://example.org/article");
```

`fetch` returns the existing `FetchResult`. Policy failures return
`FetchErrorKind::request_denied`, including a blocking robots state. Empty host lists
deny page requests before robots retrieval. Page HTTP options and the redirect
limit are supplied per call. `RobotsCacheOptions` in the constructor controls robots
downloads and cache lifetimes. Create a new session to replace its host scope.

Four local integration scenarios verify page blocking, cached decisions, missing
and failed robots retrieval, host rejection and redirects across origins. The
fixture records any request to its forbidden `/private` pages and fails the run
if one occurs. `UrlFrontier` supplies the bounded pending work described below.

### Host request timing

`HostDelay` tracks the last request attempt for each canonical host using
`steady_clock`. The first attempt is immediate. Later attempts wait for the
remaining part of `HostDelayOptions::interval`, which defaults to one second.
Time spent in a previous request counts toward the interval. HTTP/HTTPS and
different ports share timing for the same host name. Other host names have their
own timelines.

`PageFetcher` accepts `HostDelayOptions` as its third constructor argument. Its
robots bootstrap callback and page policy share a timer, covering redirects in
both request chains. Waiting occurs after access checks succeed. A denied page
with already cached rules consumes no new timing slot. Copies of the fetcher
share this timer through shared ownership, keeping stored callbacks valid after
copying or moving the session.

The interval is configured through `HostDelayOptions`. Zero permits immediate
requests for local tests. Negative intervals and empty clock/sleep callbacks
throw `std::invalid_argument`. Custom callbacks must supply monotonic time and
sleep for at least the requested duration. Built-in sleeping uses
`std::this_thread::sleep_for`; host waiting precedes the individual HTTP timeout.
This scheduler supports the existing single-threaded crawl model.

Five unit scenarios use an injected clock to verify first/next attempts, remaining
time, host grouping and invalid configuration. A local integration scenario checks
that two robots requests and three page requests share four intervals. Policy
tests configure zero delay, while this timing scenario advances a simulated clock.

### Bounded URL frontier

`UrlFrontier` owns canonical allowed host names, pending `CrawlTarget` values
and the set of URLs accepted during the session. `add_seed(url)` assigns depth
zero. `add_link(parent, reference)` resolves the reference against the parent URL
and assigns the next depth. Both paths use our URL normalization and host checks.
`pop()` returns an owning target or `std::nullopt` when the queue is empty.

The default policy is `depth-host-round-robin-v1`: pop the smallest pending
depth, then rotate among its nonempty canonical-host queues. Each host/depth
keeps FIFO admission order. Hosts initially join in order of first admission;
a drained host rejoins at the end if more work arrives. Schemes and ports share
one host queue, while explicitly allowed subdomains remain separate. This keeps
all seeds before discovered children and prevents one busy host from monopolizing
attempts among hosts with admitted work at the same depth. See the
[scheduling contract](docs/frontier-scheduling.md) for examples and limits.

`FrontierLimits` defaults to 1000 pending entries, 5000 accepted unique URLs and
depth 3. Zero maximum depth admits seeds only. Pending and total limits must be
positive. The total budget counts admitted candidates throughout the session,
including popped entries and eventual fetch failures. Corpus page targets are
tracked separately by the crawl loop.

`EnqueueResult` reports admission, a duplicate, an invalid URL, rejected host,
depth limit, full queue or exhausted total budget. Accepted URLs remain known
after popping, so links back to processed pages are rejected. Query strings and
path case keep their URL-module semantics. Capacity rejections leave candidates
eligible for later admission. Queue admission rolls back if storage allocation
fails. `size()` counts pending work and `accepted_count()` counts unique admissions.

The frontier supports a single-threaded session. `PageFetcher` supplies robots,
HTTP and timing policy when processing a popped entry. The crawl loop joins these
components with HTML link discovery as described below.
Thirteen unit scenarios cover host rotation/reactivation, canonical host grouping,
depth priority, destination-host assignment, session deduplication, both capacity
limits, depth boundaries/overflow and rejected candidates. A two-host HTTP test
checks that unequal link counts still alternate within a depth.

### Bounded crawl loop

`crawl(seeds, allowed_hosts, consume, options)` runs one synchronous session using
`UrlFrontier`, `PageFetcher` and `HtmlDocument`. All seeds are admitted before
processing begins. The frontier resolves and filters discovered links; fetching
enforces host scope, robots rules, request delays and redirect limits.

```cpp
#include "hfs/crawl.hpp"
#include <iostream>

const std::vector<std::string> seeds{"https://example.org/"};
const auto summary = hfs::crawl(seeds, {"example.org"}, [](const hfs::CrawledPage& page) {
    std::cout << page.url << '\n' << page.title << '\n';
});
```

The required consumer receives one owning `CrawledPage` by const reference. It may
write immediately or copy the value for later use; its reference expires after
the callback. The loop retains the current document and URL bookkeeping rather
than accumulating every page body. Records include the final URL, title, body
text, discovery depth, HTTP status, Content-Type, requested redirect chain and
the `page_id`/`text_hash` values described below.

Only status 200 with media type `text/html` enters extraction and discovery.
Media type matching is case-insensitive and permits parameters. Missing types,
other media and other statuses are counted as skipped responses. Policy, transport
and redirect failures increment `fetch_failures` and processing continues without
automatic retries. Setup, allocation, parser and consumer exceptions propagate.

`CrawlOptions` groups existing frontier, HTTP, robots and timing settings. Its
positive `max_pages` (default 1000) bounds delivered records with nonempty, distinct text
fingerprints; positive
`max_targets` (default 5000) bounds popped queue entries, including failures and
duplicates. This target budget does not count individual robots or redirect HTTP
requests. Each chain retains its existing request limits. `max_redirects` defaults
to five. `CrawlSummary` reports counts, rejected seeds (including duplicates),
remaining queue size and a stop reason: empty queue, page limit, target limit or
duration limit.
An empty queue takes precedence when no work remains at a limit boundary. For a
nonempty queue, page limit takes precedence over target limit, then duration limit.

`CrawlOptions::max_duration` defaults to 30 minutes and must be positive.
`steady_now` defaults to `steady_clock::now`; it is separate from the wall clock
used for `fetched_at` and may be injected with a monotonic clock for tests. The
budget begins inside `crawl()` before frontier/fetcher setup and seed admission.
CLI parsing and opening output files happen before that point.

Before each queue pop, the loop checks elapsed time. Once the budget is reached,
it leaves remaining URLs pending and reports `stop=duration_limit`; this is a
normal completion with exit 0, and corpus/journal files are closed as usual.
No event is generated for an unprocessed pending URL. For example,
`--max-duration-ms 60000` stops scheduling new targets after one minute.

This is a scheduling budget, not cancellation of an in-progress target. Robots
loading, delays, redirects, parsing, consumer work and observer work for the
current target complete before the next check. Runtime can exceed the budget by
that work, and final stream closure takes additional time. Existing per-request
HTTP timeouts and redirect limits still apply. An empty or throwing `steady_now`
callback is rejected or propagated; injected clocks must remain monotonic.

Relative links use the final response URL and retain the source's discovery depth
before adding one for a link. A session processes each validated final URL once.
Already processed queued URLs are skipped before fetching, including destinations
previously skipped as text duplicates. Different redirect aliases can still cause
a repeated download before their shared destination is known. Text deduplication
below determines which processed pages reach the consumer.
Rejected discovery candidates retain the frontier's existing admission semantics.

The input gate below validates UTF-8 before extraction. The extractor selects
semantic content with filtered body fallback. Charset conversion, HTML `base`,
per-request logs remain
separate increments. The CLI `crawl` command configures and invokes this library
entry point as described above.

Thirty GoogleTest scenarios run under the local HTTP fixture in `crawler.crawl`.
They cover link discovery and cycles, robots/scope enforcement, redirect bases and
duplicate destinations, page/target/depth/queue limits, skipped media/statuses,
failure recovery, encoding rejection, page identities, timestamps, semantic selection,
empty-text filtering, text deduplication,
seed rejection, duration boundaries/precedence, clock validation and consumer errors.
No internet is needed.

### Crawl outcome events

`CrawlOptions::on_event` is an optional synchronous `CrawlObserver`. It receives
one `CrawlEvent` for each completed queue target, in processing order. Leave it
empty to disable notifications. An observer may retain a copy: event strings and
error details own their data. The callback reference itself expires on return.

```cpp
hfs::CrawlOptions options;
options.on_event = [](const hfs::CrawlEvent& event) {
    if (event.outcome == hfs::CrawlOutcome::empty_text) {
        std::cerr << "Empty text: " << event.target.url << '\n';
    }
};
const auto summary = hfs::crawl(seeds, {"example.org"}, consume, options);
```

`CrawlOutcome` distinguishes `page_delivered`, `fetch_failed`, `response_skipped`,
`empty_text`, `duplicate_url` and `duplicate_text`, corresponding to the existing
summary counters. Additional `non_english` and `unknown_language` outcomes count
language rejections. Each event includes the queued URL and depth. A completed fetch
adds the final URL and HTTP status. A known queued URL skipped before fetching
has its known final URL but no fresh status. Fetch failures have neither: the
current fetcher does not expose a partial request chain on errors.

For `fetch_failed`, `fetch_error` holds the original typed `HttpError` or
`FetchError`, including its message; other outcomes keep `std::monostate`. A
`FetchErrorKind::request_denied` still combines scope and robots denials because
the fetcher's permission callback returns only a boolean. Events do not invent
a more specific reason. For status 200, `html_input` records the typed input-gate
result; other statuses and targets skipped before fetching leave it absent.

Notifications follow successful consumer work and link discovery when applicable.
Observer exceptions abort the crawl and propagate, just like consumer exceptions.
Rejected seeds, discovered links refused by the frontier, individual HTTP/robots
requests, unprocessed pending URLs and targets aborted by exceptions are outside
this event stream. In a normally completed session, event count equals
`targets_processed`. No HTML bodies are retained in events.

Three added HTTP scenarios cover all outcomes, redirects before/after a known
destination, typed errors, owning copies, discovery, limits and callback failures.
The CLI connects this observer to `write_crawl_event_jsonl()` when `--log` is
supplied. It leaves notifications disabled otherwise.

### Empty-text filtering

After `main_text()` has filtered and normalized the HTML, the crawl loop rejects
an empty `text` before hashing or calling the consumer. A title alone does not
qualify as body content; whitespace-only and ignored-subtree-only pages are also
empty. These pages increment `CrawlSummary::empty_texts`, printed as `empty_texts`
in the CLI summary. They do not increment `pages`, `duplicate_texts` or
`skipped_responses`. The latter remains reserved for rejected statuses and inputs.

Empty-text pages still supply links from the whole document. Normal host scope,
robots, depth and queue limits apply, and each popped target still uses
`max_targets`. Their final URLs remain processed, preventing repeat extraction.
They do not use `max_pages`, so a navigation-only seed can lead to useful content.
An all-empty session completes normally and leaves an empty JSONL output.

This stage only checks emptiness; later language admission can reject short
nonempty text. Extraction rules and their version are unchanged. Broader quality
evaluation remains separate work. HTTP and CLI tests cover normalized whitespace, filtered
chrome, continued discovery, independent budgets and an all-empty export.

### Session text deduplication

The crawl loop indexes the `text_hash` values already produced by `PageIdentity`.
The first page with each SHA-256 fingerprint reaches the consumer and optional
JSONL file; later pages with that fingerprint increment `duplicate_texts`.
The index retains each admitted fingerprint and its owning `LanguageResult`,
so text duplicates reuse classification while keeping language metadata in their
events. It does not retain corpus texts. Each call to `crawl()` starts a fresh index.
Language policy is still applied before the duplicate outcome; rejected text does
not reserve an entry. Exclusions and empty text bypass the index. See the
[reuse rationale and local measurements](docs/admitted-text-language.md).

The representative is the first encountered page under the supplied seed order,
depth/host scheduling policy and DOM link order. The choice is repeatable for the
same ordered configuration and fetch outcomes. Changing seed order or scheduling
can select a different URL, title and metadata while preserving the group's
`text_hash`. The policy version is recorded in the run manifest's
`processing.frontier` field. No additional text
normalization is applied beyond extraction; changed case or Unicode bytes remain
distinct. Empty extracted texts are rejected before this index is consulted.

Links from every newly processed valid HTML page are admitted through the usual
frontier, including text duplicates. Different hrefs can exist behind identical
visible anchor text. Their scope/depth/capacity checks and subsequent robots/HTTP
policy remain in force. Already processed final URLs need no second discovery pass.

`max_pages` counts delivered unique-text records, while `max_targets` counts every
popped queue entry, including text duplicates. `duplicate_pages` retains its
URL-repeat meaning; `duplicate_texts` counts newly processed final URLs whose text
fingerprint was already seen. These counters are separate. The JSONL writer itself
has no deduplication state and writes every record its caller supplies.

Four added C++ scenarios cover duplicate-only link discovery, repeated final URLs,
representative choice/session isolation, page/target budgets, changed text and
empty-body rejection. The Python CLI reader verifies unique output fingerprints and
continued discovery in the actual exported JSONL. Detailed URL-to-representative
mapping remains a future extension to the crawl journal.

### HTML encoding input policy

`check_html_input(content_type, body)` returns `HtmlInputStatus`: `ready`,
`not_html`, `invalid_content_type`, `unsupported_encoding` or `invalid_text`.
The crawl loop applies it before creating a DOM or discovering links. Rejections
increment `skipped_responses` and processing continues with the next target.

The HTTP Content-Type must identify `text/html`. Its parameter parser handles
case-insensitive names, tokens, double-quoted values, escaped characters and empty
semicolon entries, using the syntax in [RFC 9110 section 5.6.6](https://www.rfc-editor.org/rfc/rfc9110.html#section-5.6.6).
Malformed parameters and repeated/empty `charset` parameters are rejected.
Whitespace around `=` is rejected. A `charset` substring inside another parameter's
quoted value is not an encoding declaration.

For a well-formed HTML Content-Type, encoding selection uses a BOM first, then an
HTTP charset, then the first recognized early HTML meta declaration. Lexbor scans
the first 1024 bytes for meta declarations and resolves encoding labels, including
its HTML prescan handling of UTF-16 meta labels. Comments do not declare encodings.
An unknown HTTP charset is rejected; unrecognized meta labels are ignored.

Only UTF-8 and its recognized aliases are accepted. UTF-16/32 BOMs and selected
legacy encodings are rejected without conversion. A UTF-8 BOM takes precedence
over a conflicting HTTP charset and is removed before DOM construction. Labels
such as `us-ascii` map to legacy encodings under Lexbor's web label table and are
also rejected. ASCII bytes with no declaration remain valid UTF-8 input.

When no encoding is selected, this crawler explicitly falls back to UTF-8. This
is a corpus policy, not a claim of full browser encoding detection. Every accepted
body is checked in full using Lexbor's UTF-8 decoder, including bytes beyond the
meta scan window. Invalid continuations, overlong sequences, surrogates, values
above U+10FFFF, truncation and NUL bytes cause rejection. No replacement or repair
is performed. The low-level `HtmlDocument` API retains its UTF-8 caller contract.

Seven unit scenarios cover metadata parsing, declaration precedence, meta scanning
and Unicode boundaries. The crawl fixture additionally verifies that rejected
bodies cannot supply links, later valid pages are delivered and a BOM stays out
of extracted text. These checks need no additional dependencies or internet.

### Stable page IDs and text hashes

`make_page_identity(final_url, text)` returns an owning `PageIdentity`, or
`std::nullopt` for an invalid, non-HTTP(S) or credential-bearing URL. It performs
no network requests. URL/parser setup, hashing backend and allocation failures
propagate as exceptions. The crawl loop computes this identity before delivering
each page, including pages reached through redirects.

| Field | Input to SHA-256 | Effect of a change |
| --- | --- | --- |
| `page_id` | URL serialized by `resolve_http_url(final_url, "")` | Same canonical URL keeps its ID when content changes |
| `text_hash` | Exact bytes of the selected `main_text().text` result | Changed extracted text changes its fingerprint; identical text at different URLs has the same fingerprint |

Both strings contain `sha256:` followed by 64 lowercase hexadecimal digits.
The page ID inherits the URL module's rules: fragments are removed, host/scheme
case and default ports normalize, while path case and query order remain distinct.
Redirect source URLs, titles, HTTP metadata, timestamps and session counters are
not hash inputs. The ID belongs to the final page URL.

Hashing adds no text normalization: whitespace/entity handling is already defined
by `HtmlDocument::main_text()`, using the shared body-text normalizer. Unicode normalization such as NFC, case folding,
extra whitespace collapsing and locale-dependent transformations are not applied.
The low-level identity helper hashes any byte string by its explicit length,
including an empty string or embedded NUL; the crawl input gate still validates
HTML before extraction. Stable corpus reproduction requires retaining the URL
and extraction rules. JSONL records retain `extractor_version` and
`url_normalization_version`; changes to those rules must update their version tags.

On Windows, SHA-256 uses [Windows CNG](https://learn.microsoft.com/en-us/windows/win32/api/bcrypt/nf-bcrypt-bcryptcreatehash)
through the system `bcrypt` import library. Provider/hash handles use RAII and
each call owns its context. This adds no downloaded dependency. Other platforms
link `OpenSSL::Crypto` and use the streaming [EVP digest API](https://docs.openssl.org/3.0/man3/EVP_DigestInit/),
alongside the existing OpenSSL requirement for their curl build. The Windows CNG
path is verified locally on MinGW GCC in Debug/Release; the OpenSSL path is
verified by both Linux and macOS CI builds/tests above. Other unlisted native
toolchains remain unverified.

Seven unit scenarios check known SHA-256 vectors (including empty input and a
million-byte message), independent Python `hashlib` reference values for UTF-8,
binary data and a canonical URL, content changes, URL distinctions and equivalent
extracted text from different markup. The local crawl test checks identities
across redirect aliases and separate sessions. The CLI prints URLs and optionally
exports JSONL records. The crawl loop uses these text fingerprints for session
deduplication as described above.

### Language detector compatibility baseline

The build now provides static target `hfs_cld2` from
[CLD2](https://github.com/CLD2Owners/cld2), pinned to commit
`b56fa78a2fe44ac2851bae5bf4f4693a0644da7b` (2015-08-20), under
[Apache-2.0](https://github.com/CLD2Owners/cld2/blob/b56fa78a2fe44ac2851bae5bf4f4693a0644da7b/LICENSE).
This is an older statistical model selected for its self-contained C++ build.
The compact model's tables are compiled into the static library, with no
Protobuf dependency, runtime model download or additional DLL for this detector.

`cmake/LanguageDetector.cmake` follows the compact source list in upstream
`internal/compile_libs.sh`. POSIX tools, dynamic-table loading and the alternative
larger model are excluded. Unmodified upstream sources compile as C++20. Their
legacy unsigned table initializers require GCC's `-Wno-narrowing`, applied only
to `hfs_cld2`; our targets retain their existing warnings. Headers are system
includes, matching the treatment of other dependencies.

The compatibility tests call `ExtDetectLanguageSummaryCheckUTF8()` with plain
text, neutral hints and zero flags. This checked extended API reports malformed
UTF-8 and avoids the legacy API's forced-English fallback. Six scenarios cover
English, German, Ukrainian UTF-8, Japanese CJK tables, empty/ambiguous text and
malformed UTF-8. These fixtures establish linkage and basic behavior, rather
than measured accuracy on a real corpus. Upstream targets pages of roughly 200
characters or more and cautions about very short or non-prose input.

The crawl loop uses the standalone wrapper below for language analysis before
admission and deduplication. Detector metadata is exported in corpus and journal.

Development builds can use a local checkout of the pinned commit via
`-DFETCHCONTENT_SOURCE_DIR_CLD2=<absolute-path>`. Generated dependency sources
remain under ignored build directories. Debug/Release checks on MinGW used this
override. An isolated CMake configure also verified automatic FetchContent
retrieval of the pinned commit without the CLD2 override. The full 180-test CTest
suite passes in both configurations; other operating systems remain unverified.

### Bounded language detection interface

`hfs::detect_language(text)` in `hfs/language.hpp` analyzes extracted plain text.
Its public types contain no CLD2 or Lexbor types. The result owns its optional
`code` and exposes a `LanguageStatus`:

| Status | Meaning |
| --- | --- |
| `detected` | CLD2 reports a reliable result matching its dominant language |
| `too_short` | Valid UTF-8 contains fewer than 200 Unicode scalar values |
| `unreliable` | No reliable, consistent dominant result is available |
| `invalid_text` | Malformed UTF-8, NUL or text rejected by CLD2's interchange check |
| `too_large` | Input exceeds 2 MiB; rejected before scanning |

Only `detected` provides a code such as `en`, `de` or `uk`. Other statuses expose
an absent code and zero `percent`, representing unknown without an English
fallback. Codes follow CLD2's naming, which includes some three-letter and
Google-specific codes. `percent` estimates the dominant language's share of
classified text, not the probability of a correct classification.

The fixed policy is tagged `language_detection_version = "cld2-compact-v1"`.
Input up to the byte cap is checked for NUL throughout, then Lexbor validates
and counts only the first 200 Unicode scalars (or the whole shorter input).
Malformed short text is `invalid_text`. The minimum counts Unicode scalar values,
including spaces and punctuation, rather than bytes, grapheme clusters or letters.
Once the minimum is met, CLD2's checked API validates the entire original buffer
before detection, including UTF-8 corruption after the counted prefix. See its
[pinned implementation](https://github.com/CLD2Owners/cld2/blob/b56fa78a2fe44ac2851bae5bf4f4693a0644da7b/internal/compact_lang_det.cc#L317).
This avoids a second full scalar-counting pass on long valid text. CLD2's stricter
interchange check runs only after the minimum length is met. Input is not repaired,
truncated, decoded as
HTML or biased with URL/HTML-language hints. Dependency/allocation exceptions
propagate. Thresholds are a conservative initial policy, not a corpus-quality
benchmark or an English admission decision.

```cpp
#include "hfs/language.hpp"

const auto result = hfs::detect_language(extracted_text);
const auto language = result.code.value_or("unknown");
```

Nine wrapper tests cover owning results, English and non-English detection,
Unicode length boundaries, malformed UTF-8/NUL, non-prose and the byte limit,
including corruption at the end of a maximum-sized buffer, mixed-width threshold
boundaries and interchange restrictions on short versus eligible inputs. The wrapper is
independent of crawl policy; the loop applies English admission using its result.
See [the counting optimization and measurements](docs/language-performance.md)
for the validation rationale and local before/after comparison.

### English admission in the crawl loop

`CrawlOptions::language_policy` defaults to `CrawlLanguagePolicy::english_only`,
matching CLI `--language en`. After main-text extraction, nonempty text is
classified once. Only status `detected` with code `en` proceeds to hashing,
deduplication and the consumer. HTML `lang`, titles, navigation and URL hints do
not bias detection of the selected text.

Other detected codes increment `non_english_pages`; unknown results increment
`unknown_language_pages`. Empty text retains its separate counter. Language
rejections still supply all-document links under the usual scope, robots, depth
and queue rules. Their final URLs remain processed. They use `max_targets` but
not `max_pages`, and never enter the admitted-text hash index.

`--language any` / `CrawlLanguagePolicy::any` is diagnostic mode: all nonempty
texts remain eligible and retain their actual analysis. This is useful for
short fixtures and inspecting non-English pages. Rejection counters stay zero.
Both modes export `language`, nullable `language_percent` and
`language_detection_version` in corpus records. Journal events include the typed
analysis status, code and percent, or null if processing stopped before analysis.
See the [corpus](docs/corpus-format.md) and [journal](docs/crawl-log-format.md)
contracts. Unknown results do not acquire an invented language code.

The initial policy uses the detector's reliable dominant code with no additional
percentage threshold. Percent is not confidence; mixed-language passages may
remain. Real-site evaluation is still needed. Earlier short demo HTML may now
yield no records in default mode; use `--language any` when inspecting it.

Four added C++ HTTP scenarios cover rejected-page link discovery, conflicting
HTML hints, metadata, independent budgets, any-language mode and admitted-text
deduplication. CLI and serializer tests independently verify exports and journal
reasons, including an all-rejected empty corpus. Existing mechanics tests use
explicit any-language mode to keep their short fixtures focused on those rules.
