# ReconFlow — Deterministic Evaluation Baseline

> Historical Day 4 baseline. Results and limitations are preserved as originally recorded. See the [Day 14 Experimental Evaluation](day14_evaluation_findings.md) for subsequent experiments.

## Experiment 1: Exact-ID Reconciliation

Date: December 19, 2026
Development Stage: Day 4
Matching Method: Exact Product ID
Dataset Type: Synthetic Development Dataset
Dataset Seed: 42

## Objective

Establish a reproducible baseline for evaluating future
document extraction, fuzzy matching, semantic matching
and AI-assisted reconciliation improvements.

## Dataset

| Entity | Count |
|---|---:|
| Suppliers | 20 |
| Products | 100 |
| Purchase orders | 300 |
| Purchase order items | 886 |
| Goods receipts | 270 |
| Goods receipt items | 794 |
| Invoices | 330 |
| Invoice items | 972 |

## Evaluation Methodology

Exception predictions are grouped by purchase order.

The predicted exception set is compared against the
ground-truth exception set for each scenario.

Product mappings are evaluated separately at the
invoice-line level.

Ground-truth labels are not used by the reconciliation
engine during prediction.

## Exception Detection Results

| Exception | TP | FP | FN | Precision | Recall | F1 |
|---|---:|---:|---:|---:|---:|---:|
| Quantity mismatch | 45 | 0 | 0 | 1.00 | 1.00 | 1.00 |
| Price mismatch | 45 | 0 | 0 | 1.00 | 1.00 | 1.00 |
| Missing receipt | 30 | 0 | 0 | 1.00 | 1.00 | 1.00 |
| Duplicate invoice | 30 | 0 | 0 | 1.00 | 1.00 | 1.00 |
| Unmatched product | 30 | 0 | 0 | 1.00 | 1.00 | 1.00 |

## Overall Results

| Metric | Result |
|---|---:|
| Exact-set accuracy | 100% |
| Reconciliation status accuracy | 100% |
| Micro precision | 100% |
| Micro recall | 100% |
| Micro F1 | 1.00 |
| Macro F1 | 1.00 |
| Correct product mappings | 942/972 |
| Product mapping accuracy | 96.91% |
| Missing predictions | 0 |
| Automated tests passed | 74/74 |

## Original Day 4 Experiment Plan

| Method | Exception Accuracy | Product Mapping Accuracy |
|---|---:|---:|
| Exact product ID | 100% | 96.91% |
| Normalized description | Pending | Pending |
| Fuzzy matching | Pending | Pending |
| Semantic matching | Pending | Pending |
| Hybrid matching | Pending | Pending |

Pending entries represent the original Day 4 development state, not the current implementation status.

Future methods must be compared using equivalent datasets
and input conditions.

## Limitations

- Controlled synthetic development dataset.
- Most scenarios contain one intentional discrepancy.
- Product identifiers are available in structured inputs.
- Product identification and PO authorization metrics
  are not yet separated.
- Financial discrepancy accuracy is not independently
  evaluated across the complete dataset.
- Results do not establish production performance.

## Reproduction Commands

    python -m scripts.run_reconciliation
    python -m scripts.evaluate_reconciliation
    python -m pytest tests -q