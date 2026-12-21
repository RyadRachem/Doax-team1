# CV ingestion and private exports

Run these commands from `Doax-team1\agentic` with the project environment active.

| Command | Result |
|---|---|
| `python -m scripts.ingest_cvs --dry-run` | Read file headers and hashes, check existing entries and estimate the work. No PDF parsing or writes. |
| `python -m scripts.ingest_cvs --limit 5 --export` | Extract or reuse the first five PDFs in sorted order and export a review sample. |
| `python -m scripts.ingest_cvs --export` | Process the whole folder and export this batch. |
| `python -m scripts.ingest_cvs` | Update the cache and record a run without generating export files. |
| `python -m scripts.extract_profiles --preview 4` | Inspect the fourth document directly from its PDF. |
| `python -m unittest discover -s tests/extraction` | Run the extraction tests with synthetic data. |

## How recovery works

Each completed file is committed separately in `data/extraction.sqlite3`. Run the same command again after an interruption. Each invocation has its own batch ID. It reads the files again to verify SHA-256 digests, reuses validated results for unchanged content and retries failures. The version includes local extraction source, parser dependencies and the draft schema. Groq previews never populate this cache.

A duplicate means the same file bytes were seen earlier in the run. This says nothing about whether two applications belong to the same person. The first occurrence supplies the profile. Each file has its own CSV summary row. Blank scans are reported as `needs_ocr`. An exit code of 1 indicates file failures. Inspect the report before using a partial export.

## Files and privacy

Each export goes into a new `data/exports/<batch_id>/` directory. The terminal prints the exact path.

- `profiles.jsonl` holds one validated local draft per unique, successfully processed PDF. Each line is a separate JSON object containing the digest, document language and profile.
- `summary.csv` contains per-file status and counts. File numbers reflect the sorted input for that run only.
- `import.jsonl` appears only when a backend mapping is supplied. It includes only mapped records.

The draft excludes the contact block. CV excerpts and work history can still identify someone. Keep this unencrypted local data private. The folder is ignored by Git. Removing a PDF does not erase prior snapshots or cache entries. Later exports include only the selected batch. A valid shape and exact quotations do not establish extraction accuracy.

## F5 local semantic index

Run these commands from `Doax-team1\agentic` in the existing environment. For a new checkout, install `requirements.txt` first.

1. Run `python -m scripts.download_embeddings` once to fetch and checksum the pinned [multilingual E5 small model](https://huggingface.co/intfloat/multilingual-e5-small) and tokenizer. This is the only model download step.
2. Run `python -m scripts.ingest_cvs` after a CV or extraction rule changes.
3. Run `python -m scripts.index_cvs --dry-run` to check the PDFs against the extraction cache without writing an index.
4. Run `python -m scripts.index_cvs` to synchronize the private staging collection. It reads the full current folder, checks exact quotations, splits selected sections by page into passages up to 360 characters and encodes each distinct passage locally. Chroma stores vectors and source metadata, including page and line references. Keep the original PDF for quoting. Filtering known sensitive lines is a heuristic. Treat the index as confidential.
5. Try `python -m scripts.demo_search "financial reporting at a bank"` or `python -m scripts.demo_search "cours de musique"`. The demo uses four fictional passages, a synthetic scope of three applications and an isolated temporary index. It returns the nearest passages even when relevance is low. Distances are not probabilities.
6. Run `python -m unittest discover -s tests/rag -v` to test the index. The multilingual test requires the model files.

The search method refuses to query staging. After backend integration use `python -m scripts.index_cvs --full-mapping data/application_map.csv` with the **complete authoritative mapping** in the format below. This synchronizes a separate linked collection and removes references absent from the supplied mapping. A five-row pilot must not replace a larger live mapping. The sync reuses identical staging vectors while keeping separate application and document IDs. Run synchronization offline. Individual batches are resumable, but a collection refresh is not one atomic transaction.

Only pass application IDs obtained from backend authorization for the active job to `VectorStore.search`. Never accept them directly from a chat message or frontend request. Empty scope returns zero matches. The storage layer applies the filter within Chroma.

## F6 hybrid CV search

Run the demo from `Doax-team1\agentic` with the environment active and the local E5 files installed. It creates five fictional PDFs and a temporary mapping, processes them with the extraction pipeline and searches four authorized applications. It makes no LLM requests. The fifth application is deliberately a strong match outside the test scope.

```cmd
python -m scripts.demo_hybrid
python -m scripts.demo_hybrid "banking dashboards" --skill "Power BI" --skill SQL
python -m unittest discover -s tests/rag -v
```

1. **Input.** The assistant supplies the question and explicit skill names. The demo recognizes known technology names when no `--skill` is supplied. Only server code may supply the verified application IDs for the user and job.
2. **Retrieval.** The internal `app.rag.hybrid.search_cvs` tool queries Chroma for meaning and SQLite FTS5 for keywords. Both apply the scope before their result limits. Reciprocal rank fusion combines the two passage lists. Each application keeps its strongest passage.
3. **Evidence.** The tool checks each requested skill across the indexed documents of each retrieved application. It returns one traceable example per skill when available, including the document ID, page, line ID and original quotation. A passage excerpt is cleaned text. The quotation preserves the original source line. Sensitive lines and partial lines are excluded from skill evidence by the indexing rules.
4. **Output.** Applications with more professional skill evidence appear first, followed by coverage of the remaining skills and passage relevance. A skill marked `met` has evidence classified as professional use. A `weak` result can be academic, training or a mention, including an uncertain statement. A `missing` result means no indexed evidence was found. Check the quotations before drawing conclusions. A skill on one page and a banking reference on another do not prove the skill was used in banking.

The result is a limited list for recruiter review. It cannot supply the total count in Ryad's manager briefing. Keep examples and quotes out of manager responses. Live authentication, job authorization and the recruiter adapter are still pending.

The existing offline `--full-mapping` command also rebuilds `data/<collection-name>.sqlite3` for linked searches. This private, unencrypted file contains cleaned passages and evidence. It requires SQLite with FTS5 and JSON support. Staging runs never build it. Use the matching Chroma collection and SQLite file together. A failed refresh disables hybrid search until a successful rerun. Keep readers offline during synchronization.

## F7 recruiter questions in English and French

Use the following commands from `Doax-team1\agentic`. The first shows the interpreted question without opening the CV index or loading model weights. The second searches the same five fictional CVs as F6. The third tests the interpreter by itself.

```cmd
python -X utf8 -m scripts.demo_hybrid "Au moins 2 ans d'expérience en Power BI, SQL souhaité, sans Java" --criteria-only
python -X utf8 -m scripts.demo_hybrid "Power BI required, SQL preferred, exclude Java"
python -m unittest discover -s tests/rag -p test_criteria.py -v
```

The demo uses local rules and the extraction vocabulary. It spends no LLM quota. Passing `--skill` explicitly still runs the original F6 search with the supplied skill list.

| Request | Interpretation |
|---|---|
| Power BI required | `must_have` evidence is considered first. Incomplete matches remain visible for review. |
| SQL preferred | `nice_to_have` is considered after required and unspecified skills. |
| Power BI | Priority stays unspecified. |
| Java not required | Ignore Java in this search. |
| Exclude Java | Remove Java from the search text and omit results with professional Java evidence. Weaker mentions are flagged for review. Missing evidence cannot prove absence. |
| 2 years of SQL | Require at least 24 months explicitly tied to professional SQL use for a `met` result. Unknown or insufficient duration stays `weak` when evidence exists. |
| 3 years of experience | Capture 36 months for manual review. Overall tenure is unavailable in the linked index and does not influence ordering. |

Skill duration uses the longest single explicit professional duration from the cited evidence. The current extractor recognizes forms such as `SQL (18 months)` and `SQL (18 mois)`. It never adds durations across projects or assumes an entire job was spent using a skill.

For integration, pass the recruiter's message to `app.rag.criteria.parse_criteria`. On `ClarificationNeeded`, ask the recruiter to clarify before searching. Otherwise, pass the returned `SearchCriteria` to `app.rag.hybrid.search_by_criteria` with the linked store, encoder, SQLite path and independently authorized application IDs. Surface any overall experience minimum as a manual check. The structured priority names align with Ryad's draft where applicable. Exclusions are search-specific.

These rules support common phrases with up to 12 recognized technologies and whole-number durations. Separate groups with commas or semicolons. Unknown terms can remain free text. Alternatives, ranges and conflicting priorities can require clarification. Review the criteria before relying on the results. The tool does not write hiring decisions or change applications.

## Backend pilot

Ask the backend team for the official allocation of PDFs to applications and documents. Record it in a private UTF-8 CSV at `data/application_map.csv` with this header.

```csv
document_sha256,application_id,document_id
```

Use the exact lowercase digest of each original PDF. Include one row per authorized application and document pair. Multiple pairs can reuse the same digest. Never infer IDs from file numbers. The backend must verify associations and access rights.

Run `python -m scripts.ingest_cvs --export --mapping data/application_map.csv`. This prepares a local [v1 proposal](../docs/candidate-import/README.md) for each linked pair. The command exports all selected drafts locally, but only mapped pairs appear in `import.jsonl`. Duplicate pairs, invalid IDs or a digest absent from the successful batch prevent publication. No records are sent. Review the draft against the original CV before any approved import.
