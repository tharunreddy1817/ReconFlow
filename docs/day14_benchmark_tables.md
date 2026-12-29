# Day 14 — Benchmark Results

All evaluations use synthetic transactions.

## Document Extraction

| Quality | Scope | Documents | Normalized | Numeric | P95 (ms) |
| --- | --- | --- | --- | --- | --- |
| native | full | 900 | 100.00% | 100.00% | 18.00 |
| high | full | 30 | 93.33% | 100.00% | 37896.30 |
| medium | full | 30 | 36.67% | 37.29% | 34028.00 |
| low | full | 30 | 10.00% | 12.29% | 32733.80 |
| native | paired | 30 | 100.00% | 100.00% | 19.30 |
| high | paired | 30 | 93.33% | 100.00% | 37896.30 |
| medium | paired | 30 | 36.67% | 37.29% | 34028.00 |
| low | paired | 30 | 10.00% | 12.29% | 32733.80 |

## Product Matching

| Matcher | Precision | Recall | F1 | Unsafe | P95 (ms) |
| --- | --- | --- | --- | --- | --- |
| EXACT | 100.00% | 31.25% | 47.62% | 0 | 0.58 |
| FUZZY | 100.00% | 78.33% | 87.85% | 0 | 0.44 |
| SEMANTIC | 99.52% | 85.83% | 92.17% | 1 | 45.10 |
| HYBRID | 100.00% | 78.75% | 88.11% | 0 | 191.31 |

## Reconciliation Challenge

| Strategy | Correct | Reviews | Rejected | Accuracy |
| --- | --- | --- | --- | --- |
| EXACT | 114 | 0 | 267 | 29.92% |
| FUZZY | 316 | 47 | 18 | 82.94% |
| HYBRID | 343 | 38 | 0 | 90.03% |

## Agent Investigation

| Approach | Completed | Quality | Adjusted Quality | Critical Cases | P95 (ms) | Tokens | Cost (USD) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| DETERMINISTIC | 27/27 | 100.00% | 100.00% | 0 | 15.68 | 0 | 0.0000 |
| FIXED_CONTEXT_LLM | 24/27 | 96.02% | 85.35% | 1 | 10679.03 | 145661 | 0.0783 |
| TOOL_CALLING_AGENT | 21/27 | 96.23% | 74.85% | 2 | 11001.40 | 235246 | 0.1143 |

Agent quality scores use AI-assisted rubric assessment, not independent human evaluation.
