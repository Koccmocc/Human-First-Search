# Crawl run manifest, schema version 1

For transfer to an indexer, the [handoff packager](indexer-handoff.md#create-a-handoff-archive)
copies and audits both saved artifacts, keeping this manifest's original bytes.

Select a fresh destination with `--manifest PATH`, in direct CLI or config mode:

```powershell
./build/release/crawler/hfs-crawler.exe crawl --config config/pilot.json --output data/pilot-corpus.jsonl --log data/pilot-log.jsonl --manifest data/pilot-run.json
```

The parent directory must exist. Like corpus and journal destinations, the
manifest path is checked before opening; existing paths and aliases of earlier
outputs are rejected before requests. Paths resolve from the working directory.
The manifest is optional and may also be requested without either JSONL file.
It is not a key in the saved crawl configuration.

The CLI reserves the manifest file before crawling, then fills it after a normal
return, checked closure of corpus/journal, and successful flushing of stdout and
the stderr summary. The manifest itself is closed with error checking. Read it
only after the process exits `0`. This is not an atomic publication protocol:
fatal errors or interruption may leave an empty or partial manifest and partial
JSONL outputs. A summary may already be printed when manifest creation fails.
Keep exclusive ownership of output paths throughout the run and hashing.

The file contains one UTF-8 JSON object followed by LF:

| Field | Meaning |
| --- | --- |
| `schema_version` | Integer `1` |
| `completed` | `true` for a normally returned session, including limits or zero accepted pages |
| `application` | Crawler product name and project version |
| `build` | GNU compiler and CMake versions, build configuration, `__cplusplus` value |
| `dependencies` | Compiled curl, Lexbor, nlohmann/json versions and CLD2's model/version description |
| `processing` | Frontier scheduling, extractor, URL normalization and language detection rule versions |
| `configuration` | Canonical ordered seeds, hosts, and every effective schema-1 config option, including defaults |
| `additional_options` | Page/robots HTTP timeouts and body limits, robots cache TTL/retry interval, redirect limit |
| `timing` | Wall-clock start/finish as Unix milliseconds, elapsed milliseconds measured with a steady clock |
| `summary` | Stop reason and all counters printed by the CLI, with numeric counts |
| `artifacts` | `corpus` and `journal`, each either `null` or a fingerprint object |

Each artifact object has an absolute, lexically normalized `path` with `/`
separators, a `bytes` count, and `sha256` containing `sha256:` plus 64 lowercase
hex digits. SHA-256 covers every byte of the closed binary file, including JSON
escaping, metadata and LF endings. Hashing uses 64 KiB chunks, without loading
the whole corpus into memory. An empty corpus has zero bytes and the standard
empty-input SHA-256. Missing destinations have `null` artifacts; stdout is not
fingerprinted. The manifest does not hash itself.
Paths preserve symlinks rather than resolving them to canonical filesystem
names. For example, macOS `/var/...` and `/private/var/...` can refer to the same
artifact; the saved path retains the producer's lexical spelling.

Start time is observed immediately before calling `crawl()`. Finish and elapsed
time include result closure and summary flushing, before artifact hashing and
manifest writing. Wall clocks can be adjusted; elapsed time comes from a
separate steady clock. A successful run does not imply a particular page count
or no individual fetch failures: inspect `summary`.

Save just the `configuration` object as a new JSON file to replay the supported
settings with `--config`. `additional_options` describes library settings that
are not configurable through that schema. The complete manifest is not itself
a config file. Absolute artifact paths describe the producing machine and may
need remapping when sharing files.

The optional positive `configuration.max_pending_per_host` is included when
enabled and omitted when disabled. Both forms replay through `--config`.

`processing.frontier` records the current scheduling policy
`depth-host-round-robin-v1`. It affects visit order and duplicate representative
choice, so changing policy can change the corpus even with identical seeds and
responses. Earlier schema-1 manifests may omit this additive version field.

This records processing versions and verifies artifact identity. It does not
freeze live web content, store raw responses, identify the source Git revision
or fingerprint the executable. Dependency revisions remain pinned in CMake.
A full corpus snapshot, quality review and integration checks remain separate
work before the final reproducibility claim.

GoogleTest covers config round trips, effective defaults, supplied clocks, stop
reasons, invalid UTF-8 and output failures. Loopback process tests independently
compare fingerprints with Python `hashlib`, including a corpus larger than the
64 KiB read buffer, empty files, absent outputs, config-mode propagation and
destination errors before HTTP. Existing identity tests retain known SHA-256
vectors for the shared backend.

## Verify saved artifacts

After a successful crawl, run the independent, read-only verifier:

```powershell
python tools/verify_run.py data/pilot-run.json
```

It uses only the Python 3 standard library. It reads the saved corpus and/or
journal from the manifest's absolute paths, hashes the exact bytes with
`hashlib`, and compares their sizes and SHA-256 fingerprints. Basic integrity mode
reads JSONL one line at a time, so memory depends on the largest record, not the total corpus.
The manifest itself is read into memory.

Enabled [export rules](export-selection.md) are saved in configuration with an
`export_filter` processing version. Summary `excluded_pages` counts their
`export_excluded` events and contributes to the target total. Missing historical
counters mean zero exclusions. Page audit rejects URLs matching the saved rules.

Every record must be a UTF-8 JSON object with integer `schema_version: 1` and
LF termination. BOM, CRLF, blank lines, malformed JSON, duplicate keys and
non-JSON constants such as `NaN` are rejected. Corpus records must match
`summary.pages`. Journal records must be `crawl_target` events with known
outcomes; their total must match `summary.targets`, and every outcome count must
match its summary counter. Outcome counters must also add up to targets.

New manifests also carry flat `summary.admission_*` counters. The verifier
accepts older manifests without this entire group or with the original seven
fields. The newer `admission_host_queue_full` is optional for historical files;
when present it must accompany the original seven. All supplied counts must be
nonnegative integers, with `admission_added = targets + pending_urls` and a
rejected-admission total at least as large as `rejected_seeds`. See the
[admission contract](frontier-admission.md) for meanings and check priority.

For files copied to another directory or operating system, override their
locations while retaining the original sizes and hashes:

```powershell
python tools/verify_run.py shared/pilot-run.json --corpus shared/pilot-corpus.jsonl --log shared/pilot-log.jsonl
```

Override paths are relative to the working directory when not absolute. An
override for an artifact recorded as `null` is an error. A manifest with no saved
artifacts is also rejected because there are no files to verify. An empty saved
corpus remains valid when the recorded size, hash and page count agree.

Exit `0` prints one JSON report to stdout with `verified: true` and the checked
artifacts' record counts, byte counts and hashes. A missing/corrupt file or
inconsistent manifest exits `1`, with an error on stderr and no success report;
invalid command syntax exits `2`. No files are created or modified.

Basic mode checks integrity and accounting against the supplied manifest. It does not
validate every corpus field, recompute per-page IDs/text hashes, prove English
or extraction quality, or establish the manifest's authenticity. Keep files
unchanged while checking them. The verifier can check a normally finished run
with fetch failures or zero pages; it does not enforce the final corpus size.

## Audit page identities and metadata

For stronger checks before sharing a corpus, add `--check-pages`:

```powershell
python tools/verify_run.py data/pilot-run.json --check-pages
```

This opt-in mode requires a saved corpus and the manifest's
`configuration.allowed_hosts`, `configuration.language`, `configuration.max_depth`
and extractor/URL/language processing versions. It can be combined with the
existing `--corpus`/`--log` path overrides. Earlier minimal manifests or manually
constructed exports may support only basic verification.

For every corpus record it checks:

- Nonempty text and SHA-256 of the exact UTF-8 URL/text bytes, without additional
  whitespace or Unicode normalization. Stored `page_id` and `text_hash` must match.
- Unique page IDs/URLs and text hashes within that corpus.
- Absolute credential-free HTTP(S) page/request-chain URLs, without literal
  controls, whitespace, backslashes or fragments; every hostname must be allowed.
  IPv6 host matching uses the config's bracketed form. The request chain must be
  nonempty and end at the record URL.
- Matching extractor/URL/language processing versions, a known `text_source`,
  integer status 200 and a nonnegative depth within the configured limit.
- Language metadata consistent with `en` or `any` admission: English-only records
  declare `en`; known codes have integer share 1–100; unknown codes/shares are
  both null and allowed only in diagnostic `any` mode. Analysis version is required.

Success adds `page_audit` to the JSON report: `checked_pages`, `pages_by_host`,
`text_sources` and `text_characters`. Counts describe only saved delivered pages.
An empty corpus can pass with zero counts. Errors include the corpus path and
line number and produce no success report. Inputs remain read-only.

The audit retains sets of identity/text digests and small counters, so additional
memory grows with the number of pages; it does not retain full texts. UTF-8
encoding rejects escaped unpaired surrogates in URL/text values.

This checks a defined set of record invariants, not the entire schema. Python's
URL parser checks basic structure/scope independently; it does not reproduce
Lexbor canonicalization. The audit does not rerun CLD2, validate extraction quality,
validate timestamps/title/content-type fields, or match individual delivered
journal events to corpus rows. Existing journal counts are still verified.
It does not authenticate the supplied manifest. Without the optional requirements
below, it accepts any verified corpus size, including zero.

Eight additional verifier scenarios cover hashes even after updating the whole-file
fingerprint, duplicate identities/texts, versions/policy/scope, IPv6, bad UTF-8
surrogates, empty/absent corpus and moved paths. The initial 17 Python scenarios
ran inside the existing CTest verifier entry; CLI fixture tests also enable page auditing.
Offline checks accepted the saved eight-page v2 and twenty-page v3 pilot artifacts.

## Minimum corpus requirements

Use explicit acceptance criteria when a handoff needs a particular size:

```powershell
python tools/verify_run.py data/pilot-500-20261116T181730Z-run.json --min-pages 500 --min-hosts 5
```

Either option automatically enables the complete page audit, requiring a saved
corpus and its configuration/processing metadata. Minimums are inclusive and
must be positive integers. Page counts come from verified, unique corpus records;
host counts come from their final URLs, not the configured allowlist or request
chain. HTTP/HTTPS and different ports on the same hostname count as one host.
Subdomains count separately: this is hostname coverage, not a count of independent
registered domains or a guarantee of balanced representation.

Integrity/page checks finish before checking these minimums. Failure exits 1 with
actual/required counts on stderr and no success JSON. Invalid CLI minimums exit 2.
Success adds only the supplied values under `requirements` in the JSON report,
alongside `page_audit`. Inputs and the producer manifest remain unchanged.
Omitting both flags preserves existing behavior and report shape.

The valid earlier 438-page run fails a 500-page requirement; the subsequent
500-page/five-host run passes. Requiring six delivered hosts fails that same
500-page run even though its allowlist contains six hosts. Volume/coverage checks
do not establish content quality or acceptance by the actual indexer.

Three additional scenarios cover inclusive boundaries, unused allowed hosts,
scheme/port grouping, empty/absent/corrupt corpora and invalid CLI/API minimums.
The verifier suite now contains 20 Python scenarios within its single CTest entry.
