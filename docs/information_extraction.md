# Structured Information Extraction

## Overview

ReconFlow implements a structured information extraction pipeline that converts financial documents into validated transaction objects suitable for three-way reconciliation.

The pipeline supports purchase orders, goods receipts and supplier invoices extracted from native PDFs and scanned documents.

## Processing Pipeline

1. Extract document text using PyMuPDF or PaddleOCR.
2. Classify the document using weighted keyword matching.
3. Extract required document-level header fields.
4. Detect and reconstruct line-item tables.
5. Convert quantities, dates and monetary values into appropriate data types.
6. Generate deterministic internal line-item identifiers.
7. Validate structured transactions using Pydantic.
8. Return the transaction, extraction metadata and processing status.

## Components

| Component | Responsibility |
|---|---|
| normalizer.py | Text and whitespace normalization |
| classifier.py | Weighted document type classification |
| header_extractor.py | Header extraction and field conversion |
| line_item_extractor.py | Native and OCR table reconstruction |
| converter.py | Pydantic transaction conversion |
| pipeline.py | End-to-end processing and batch execution |

## Document Classification

Documents are classified into four categories:

- PURCHASE_ORDER
- GOODS_RECEIPT
- INVOICE
- UNKNOWN

Classification uses weighted keyword matching with minimum score and ambiguity thresholds.

## Header Extraction

Regular expressions identify labeled document fields. Extracted dates are converted into date objects, and monetary values are converted into integer cents using Decimal arithmetic.

Missing or conflicting required fields produce explicit extraction errors.

## Line-Item Extraction

Native PDF tables are parsed using row-based regular expressions.

Scanned documents use cell-based reconstruction to convert OCR text into complete line-item rows.

The extraction system supports:

- Wrapped product descriptions.
- Optional product identifiers for invoices and goods receipts.
- Repeated table headers.
- Monetary values containing thousands separators.
- Document-specific quantity fields.

Extracted financial discrepancies are preserved rather than automatically corrected.

## Structured Conversion

Extracted information is converted into existing PurchaseOrder, GoodsReceipt and Invoice Pydantic models.

Internal line-item identifiers are generated deterministically using document identifiers and row positions.

Structural validation is intentionally separated from financial reconciliation.

## Pipeline Error Handling

The pipeline reports failures at the following stages:

- DOCUMENT_PROCESSING
- CLASSIFICATION
- HEADER_EXTRACTION
- LINE_ITEM_EXTRACTION
- CONVERSION

Batch processing isolates individual document failures so that remaining documents can continue processing.

## Evaluation Methodology

Extracted transactions are compared against the original synthetic JSON records.

Evaluation metrics include:

- Document classification accuracy.
- Header field accuracy.
- Line-item field accuracy.
- Line-item count accuracy.
- Pydantic conversion success rate.
- Strict document accuracy.
- Whitespace-normalized document accuracy.
- Average processing time.
- Evaluation coverage.

Generated internal line-item identifiers are excluded from accuracy comparisons because they are not present in source documents.

## Historical Native PDF Baseline

| Metric | Result |
|---|---:|
| Documents evaluated | 900 |
| Classification accuracy | 100.00% |
| Header field accuracy | 100.00% |
| Line-item field accuracy | 99.43% |
| Line-item count accuracy | 99.78% |
| Conversion success rate | 99.78% |
| Strict document accuracy | 96.00% |
| Average processing time | 0.0097 seconds |
| Evaluation coverage | 100.00% |

The baseline identified 34 whitespace-only mismatches and two wrapped-description extraction failures.

Subsequent improvements introduced description continuation handling, OCR cell reconstruction and whitespace-normalized evaluation.

For the latest extraction benchmarks, including native PDFs and three scan-quality levels, see [Day 14 Benchmark Tables](day14_benchmark_tables.md).

## Usage

Process a single document:

```bash
python -m scripts.process_document data/documents/native/INV-00001.pdf
```

Export structured extraction results:

```bash
python -m scripts.process_document data/documents/native/INV-00001.pdf --output data/results/extraction/sample_invoice.json
```

Evaluate native document extraction:

```bash
python -m scripts.evaluate_extraction --name native_improved
```

Evaluate scanned documents:

```bash
python -m scripts.evaluate_extraction --directory data/documents/scanned/high --name high_improved
```

## Current Limitations

- Extraction rules are designed primarily around the supported synthetic document templates.
- OCR recognition errors can affect extracted values.
- OCR table reconstruction assumes reasonably consistent cell ordering.
- Native wrapped-description reconstruction relies on indentation heuristics.
- Batch processing is sequential.
- Successful structural validation does not guarantee financial correctness.
- Synthetic dataset performance does not establish real-world extraction accuracy.

## Future Improvements

- Bounding-box-based table reconstruction.
- Support for additional supplier document layouts.
- Confidence-aware extraction and human review.
- Automated exception investigation.

## Integration and Validation Boundaries

The extraction pipeline returns structured transaction objects,
processing metadata and explicit failure information.

The ingestion service manages persistence, duplicate detection
and ingestion history. Financial reconciliation is performed
separately from extraction.

OCR confidence reflects recognition confidence, not verified
financial correctness. Matching scores are similarity measures,
not calibrated probabilities of product identity.

Successful extraction does not establish that an invoice is
financially valid or authorized for payment.

See [Service Layer](service_layer.md) and
[Business Rules](business_rules.md) for downstream processing.
