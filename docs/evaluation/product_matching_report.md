# ReconFlow — Product Matching Evaluation Report

> This report documents the original matching calibration and test evaluation. See the [Day 14 Experimental Evaluation](../day14_evaluation_findings.md) for subsequent reconciliation challenges and comparative findings.

## 1. Executive Summary

ReconFlow implements four product matching approaches to associate supplier invoice and goods receipt line items with authorized purchase order products:

- Deterministic exact matching
- Fuzzy string matching
- Semantic embedding matching
- Hybrid fuzzy-semantic matching

The matching subsystem was evaluated using 600 synthetic evaluation cases covering 12 categories of product description variations and matching safety scenarios.

Calibrated fuzzy matching was selected as the default reconciliation strategy because it achieved 100% observed precision, 78.33% recall, zero observed unsafe automatic matches and low execution latency on the held-out dataset.

The integration preserved the original financial reconciliation baseline across 300 ground-truth scenarios and 330 invoices.

## 2. Evaluation Objectives

The evaluation was designed to measure:

- Product identification accuracy.
- Robustness to variations in supplier descriptions.
- Unsafe automatic product acceptance.
- Matching ambiguity and manual review requirements.
- Execution latency.
- Preservation of deterministic financial reconciliation behavior.

## 3. Dataset Design

The evaluation dataset was generated from a synthetic catalog of 100 products.

| Dataset | Cases | Matchable | Nonmatchable |
|---|---:|---:|---:|
| Calibration | 240 | 160 | 80 |
| Held-out test | 360 | 240 | 120 |
| Total | 600 | 400 | 200 |

The dataset contains 12 evaluation categories:

1. Exact product ID
2. Exact description
3. Formatting variation
4. Typographical error
5. Word reordering
6. Abbreviation
7. Synonym
8. Additional words
9. Numeric identifier conflict
10. Ambiguous description
11. Unauthorized product ID
12. Unrelated product

The calibration and test datasets contain disjoint product IDs. Automated dataset integrity tests verify case separation, product separation, normalized input separation and category distributions.

## 4. Matching Approaches

### Exact Matching

Uses explicit product identifiers and normalized product descriptions. Conflicting identifiers, ambiguous products and incompatible units require manual review.

### Fuzzy Matching

Uses RapidFuzz to calculate weighted character and token similarity. Numeric conflicts, insufficient similarity and ambiguous candidate rankings prevent automatic acceptance.

### Semantic Matching

Uses the pretrained all-MiniLM-L6-v2 Sentence Transformer model to generate normalized product description embeddings. Cosine similarity measures semantic relatedness.

### Hybrid Matching

Combines fuzzy and semantic similarity using configurable weights. Automatic acceptance additionally requires agreement between the individual matchers and sufficient individual similarity scores.

All approximate benchmark strategies preserve exact matching safety decisions.

## 5. Calibration Methodology

Calibration was performed exclusively on the 240-case calibration dataset.

A grid search evaluated 180 configurations, representing 43,200 matching decisions.

Configuration selection prioritized:

1. Minimizing unsafe automatic acceptances.
2. Maximizing correct product matches.
3. Improving decision accuracy.
4. Reducing manual review requirements.
5. Avoiding unnecessary deviations from baseline parameters.

Embedding caching reduced repeated model inference during calibration.

### Selected Parameters

| Parameter | Baseline | Calibrated |
|---|---:|---:|
| Fuzzy acceptance threshold | 0.90 | 0.75 |
| Semantic acceptance threshold | 0.85 | 0.65 |
| Hybrid acceptance threshold | 0.85 | 0.75 |
| Hybrid fuzzy weight | 0.40 | 0.60 |
| Hybrid semantic weight | 0.60 | 0.40 |
| Ambiguity margin | 0.05 | 0.05 |
| Minimum individual hybrid score | 0.50 | 0.50 |

The calibrated configurations were frozen before held-out evaluation.

## 6. Held-Out Evaluation Results

The final evaluation used 360 cases, including 240 matchable and 120 nonmatchable cases.

| Strategy | Precision | Recall | F1 | Decision Accuracy |
|---|---:|---:|---:|---:|
| Exact | 100.00% | 31.25% | 47.62% | 54.17% |
| Fuzzy | 100.00% | 78.33% | 87.85% | 85.56% |
| Semantic | 99.52% | 85.83% | 92.17% | 90.83% |
| Hybrid | 100.00% | 78.75% | 88.11% | 85.83% |

![Matching performance](figures/matching_performance.png)

### Calibration Improvements

| Strategy | Baseline Recall | Calibrated Recall | Improvement |
|---|---:|---:|---:|
| Fuzzy | 48.33% | 78.33% | +30.00 pp |
| Semantic | 63.75% | 85.83% | +22.08 pp |
| Hybrid | 56.25% | 78.75% | +22.50 pp |

The calibrated fuzzy matcher correctly identified 72 additional products compared with its baseline configuration.

![Calibration improvement](figures/calibration_improvement.png)

## 7. Category-Level Performance

| Category | Exact | Fuzzy | Semantic | Hybrid |
|---|---:|---:|---:|---:|
| Exact ID | 100% | 100% | 100% | 100% |
| Exact description | 100% | 100% | 100% | 100% |
| Formatting variation | 50.00% | 80.00% | 100% | 86.67% |
| Typographical error | 0% | 100% | 53.33% | 83.33% |
| Word reordering | 0% | 100% | 100% | 100% |
| Abbreviation | 0% | 66.67% | 50.00% | 46.67% |
| Synonym | 0% | 16.67% | 83.33% | 33.33% |
| Additional words | 0% | 63.33% | 100% | 80.00% |

![Category performance](figures/category_performance.png)

Fuzzy matching demonstrated strong robustness to typographical errors and word reordering.

Semantic matching demonstrated stronger performance on synonyms and descriptions containing additional words.

The hybrid matcher's conservative agreement requirements limited its recall in categories where the individual matchers disagreed.

## 8. Safety Evaluation

| Strategy | Correct Matches | Missed Matches | Unsafe Acceptances |
|---|---:|---:|---:|
| Exact | 75 | 165 | 0 |
| Fuzzy | 188 | 52 | 0 |
| Semantic | 206 | 34 | 1 |
| Hybrid | 189 | 51 | 0 |

![Matching safety](figures/matching_safety.png)

All four strategies correctly classified the 120 nonmatchable test cases.

However, semantic matching incorrectly accepted a different product in a matchable synonym case.

Case TEST-SYNONYM-015 expected product PRD-025 but automatically selected PRD-091 with a similarity score of approximately 0.6931.

This illustrates that semantic similarity does not guarantee commercial product identity.

Zero observed unsafe acceptances in a finite synthetic evaluation should not be interpreted as a guarantee of production safety.

### 8.1 Unsafe Semantic Matching Case Study

**Case ID:** TEST-SYNONYM-015

The supplier description "Nova pointing device" represented the canonical product PRD-025 (Nova Mouse). The semantic matcher incorrectly associated the description with PRD-091 (Nova Monitor).

The candidate catalog contained:

| Product ID | Product Description |
|---|---|
| PRD-025 | Nova Mouse |
| PRD-091 | Nova Monitor |
| PRD-008 | Nova Webcam |
| PRD-041 | Vertex Headphones |
| PRD-001 | Orion Headphones |

The calibrated strategies produced the following results:

| Strategy | Similarity | Decision | Unsafe Acceptance |
|---|---:|---|---|
| Fuzzy | 0.4610 | UNMATCHED | No |
| Semantic | 0.6931 | MATCHED | Yes |
| Hybrid | 0.5472 | UNMATCHED | No |

The semantic similarity score exceeded the calibrated acceptance threshold of 0.65, resulting in an incorrect automatic product association.

The fuzzy and hybrid strategies rejected the query because their similarity scores were below their respective review thresholds.

Although neither strategy recovered the correct product, both avoided an unsafe automatic association.

This failure demonstrates the distinction between semantic relatedness and commercial product identity. Shared brand names and related product categories may contribute to misleading semantic similarity, although the precise cause has not been established.

No thresholds or matching rules were modified using this held-out test case.

The result supports the decision to exclude unrestricted semantic-only matching from the current reconciliation strategy.

## 9. Latency Evaluation

| Strategy | Average Latency |
|---|---:|
| Exact | 0.198 ms |
| Fuzzy | 0.172 ms |
| Semantic | 21.253 ms |
| Hybrid | 63.419 ms |

![Matching latency](figures/matching_latency.png)

Fuzzy matching achieved substantially lower measured latency than embedding-based approaches.

These measurements are specific to the recorded local benchmark environment and include per-case matcher construction and catalog processing. They should not be interpreted as universal production latency guarantees.

## 10. Production Strategy Selection

Calibrated fuzzy matching was selected as the default reconciliation strategy.

Although semantic matching achieved the highest recall and F1 score, its incorrect automatic product acceptance makes unrestricted semantic-only reconciliation unsuitable for the current safety policy.

Hybrid matching achieved one additional correct product match compared with fuzzy matching, but required more manual reviews and substantially higher measured latency.

ReconFlow supports configurable exact, fuzzy and hybrid matching strategies. Semantic-only matching remains available for experimentation.

## 11. Financial Regression Evaluation

The selected strategy was integrated into the existing purchase-order-scoped product resolver.

| Metric | Result |
|---|---:|
| Invoices processed | 330 |
| Ground-truth scenarios | 300 |
| Correct exception scenarios | 300 |
| Exception detection accuracy | 100% |
| Reconciliation status accuracy | 100% |
| Exception detection micro F1 | 100% |
| Matched invoices | 120 |
| Exception invoices | 180 |
| Review-required invoices | 30 |
| Aggregate known disputed amount | $1,121,867.41 |
| Invoices with unknown financial impact | 30 |

The original deterministic reconciliation results were preserved.

Product mapping evaluation reported 942 correct mappings out of 972 labelled items, corresponding to 96.91% accuracy.

### 11.1 Unresolved Product Mapping Audit

The original product mapping evaluator reported 942 correct mappings out of 972 labelled invoice items, corresponding to 96.91% product mapping accuracy.

A subsequent audit investigated all 30 incorrect mappings.

| Audit Metric | Result |
|---|---:|
| Total labelled items | 972 |
| Correct product mappings | 942 |
| Incorrect mappings under original metric | 30 |
| Intentional safety rejections | 30 |
| Unexplained mappings | 0 |
| Missing prediction records | 0 |
| Unlabelled prediction items | 0 |

All 30 unresolved mappings corresponded to intentionally injected unmatched-product scenarios.

Each rejected item had an UNMATCHED status, an associated UNMATCHED_PRODUCT exception and the following recorded matching reason:

> Provided product ID is not authorized by the purchase order.

The audit accounted for all 972 labelled items through either correct product mappings or intentional safety rejections.

The original 96.91% product mapping accuracy is retained to preserve the established evaluation methodology.

These findings demonstrate that the reconciliation engine respects purchase order authorization constraints rather than forcing approximate product associations.

The audit is based on ground-truth scenario labels, line-level reconciliation results and recorded matching reasons. It does not independently verify purchase order membership through a separate database query.

### Reproducing the Audit

Run:

`python -m scripts.audit_unresolved_mappings`

The machine-readable audit report is saved to:

`data/results/matching/unresolved_mapping_audit.json`

## 12. Limitations

- The dataset is synthetic and does not establish real-world supplier performance.
- Calibration and test cases use related generation templates despite product ID separation.
- Similarity scores are not calibrated probabilities.
- General-purpose sentence embeddings may confuse commercially distinct products.
- The hybrid agreement policy may reject otherwise valid matches.
- The evaluation does not cover all possible product identifiers, packaging variations or unit conversions.
- The held-out results informed final strategy selection. An additional independent validation dataset is required for an unbiased assessment of the selected deployment strategy.
- The benchmark evaluates structured product descriptions rather than the complete OCR-to-reconciliation workflow.

## 13. Future Improvements

- Collect representative real-world supplier descriptions.
- Develop domain-specific abbreviation and synonym dictionaries.
- Incorporate structured product attributes and manufacturer identifiers.
- Introduce authorization-aware evaluation metrics.
- Evaluate selective semantic fallback policies.
- Optimize embedding reuse across reconciliation requests.
- Conduct independent end-to-end OCR and reconciliation evaluation.

## 14. Conclusion

ReconFlow combines deterministic financial reconciliation with configurable intelligent product matching.

The evaluation demonstrates that calibration substantially improves matching coverage while conservative acceptance policies help reduce unsafe product associations.

The selected fuzzy strategy provides a practical balance between matching accuracy, observed safety and computational efficiency for the current MVP.