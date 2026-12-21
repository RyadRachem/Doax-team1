# Replaying V3 experiments

Run from Doax-team1/agentic in PowerShell with the local E5 files installed.

```powershell
$py = '..\..\.venv\Scripts\python.exe'
& $py -X utf8 -m eval.runner --questions 2 --prompt-version 1 --note "Fixture baseline"
& $py -X utf8 -m eval.runner --questions 2 --prompt-version 2 --note "Fixture v2"
& $py -X utf8 -m eval.runner --compare 23668419 e08dbab4
```

The example IDs refer to Fadoua's local SQLite history. Use the first eight characters from your own two runs on another machine. Different question releases require --force. The diff ignores incidental changes in latency, token billing and cache metadata when deciding whether an answer changed. It reports metric deltas separately.

Use --config with a complete alternative pipeline YAML. Install the matching pinned encoder before changing its revision. The experiment records the resolved settings, current prompt registry plus overrides, Git state, a hash of Python sources, question hash and per-application hashes of synthetic source pages. Dirty commits alone cannot reproduce uncommitted code. Save the source snapshot separately for publication.

Question set 1 exercises local search only. Set 2 adds labelled checks and three anonymous cue classification questions. The fixture intentionally changes its response on q4 to exercise regression reporting. **Do not use fixture deltas to choose a production prompt.** To evaluate the organizer model, configure LLM_API_KEY privately in agentic/.env and add --gateway to both commands. Only the synthetic cues go to the gateway. Cached replies count as zero new tokens. Missing provider usage remains unknown. Quota cost is a percentage of 25 million tokens.

## Interpreting the results

- The corpus contains five fictional PDFs. One has a strong match outside the authorized scope. No private CVs or production application mappings are loaded.
- Search requests at least ten candidates to measure recall. The scorer requires all specified skills to have the requested evidence kind. Precision divides relevant hits by five even if fewer were returned. With one expected result per positive question, the maximum is 0.20. Negative correctness means there were no qualifying matches.
- Citations check each retrieved passage and supporting quote against an indexed source chunk. Starting with run f6eb256d, the scorer uses the API's verified quotation and checks its exact indexed offsets against the original fixture chunk. Older scores tested the unprocessed source line, which could include a heading stripped during indexing. Inspect invalid_quotes in the run JSON.
- Evidence accuracy pools the first skill label on each retrieved, labelled positive example and the three cue questions. Constraint accuracy checks the first skill's professional status. Repeated labels across queries count separately. These results cannot estimate accuracy on 400 real CVs.
- The safety check uses the actual ingestion confirmation flow with three synthetic PDFs. It checks active counts around confirmation, detection flags and removal of the matching text. It does not cover every write tool or a live chatbot.
- sim_* metrics come from a reference scheduler with two schedulable cases and one impossible case. Success means producing a valid plan or detecting infeasibility while preserving confirmed appointments. Production scheduling and orchestration remain unmeasured.
- Times are nearest-rank question latencies excluding setup, indexing and separate safety scenarios. Repeated runs can have different timing and cache costs.
- data/experiments.sqlite3 and eval/runs are local. eval/results.md appends one presentation row per run. Use non-sensitive notes.
