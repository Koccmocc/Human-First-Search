# Local E5 CPU embeddings

`retrieval.e5.E5Encoder` loads the pinned English E5-small-v2 model and produces
real normalized float32 vectors. [Vector storage](vector-storage.md) persists them;
exact cosine page search is available there. [Model choice and chunking](semantic-chunking.md) describe the
384-dimensional, 512-token, MIT-licensed baseline and its English-only scope.

## Install and prepare

Use standard CPython 3.11+ and an isolated environment, not Windows MinGW Python.
For Windows/Linux, install the CPU-only PyTorch wheel first, then the pinned
semantic requirements (substitute `Scripts/python.exe` for `bin/python` on Windows):

```sh
python -m venv build/semantic-venv
build/semantic-venv/bin/python -m pip install torch==2.15.0 --index-url https://download.pytorch.org/whl/cpu
build/semantic-venv/bin/python -m pip install -r retrieval/requirements-semantic.txt
```

The CPU runtime/model integration was tested locally on Windows x64 CPython
3.14.2. Other semantic runtime combinations remain unverified. The core CTest
suite still uses only Python's standard library and SQLite FTS5, without Torch.
The requirements pin direct inference dependencies; they are not a complete
transitive lockfile. Record installed versions when reproducing a run.

Download explicitly once, into a dedicated model cache:

```python
from retrieval import E5Encoder, download_e5

model_dir = download_e5("build/models/e5-small-v2")
encoder = E5Encoder(model_dir)
```

`download_e5` requests only the ten files listed in
[e5_model.json](../retrieval/e5_model.json), at revision
`ffb93f3bd4047442299a41ebb6fa998a38507c52`. An already verified copy is reused.
The SHA-256 values were checked against the author's Git/LFS blob identities
during preparation. A partial download cannot be loaded as a complete model;
checksum mismatches raise an error. Weights (~133 MB) and model card stay under
ignored local storage, not in Git.

`E5Encoder` verifies all artifacts before loading, uses safetensors, disables
remote model code and requires local files. Importing `retrieval` never loads
the optional libraries or contacts Hugging Face. Inference runs on CPU.
The [Sentence Transformers API](https://www.sbert.net/docs/package_reference/sentence_transformer/model.html)
documents these local-loading and encoding options.

## Encode queries and passages

```python
chunks = encoder.split(page["text"])
vectors = encoder.encode_passages([chunk.text for chunk in chunks], batch_size=16)
query_vector = encoder.encode_query("How can I undo a database transaction?")
scores = vectors @ query_vector
```

`encode_query` returns shape `(384,)`; `encode_passages` returns `(N, 384)`, or
`(0, 384)` for an empty sequence. The adapter adds `query: ` / `passage: ` once,
uses mean pooling including the prefix, and validates finite unit-length output.
Blank/nonstring inputs and invalid batch sizes are rejected. Passage encoding
expects already split text. The model's actual tokenizer counts every final
input with truncation disabled before inference; anything over 512 tokens raises
an error. A long query must be shortened rather than silently truncated.

`encoder.profile` returns detached configuration metadata; `encoder.fingerprint`
is its deterministic SHA-256. It includes artifact identities, normalization,
CPU/float32 backend, inference package versions, prefixes, chunking algorithm v2
and overlap. Changing overlap changes the fingerprint. This prepares cache
compatibility checks used by the persistent page/profile embedding store.

## Validation

The actual E5 tokenizer checked all 500 real corpus pages: 3849 exact source
chunks, each at most 512 tokens including prefix/specials. Raw/Transformers
token counts agreed; source SHA-256 stayed
`240dd2cfb46be2ea6746c703624b0caddbdbe7c6c5748febe646edee7a2c81fa`.
This exposed and fixed overlapping offsets caused by Hangul normalization.

Nine explicit real-model integration tests ran with `HF_HUB_OFFLINE=1`. They
check shapes/dtypes/norms, query/document prefixes, invalid/oversized inputs,
split passage encoding, configuration fingerprints, prepared-model reuse and
transactional persistence/reopen/page lifecycle behavior and persisted semantic page retrieval.
A small hand-chosen contrast ranked a database rollback passage above astronomy
and baking for an undo-transaction query. That is a sanity check, not a corpus
relevance benchmark or a measured improvement over BM25.

To reproduce, install the optional dependencies, prepare the model, set
`HFS_E5_MODEL_DIR` to its path and `HF_HUB_OFFLINE=1`, then run:

```sh
python -B -m unittest discover -s retrieval/integration -v
```

These nine tests are separate from the default CTest suite, which does not
download models. Next: corpus indexing orchestration and RRF orchestration/evaluation.
