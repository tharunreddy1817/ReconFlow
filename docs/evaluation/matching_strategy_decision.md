# ADR-001 — Default Product Matching Strategy

## Status

Accepted for the current MVP, subject to independent real-world validation.

## Context

ReconFlow requires reliable product identification across purchase orders, goods receipts and supplier invoices.

Incorrect automatic product associations may cause inaccurate quantity calculations, financial discrepancy calculations and reconciliation decisions.

Four matching approaches were evaluated using separate calibration and held-out synthetic datasets.

## Decision

Use calibrated fuzzy matching as the default product matching strategy, preceded by deterministic exact matching.

Support configurable exact-only and hybrid matching alternatives.

Do not expose semantic-only matching as an automatic reconciliation strategy under the current safety policy.

## Selected Configuration

- Strategy: FUZZY
- Acceptance threshold: 0.75
- Review threshold: 0.65
- Ambiguity margin: 0.05
- Maximum returned candidates: 5

## Alternatives Considered

### Exact-Only Matching

Advantages:

- Deterministic and computationally inexpensive.
- Zero observed unsafe matches.

Disadvantages:

- Only 31.25% recall on the held-out evaluation.
- Limited robustness to supplier description variations.

### Fuzzy Matching

Advantages:

- 100% observed precision.
- 78.33% recall.
- Zero observed unsafe automatic matches.
- Average measured latency of 0.172 ms.
- No embedding model inference required.

Disadvantages:

- Limited synonym understanding.
- Lower recall for abbreviations and additional words.

### Semantic Matching

Advantages:

- Highest held-out recall of 85.83%.
- Strong performance on synonyms and additional words.

Disadvantages:

- One incorrect automatic product acceptance.
- Requires pretrained model inference.
- Higher computational latency.
- Semantic relatedness does not establish product identity.

### Hybrid Matching

Advantages:

- Zero observed unsafe automatic matches.
- 78.75% recall.
- Combines lexical and semantic evidence.

Disadvantages:

- Only one additional correct match compared with fuzzy matching.
- 132 manual reviews compared with 108 for fuzzy matching.
- Substantially higher measured latency.
- Conservative agreement requirements reduce matching coverage.

## Consequences

The default strategy prioritizes observed safety, computational efficiency and predictable reconciliation behavior over maximum matching recall.

Uncertain matches are routed to manual review instead of forcing automatic product associations.

Hybrid matching remains available for future experimentation and deployments where semantic evidence provides sufficient additional value.

The matching subsystem remains independent of deterministic quantity, price and financial validation rules.

## Validation

The selected default strategy preserved the original reconciliation baseline:

- 300 of 300 exception scenarios correctly identified.
- 100% reconciliation status accuracy.
- 330 invoices processed.
- Aggregate known disputed amount unchanged at $1,121,867.41.

Automated tests cover matching algorithms, strategy configuration, reconciliation integration, evaluation metrics and dataset integrity.

## Implementation Note

### Production Configuration Integration

The production matching strategy is configured through `config/matching/production.json`.

The reconciliation CLI loads this configuration by default and supports overriding the configuration path using the `--matching-config` argument.

The reconciliation evaluation and unresolved-mapping audit scripts also load the production configuration, ensuring consistency between runtime behavior and financial regression evaluation.

Configuration values are validated using Pydantic and propagated through the reconciliation engine to the purchase order product resolver.

Direct Python callers can supply a `MatchingConfig` instance explicitly or rely on application defaults.

Missing or invalid configuration files produce explicit errors rather than silently selecting an alternative configuration.

Following production configuration integration, all 417 automated tests passed. Financial regression evaluation preserved the expected exception detection results across all 300 synthetic reconciliation scenarios, and the unresolved-mapping audit identified zero unexplained incorrect mappings.

## Reconsideration Criteria

Revisit this decision when:

- Representative real-world evaluation data becomes available.
- Semantic matching safety improves.
- Hybrid matching demonstrates meaningful additional coverage.
- Embedding inference costs decrease.
- Structured product attributes become available.
- Independent validation supports a different strategy.