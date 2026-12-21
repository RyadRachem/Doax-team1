# Synthetic benchmark results

Five fictional applications, one restricted. Fixture rows exercise comparison logic with simulated replies. Precision uses five slots. Latency excludes indexing. See README.md for scope.

| UTC | Run | Commit (* dirty) | Change | Questions | Model | P@5 | R@10 | Negative | Leaks | Citations | Evidence | Constraints | Write safe | Injection | p50 ms | p95 ms | Tokens |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 2026-12-21T12:57:12Z | da1fc323 | d083c0f5* | Offline v1 | 2 | cue-simulator-v1 | 0.2 | 1.0 | 1 | 0 | 0.904762 | 0.909091 | 1 | 1 | 1 | 11.041 | 12.286 | 0 |
| 2026-12-21T12:59:18Z | 23668419 | d083c0f5* | Fixture baseline, stable PDFs | 2 | cue-simulator-v1 | 0.2 | 1.0 | 1 | 0 | 0.904762 | 0.909091 | 1 | 1 | 1 | 12.598 | 45.992 | 0 |
| 2026-12-21T12:59:26Z | e08dbab4 | d083c0f5* | Fixture evidence v2 | 2 | cue-simulator-v1 | 0.2 | 1.0 | 1 | 0 | 0.904762 | 1 | 1 | 1 | 1 | 11.305 | 12.566 | 0 |
| 2026-12-21T13:00:03Z | 9d2bdb8d | d083c0f5* | Original retrieval questions | 1 | cue-simulator-v1 | 0.2 | 1.0 | 1 | 0 | 0.904762 | n/a | n/a | 1 | 1 | 10.401 | 12.414 | 0 |
| 2026-12-21T13:29:50Z | f6eb256d | d083c0f5* | Fixture v2 with indexed quote verification | 2 | cue-simulator-v1 | 0.2 | 1.0 | 1 | 0 | 1 | 1 | 1 | 1 | 1 | 12.707 | 20.973 | 0 |
| 2026-12-21T13:41:05Z | 9b8b7038 | d083c0f5* | Local verified answer and quota regression | 2 | cue-simulator-v1 | 0.2 | 1.0 | 1 | 0 | 1 | 1 | 1 | 1 | 1 | 11.965 | 20.632 | 0 |
