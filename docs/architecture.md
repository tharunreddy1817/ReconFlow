# ReconFlow — System Architecture

## 1. Overview

ReconFlow is an intelligent accounts payable reconciliation system designed to automate three-way matching between purchase orders, goods receipts and supplier invoices.

The system combines document processing, structured information extraction, approximate product matching and deterministic financial reconciliation to identify discrepancies and support evidence-based human review.

The architecture separates probabilistic product identification from deterministic financial calculations to reduce the risk of incorrect financial decisions.

## 2. Architectural Principles

- **Modularity:** Document processing, information extraction, product matching and reconciliation are independent components.
- **Deterministic financial logic:** Financial discrepancies are calculated using explicit business rules.
- **Safety-first matching:** Uncertain product mappings are rejected or routed for manual review.
- **Purchase order authorization:** Candidate products are restricted to the associated purchase order.
- **Explainability:** Matching decisions retain methods, confidence scores, reasons and candidate evidence.
- **Configurability:** Matching strategies and thresholds can be configured without modifying reconciliation logic.
- **Reproducibility:** Synthetic datasets, evaluation scripts, configuration files and automated tests support repeatable experiments.
- **Human oversight:** Reconciliation results support review rather than autonomous payment authorization.

## 3. High-Level Architecture

```mermaid
flowchart TD
    User[Accounts Payable User]

    subgraph Presentation
        UI[Streamlit Dashboard]
        Client[REST API Client]
        UI --> Client
    end

    subgraph Backend
        API[FastAPI REST API]
        Ingest[Ingestion Service]
        Recon[Reconciliation Service]
        Investigate[Investigation Service]

        API --> Ingest
        API --> Recon
        API --> Investigate
    end

    subgraph DocumentUnderstanding[Document Understanding]
        PDF[Native PDF Extraction]
        OCR[OCR Extraction]
        IE[Structured Information Extraction]
        Validate[Pydantic Validation]

        PDF --> IE
        OCR --> IE
        IE --> Validate
    end

    subgraph FinancialEngine[Deterministic Financial Engine]
        Match[PO-Scoped Product Matching]
        Rules[Three-Way Reconciliation]
        Result[Exceptions and Financial Evidence]

        Match --> Rules
        Rules --> Result
    end

    subgraph Investigation[AI Investigation and Review]
        Agent[Bounded Investigation Agent]
        Tools[Scoped Read-Only Tools]
        Provider[Mock or OpenAI Provider]
        Report[Report and Policy Validation]
        Review[Human Review Workflow]

        Agent <--> Provider
        Agent <--> Tools
        Agent --> Report
    end

    subgraph Persistence
        Repo[Database Repositories]
        DB[(SQLite Database)]
        Repo <--> DB
    end

    User --> UI
    Client <--> API

    Ingest --> PDF
    Ingest --> OCR
    Validate --> Ingest
    Ingest <--> Repo

    Recon --> Match
    Result --> Recon
    Recon <--> Repo

    Investigate --> Agent
    Tools --> Repo
    Report --> Investigate
    Investigate --> Review
    Investigate <--> Repo
```

The diagram represents the logical relationships between implemented components. Individual processing stages currently operate through Python modules and scripts rather than a unified application interface.

## 4. Application Structure

| Module | Responsibility |
|---|---|
| `app/schemas/` | Validated financial entities and processing results |
| `app/database/` | SQLite connections and data persistence |
| `app/document_processing/` | Native PDF extraction and OCR |
| `app/information_extraction/` | Document classification and structured field extraction |
| `app/matching/` | Exact, fuzzy, semantic and hybrid product matching |
| `app/reconciliation/` | Three-way matching and financial discrepancy detection |
| `app/evaluation/` | Matching evaluation schemas, metrics and benchmark execution |
| `config/matching/` | Baseline, calibrated and production matching configurations |
| `scripts/` | Data generation, reconciliation, calibration and evaluation workflows |
| `tests/` | Automated unit and integration tests |

## 5. Data Model and Persistence

ReconFlow represents financial transactions using Pydantic models and stores structured records in SQLite.

### 5.1 Core Entities

- Supplier
- Product
- PurchaseOrder
- PurchaseOrderItem
- GoodsReceipt
- GoodsReceiptItem
- Invoice
- InvoiceItem

### 5.2 Entity Relationships

```mermaid
erDiagram
    SUPPLIER ||--o{ PURCHASE_ORDER : supplies
    SUPPLIER ||--o{ INVOICE : issues
    PURCHASE_ORDER ||--|{ PURCHASE_ORDER_ITEM : contains
    PURCHASE_ORDER ||--o{ GOODS_RECEIPT : receives
    PURCHASE_ORDER ||--o{ INVOICE : billed_by
    GOODS_RECEIPT ||--|{ GOODS_RECEIPT_ITEM : contains
    INVOICE ||--|{ INVOICE_ITEM : contains
    PRODUCT ||--o{ PURCHASE_ORDER_ITEM : identifies
    PRODUCT o|--o{ GOODS_RECEIPT_ITEM : references
    PRODUCT o|--o{ INVOICE_ITEM : references
```

This diagram describes logical business relationships rather than the exact database foreign-key definitions.

Receipt and invoice line items may contain missing or unauthorized product identifiers. The reconciliation system must detect and handle these conditions instead of assuming that all incoming identifiers are valid.

### 5.3 Financial Representation

Monetary amounts are represented using integer cents to avoid floating-point rounding errors during financial calculations.

Pydantic schemas validate required fields, non-negative quantities, monetary values and structured entity relationships where applicable.

## 6. Document Processing

The document processing layer converts financial documents into extracted text and structured extraction results.

### 6.1 Native PDF Extraction

**Module:** `app/document_processing/pdf_extractor.py`

Native PDF documents are processed using PyMuPDF to extract embedded textual content.

Native extraction avoids unnecessary OCR when usable document text is available.

### 6.2 OCR Extraction

**Module:** `app/document_processing/ocr_extractor.py`

Scanned documents and images are processed using PaddleOCR.

The OCR pipeline uses image processing and pretrained recognition models to extract text from documents without a usable embedded text layer.

### 6.3 Extraction Coordination

**Module:** `app/document_processing/extractor.py`

The extraction coordinator provides an entry point for document processing and selects the appropriate extraction path.

Extraction results are represented using schemas defined in `app/schemas/extraction.py`.

## 7. Structured Information Extraction

The information extraction layer converts extracted document text into validated financial entities.

```mermaid
flowchart TD
    A[Extracted Document Text] --> B[Text Normalization]
    B --> C[Document Classification]
    C --> D[Header Extraction]
    D --> E[Line Item Extraction]
    E --> F[Schema Conversion]
    F --> G[Validated Financial Entity]
    C -. Failure .-> H[Structured Extraction Failure]
    D -. Failure .-> H
    E -. Failure .-> H
    F -. Failure .-> H
```

| Module | Responsibility |
|---|---|
| `normalizer.py` | Normalize extracted document text |
| `classifier.py` | Identify document type |
| `header_extractor.py` | Extract document identifiers and header fields |
| `line_item_extractor.py` | Extract product descriptions, quantities and prices |
| `converter.py` | Convert extracted information into financial schemas |
| `pipeline.py` | Coordinate extraction stages and report failures |

Supported document types include purchase orders, goods receipts and supplier invoices.

See [Information Extraction](information_extraction.md) and [Document Fields](document_fields.md) for additional details.

## 8. Product Matching Architecture

Product matching resolves inconsistent product descriptions and identifiers across financial documents.

The matching subsystem is implemented in `app/matching/`.

### 8.1 Normalization

**Module:** `normalizer.py`

Normalization reduces superficial differences between product descriptions.

Supported transformations include:

- Unicode normalization.
- Case normalization.
- Whitespace normalization.
- Selected punctuation normalization.
- Product identifier normalization.
- Unit-of-measure normalization.
- Selected domain-specific abbreviation expansion.

Normalization improves consistency while preserving information needed to distinguish products.

### 8.2 Exact Matching

**Module:** `exact_matcher.py`

Exact matching attempts to resolve products using authorized product identifiers or normalized descriptions.

Explicit identifiers receive additional validation to prevent conflicting descriptions or numerical attributes from being silently accepted.

An unauthorized explicit identifier must not be automatically replaced with another product through approximate matching.

### 8.3 Fuzzy Matching

**Module:** `fuzzy_matcher.py`

Fuzzy matching uses RapidFuzz to compare product descriptions.

The similarity score combines:

- Character-based similarity.
- Token-sort similarity.
- Token-set similarity.

This approach handles typographical errors, formatting differences and word reordering.

Fuzzy matching is the default approximate matching strategy for the MVP.

### 8.4 Semantic Matching

**Module:** `semantic_matcher.py`

Semantic matching uses the pretrained `all-MiniLM-L6-v2` sentence-transformer model to encode product descriptions into numerical embeddings.

Normalized embeddings are compared using cosine similarity.

Semantic matching is useful for identifying descriptions with related meanings despite limited lexical overlap.

Standalone semantic matching is available for evaluation but is not enabled as an independent automatic reconciliation strategy.

### 8.5 Hybrid Matching

**Module:** `hybrid_matcher.py`

Hybrid matching combines fuzzy and semantic similarity scores.

The calibrated hybrid configuration uses:

- Fuzzy similarity weight: 0.60.
- Semantic similarity weight: 0.40.

Additional safety checks consider individual matcher scores, candidate agreement, ambiguity and numerical conflicts.

Hybrid matching remains available as an optional reconciliation strategy.

### 8.6 Configurable Matching

**Modules:** `config.py`, `strategy.py`

The configurable matching layer supports three runtime strategies:

- EXACT
- FUZZY
- HYBRID

All strategies prioritize exact matching before attempting approximate matching where permitted.

```mermaid
flowchart TD
    A[Product Description and Identifier] --> B[PO-Scoped Candidate Catalog]
    B --> C[Exact Matcher]
    C --> D{Exact Matching Result}
    D -->|Accepted| E[MATCHED]
    D -->|Identifier Conflict or Ambiguity| F[REVIEW REQUIRED or UNMATCHED]
    D -->|Eligible for Approximate Matching| G{Configured Strategy}
    G -->|EXACT| H[UNMATCHED]
    G -->|FUZZY| I[Fuzzy Matcher]
    G -->|HYBRID| J[Hybrid Matcher]
    I --> K[Threshold and Safety Checks]
    J --> K
    K -->|Accepted| E
    K -->|Uncertain| L[REVIEW REQUIRED]
    K -->|Rejected| H
```

## 9. Purchase Order Product Resolver

**Module:** `app/reconciliation/product_resolver.py`

The purchase order product resolver connects the product matching subsystem with the financial reconciliation engine.

Its responsibilities include:

1. Constructing a candidate product catalog from the associated purchase order.
2. Initializing the configured matching strategy.
3. Resolving invoice, receipt and historical invoice line items.
4. Caching repeated matching requests within the reconciliation context.
5. Preserving matching evidence and decision reasons.
6. Handling matching failures conservatively.

Restricting the candidate catalog to the purchase order prevents the matcher from selecting unrelated products solely because their descriptions are similar.

## 10. Matching Safety Mechanisms

| Mechanism | Purpose |
|---|---|
| PO-scoped candidate catalog | Restrict matching to authorized products |
| Explicit identifier validation | Reject unauthorized product identifiers |
| Unit-of-measure checks | Avoid incompatible product mappings |
| Numerical conflict detection | Distinguish products with conflicting numerical attributes |
| Minimum similarity thresholds | Reject weak approximate matches |
| Ambiguity margins | Avoid automatic selection between similarly ranked candidates |
| Hybrid agreement checks | Require consistency between matching approaches |
| Manual review decisions | Preserve uncertain cases for human investigation |
| Matching evidence | Explain why a product was accepted or rejected |

Matching confidence values are similarity-based scores, not calibrated probabilities of correctness.

A high similarity score alone is insufficient to authorize a financial transaction.

## 11. Three-Way Reconciliation Engine

The reconciliation engine is implemented in `app/reconciliation/`.

### 11.1 Reconciliation Process

```mermaid
flowchart TD
    A[Purchase Orders, Goods Receipts and Invoices] --> B[Document Ingestion]
    B --> C[PDF Extraction or OCR]
    C --> D[Structured Extraction and Validation]

    D --> E{Valid financial entity?}
    E -->|No| F[Record ingestion failure]
    E -->|Yes| G[Duplicate and Conflict Checks]

    G -->|New entity| H[Persist financial records]
    G -->|Duplicate or conflict| I[Record ingestion outcome]

    H --> J[(SQLite Database)]
    J --> K[Single or Batch Reconciliation]

    K --> L[Retrieve Invoice, PO, Receipts and History]
    L --> M[PO-Scoped Product Resolution]
    M --> N[Aggregate Quantities and Previous Billing]
    N --> O[Apply Deterministic Financial Rules]
    O --> P[Calculate Financial Impact]
    P --> Q{Reconciliation Status}

    Q --> R[MATCHED]
    Q --> S[EXCEPTION]
    Q --> T[REVIEW_REQUIRED]

    R --> U[Persist Reconciliation Result]
    S --> U
    T --> U

    U --> V[Dashboard and Audit History]
    V --> W{Investigation eligible?}

    W -->|Yes| X[Optional AI Investigation]
    W -->|No| Y[Display Reconciliation Result]

    X --> Z[Report Validation and Human Review]
```

### 11.2 Reconciliation Rules

The engine detects five primary discrepancy categories:

| Exception | Description |
|---|---|
| QUANTITY_MISMATCH | Invoice quantity exceeds the quantity supported by available transaction evidence |
| PRICE_MISMATCH | Invoice unit price differs from the purchase order unit price |
| MISSING_RECEIPT | Required goods receipt evidence is missing |
| DUPLICATE_INVOICE | An invoice is identified as a duplicate |
| UNMATCHED_PRODUCT | An invoice product cannot be authorized or resolved against the purchase order |

See [Business Rules](business_rules.md) for detailed rule definitions.

### 11.3 Module Responsibilities

| Module | Responsibility |
|---|---|
| `engine.py` | Coordinate reconciliation and construct results |
| `matcher.py` | Resolve line items against purchase order items |
| `product_resolver.py` | Manage configurable product matching |
| `rules.py` | Implement financial discrepancy rules |
| `calculations.py` | Perform deterministic financial calculations |

### 11.4 Reconciliation Results

The reconciliation engine returns structured results containing:

- Invoice and purchase order identifiers.
- Reconciliation status.
- Matched line items.
- Matching methods and confidence scores.
- Matching candidates and decision reasons.
- Financial exceptions.
- Validation issues.
- Supporting document evidence.
- Recommended actions.
- Disputed financial amounts when calculable.
- Review status.

Supported reconciliation statuses are MATCHED, EXCEPTION and REVIEW_REQUIRED.

When unresolved validation issues prevent reliable financial calculations, the disputed amount may remain unknown rather than being represented as a misleading zero.

## 12. Runtime Configuration

Production matching configuration is stored in:

`config/matching/production.json`

The reconciliation CLI loads this configuration by default.

| Parameter | Production value |
|---|---|
| Strategy | FUZZY |
| Fuzzy match threshold | 0.75 |
| Fuzzy review threshold | 0.65 |
| Ambiguity margin | 0.05 |
| Top candidates | 5 |

The CLI supports explicit configuration selection:

```powershell
python -m scripts.run_reconciliation --matching-config config/matching/production.json
```

Configuration is validated using Pydantic before being passed into the reconciliation engine.

The reconciliation evaluation and unresolved-mapping audit scripts also load the production configuration.

Direct Python callers may supply a matching configuration explicitly or use the application defaults.

See [Matching Strategy Decision](evaluation/matching_strategy_decision.md) for the experimental evidence supporting the production strategy.

## 13. Evaluation Architecture

The evaluation subsystem measures matching quality, financial correctness and matching safety.

```mermaid
flowchart TD
    A[Synthetic Product Catalog] --> B[Matching Dataset Generator]
    B --> C[Calibration Dataset]
    B --> D[Held-Out Test Dataset]
    C --> E[Baseline Evaluation]
    E --> F[Threshold and Weight Calibration]
    F --> G[Frozen Configurations]
    G --> H[Held-Out Evaluation]
    D --> H
    H --> I[Performance and Safety Analysis]
    I --> J[Production Strategy Selection]
    J --> K[Financial Regression Evaluation]
    K --> L[Unresolved Mapping Audit]
    L --> M[Evaluation Reports]
```

### 13.1 Matching Evaluation Dataset

The matching benchmark contains 600 synthetic cases:

- 240 calibration cases.
- 360 held-out test cases.
- 12 evaluation categories.

The calibration and test datasets use disjoint target product sets.

### 13.2 Evaluation Metrics

The benchmark measures:

- Precision.
- Recall.
- F1 score.
- Decision accuracy.
- Product mapping accuracy.
- Unsafe automatic acceptances.
- False acceptance rate.
- Automation rate.
- Manual review rate.
- Matching latency.

### 13.3 Held-Out Matching Results

| Matcher | Precision | Recall | F1 | Unsafe acceptances |
|---|---:|---:|---:|---:|
| Exact | 100% | 31.25% | 47.62% | 0 |
| Fuzzy | 100% | 78.33% | 87.85% | 0 |
| Semantic | 99.52% | 85.83% | 92.17% | 1 |
| Hybrid | 100% | 78.75% | 88.11% | 0 |

Fuzzy matching was selected as the default strategy because it achieved strong matching performance, no observed unsafe acceptances and substantially lower measured latency than hybrid matching.

The absence of unsafe acceptances in a finite synthetic benchmark does not guarantee safety on unseen real-world documents.

### 13.4 Financial Regression Results

The production fuzzy configuration was evaluated against 300 synthetic reconciliation scenarios containing 330 invoices.

Results:

- 300 of 300 scenarios correctly classified by expected exception sets.
- 100% precision and recall across the five evaluated exception categories.
- 942 of 972 labelled product mappings correctly resolved.
- 30 intentional unauthorized-product rejections.
- Zero unexplained incorrect mappings in the mapping audit.
- $1,121,867.41 in known disputed financial amounts.
- 30 invoices with unknown disputed financial impact.

The automated test suite contains 417 passing tests as of the Day 7 milestone.

See the [Product Matching Evaluation Report](evaluation/product_matching_report.md) for detailed experiments and limitations.

## 14. Dependency Architecture

ReconFlow uses Python 3.11 and separates application dependencies from development dependencies.

| Technology | Responsibility |
|---|---|
| Python | Application implementation |
| Pydantic | Schema and configuration validation |
| SQLite | Structured data persistence |
| PyMuPDF | Native PDF extraction |
| PaddleOCR and PaddlePaddle | Optical character recognition |
| Pillow | Image processing |
| RapidFuzz | Lexical product similarity |
| Sentence Transformers and PyTorch | Semantic embeddings |
| NumPy | Numerical operations |
| ReportLab | Synthetic PDF generation |
| Pytest | Automated testing |
| Matplotlib | Evaluation visualizations |

Dependency files:

- `requirements.txt`: Application dependencies.
- `requirements-dev.txt`: Application, testing and evaluation dependencies.
- `requirements-lock.txt`: Installed environment version snapshot.

Pretrained model weights are external dependencies and are not committed to the repository.

## 15. Current Limitations

- Evaluation primarily uses synthetic financial transactions and product descriptions.
- Real-world supplier document layouts require additional validation.
- OCR performance depends on document quality and available computational resources.
- Similarity thresholds are calibrated on a limited product dataset.
- The held-out matching dataset was used for production strategy selection; independent validation is required for an unbiased final assessment.
- Dependency installation has been verified in the existing development environment, but cross-platform reproducibility has not been established.
- Matching confidence scores are not calibrated probabilities.
- The current architecture does not include a unified upload interface, persistent human review workflow or fully autonomous investigation agent.
- ReconFlow does not authorize or execute payments.

## 16. Future Architecture Extensions

Planned extensions include:

- Evidence-based exception investigation.
- AI-assisted resolution recommendations.
- Persistent human approval workflows.
- Reconciliation result and audit history persistence.
- Backend API endpoints.
- Interactive document upload and reconciliation dashboard.
- Independent real-world evaluation datasets.
- Continuous integration and automated regression testing.

These extensions will build on the existing document processing, product matching and deterministic financial reconciliation components.

## 17. Related Documentation

- [Business Rules](business_rules.md)
- [Document Fields](document_fields.md)
- [Information Extraction](information_extraction.md)
- [Baseline Evaluation](evaluation_baseline.md)
- [Product Matching Evaluation Report](evaluation/product_matching_report.md)
- [Matching Strategy Decision](evaluation/matching_strategy_decision.md)

---

Architecture milestone: Day 7 — Configurable product matching and evaluation.

---

# Architecture Extension — Day 8

## 1. Updated system architecture

ReconFlow now includes an application service layer that integrates document processing, information extraction, database persistence, intelligent product matching and deterministic financial reconciliation.

```text
                 INPUT DOCUMENTS
        Purchase Orders | Receipts | Invoices
                         |
                         v
                 APPLICATION LAYER
                  IngestionService
                         |
              +----------+----------+
              |                     |
       File Fingerprinting    Document Processing
       Duplicate Detection    Native PDF / OCR
              |                     |
              |             Information Extraction
              |             Classification
              |             Header Extraction
              |             Line Item Extraction
              |             Schema Validation
              |                     |
              +----------+----------+
                         |
                         v
                 Database Repositories
                         |
                         v
                   SQLite Database
                         |
                         v
                ReconciliationService
                         |
              +----------+----------+
              |                     |
        Product Matching     Reconciliation Engine
        Exact / Fuzzy        Business Rules
        Semantic / Hybrid    Financial Calculations
              |                     |
              +----------+----------+
                         |
                         v
                Reconciliation Result
                         |
                         v
               Reconciliation Repository
                         |
                         v
             Persistent Results and Evidence
                         |
                         v
               Future API / Agent / Dashboard
```

The application services coordinate workflows without duplicating extraction algorithms, matching algorithms or financial business rules.

## 2. Architectural layers

| Layer | Responsibility | Implementation |
|---|---|---|
| Document processing | Extract text from PDFs and images | `app/document_processing/` |
| Information extraction | Convert document text into structured entities | `app/information_extraction/` |
| Domain schemas | Validate business entities and application results | `app/schemas/` |
| Product matching | Resolve product identities and matching candidates | `app/matching/` |
| Reconciliation | Execute business rules and financial calculations | `app/reconciliation/` |
| Application services | Coordinate workflows and transactions | `app/services/` |
| Persistence | Store and retrieve business and operational records | `app/database/` |
| Evaluation | Measure matching and reconciliation performance | `app/evaluation/` |
| Application entry points | Provide command-line workflows | `scripts/` |
| Testing | Verify correctness, integration and regression behavior | `tests/` |

The REST API, AI investigation agent and dashboard remain future application layers.

## 3. Document ingestion sequence

```mermaid
sequenceDiagram
    participant Client
    participant Service as IngestionService
    participant Audit as Ingestion Repository
    participant Extractor as Extraction Pipeline
    participant Repo as Business Repository
    participant DB as SQLite

    Client->>Service: ingest_and_persist(file_path)
    Service->>Audit: Create PROCESSING record
    Audit->>DB: Persist ingestion attempt
    Service->>Service: Snapshot file and calculate SHA-256
    Service->>Audit: Check successful file history

    alt Previously ingested identical file
        Service->>Audit: Finalize duplicate-file status
        Service-->>Client: SKIPPED_DUPLICATE_FILE
    else New file
        Service->>Extractor: Extract and validate document
        Extractor-->>Service: Extraction result

        alt Extraction failed
            Service->>Audit: Record failure
            Service-->>Client: FAILED
        else Extraction succeeded
            Service->>DB: Begin write transaction
            Service->>Audit: Recheck file fingerprint
            Service->>Repo: Retrieve existing entity

            alt Concurrent duplicate file detected
                Service->>Audit: Record duplicate-file status
            else New entity
                Service->>Repo: Insert header and line items
                Service->>Audit: Record INGESTED
            else Equivalent existing entity
                Service->>Audit: Record SKIPPED_EXISTING_ENTITY
            else Conflicting existing entity
                Service->>Audit: Record CONFLICT
            end

            Service->>DB: Commit transaction
            Service-->>Client: Ingestion result
        end
    end
```

Expected persistence failures roll back partial business records and are recorded separately as failed ingestion attempts.

## 4. Reconciliation execution sequence

```mermaid
sequenceDiagram
    participant Client
    participant Service as ReconciliationService
    participant Repo as Reconciliation Repository
    participant Engine as Reconciliation Engine
    participant Matching as Product Resolver
    participant DB as SQLite

    Client->>Service: reconcile_and_persist(invoice_id)
    Service->>Repo: Create RUNNING run
    Repo->>DB: Persist run metadata
    Service->>Engine: Execute reconciliation
    Engine->>DB: Retrieve invoice, PO and receipts
    Engine->>Matching: Resolve authorized PO items
    Matching-->>Engine: Matching decisions
    Engine->>Engine: Apply deterministic business rules
    Engine->>Engine: Calculate financial impact
    Engine-->>Service: ReconciliationResult

    alt Execution and persistence succeed
        Service->>DB: Begin transaction
        Service->>Repo: Persist result and child records
        Service->>Repo: Finalize COMPLETED run
        Service->>DB: Commit transaction
        Service-->>Client: Stored result
    else Execution or persistence fails
        Service->>Repo: Finalize FAILED run
        Service-->>Client: Execution error
    end
```

Read-only reconciliation is also supported without creating persistent runs or results.

Batch reconciliation persists successful invoice results independently and records execution failures without discarding previously successful results.

## 5. Updated database architecture

The database now contains 13 application tables, divided into three functional groups.

### Business data

| Table | Responsibility |
|---|---|
| `suppliers` | Supplier master data |
| `products` | Product master data |
| `purchase_orders` | Purchase order headers |
| `purchase_order_items` | Authorized purchase order items |
| `goods_receipts` | Goods receipt headers |
| `goods_receipt_items` | Received product quantities |
| `invoices` | Supplier invoice headers |
| `invoice_items` | Billed product quantities and prices |

### Reconciliation persistence

| Table | Responsibility |
|---|---|
| `reconciliation_runs` | Execution metadata and matching configuration |
| `reconciliation_results` | Invoice-level reconciliation outcomes |
| `reconciliation_matched_items` | Product matching decisions and financial calculations |
| `reconciliation_exceptions` | Detected discrepancies and evidence |

### Operational audit

| Table | Responsibility |
|---|---|
| `document_ingestions` | Document ingestion attempts, fingerprints and outcomes |

## 6. Database entity relationships

```mermaid
erDiagram
    suppliers ||--o{ purchase_orders : supplies
    suppliers ||--o{ invoices : issues

    purchase_orders ||--o{ purchase_order_items : contains
    purchase_orders ||--o{ goods_receipts : fulfilled_by
    purchase_orders ||--o{ invoices : billed_by

    goods_receipts ||--o{ goods_receipt_items : contains
    invoices ||--o{ invoice_items : contains

    products ||--o{ purchase_order_items : identifies
    products o|--o{ goods_receipt_items : references
    products o|--o{ invoice_items : references

    reconciliation_runs ||--o{ reconciliation_results : produces
    invoices ||--o{ reconciliation_results : reconciled_as
    purchase_orders ||--o{ reconciliation_results : references
    suppliers ||--o{ reconciliation_results : references

    reconciliation_results ||--o{ reconciliation_matched_items : contains
    reconciliation_results ||--o{ reconciliation_exceptions : reports

    invoices ||--o{ investigations : investigated_by
    reconciliation_results o|--o{ investigations : supports
    investigations ||--o| investigation_reviews : receives

    document_ingestions {
        string ingestion_id PK
        string file_hash
        string document_type
        string entity_id
        string status
    }

    investigations {
        string investigation_id PK
        string invoice_id FK
        string reconciliation_result_id FK
        string status
        string report_json
        string execution_json
        string review_status
    }

    investigation_reviews {
        string review_id PK
        string investigation_id FK,UK
        string reviewer_id
        string previous_status
        string decision
        string comment
        string reviewed_at
    }
```

The ingestion audit table references business entities logically through document type and entity identifier rather than through a single polymorphic foreign key.

Reconciliation child records preserve historical line-level identifiers and supporting evidence.

## 7. Document identity and idempotency

ReconFlow distinguishes file identity, business entity identity and supplier invoice identity.

| Identity | Identifier | Purpose |
|---|---|---|
| File identity | SHA-256 fingerprint | Prevent repeated ingestion of identical bytes |
| Entity identity | Document type and entity ID | Prevent duplicate business records |
| Supplier invoice identity | Supplier ID and invoice number | Detect potential duplicate invoices |

### Ingestion decision flow

```mermaid
flowchart TD
    A[Document upload] --> B[Calculate SHA-256]
    B --> C{Previously successful file?}

    C -->|Yes| D[Skip duplicate file]
    C -->|No| E[Extract and validate document]

    E --> F{Extraction successful?}
    F -->|No| G[Record failed ingestion]
    F -->|Yes| H[Begin transaction and recheck file]

    H --> I{Duplicate file now exists?}
    I -->|Yes| D
    I -->|No| J{Entity already exists?}

    J -->|No| K[Insert business entity]
    J -->|Yes| L{Equivalent business content?}

    L -->|Yes| M[Skip existing entity]
    L -->|No| N[Record conflict]

    D --> O[Finalize ingestion audit]
    K --> O
    M --> O
    N --> O
```

Distinct invoice IDs with the same supplier invoice number are retained for business-level duplicate detection.

The system does not silently overwrite conflicting business documents.

## 8. Transaction boundaries and failure isolation

| Operation | Transaction behavior |
|---|---|
| Initial ingestion audit | Committed before document processing |
| Business document insertion | Header, line items and successful audit finalization committed atomically |
| Failed ingestion | Partial business writes rolled back and failure recorded |
| Initial reconciliation run | Committed before reconciliation execution |
| Single reconciliation result | Result, child records and successful run finalization committed atomically |
| Batch reconciliation | Successful invoice results persisted independently |
| Historical retrieval | Read-only database operations |

SQLite write transactions and duplicate checks reduce the risk of concurrent duplicate ingestion.

Database repositories do not independently commit transactions. Application services control transaction boundaries.

## 9. Separation of operational and business states

ReconFlow maintains separate state models for ingestion, reconciliation execution, business reconciliation and human review.

### Ingestion state

```mermaid
stateDiagram-v2
    [*] --> PROCESSING
    PROCESSING --> INGESTED
    PROCESSING --> SKIPPED_DUPLICATE_FILE
    PROCESSING --> SKIPPED_EXISTING_ENTITY
    PROCESSING --> CONFLICT
    PROCESSING --> FAILED
```

A retry creates a new ingestion attempt rather than overwriting a previous failed attempt.

### Reconciliation execution state

```mermaid
stateDiagram-v2
    [*] --> RUNNING
    RUNNING --> COMPLETED
    RUNNING --> PARTIAL
    RUNNING --> FAILED
```

### Business reconciliation outcomes

- MATCHED: No reconciliation exceptions or blocking validation issues.
- EXCEPTION: One or more business discrepancies detected without blocking validation issues.
- REVIEW_REQUIRED: Validation issues require human investigation.

### Human review state

The reconciliation schema supports PENDING, APPROVED and REJECTED review statuses.

Human approval transitions and authorization controls are not yet implemented.

## 10. Financial correctness and matching safety

The reconciliation engine remains the authoritative component for financial calculations.

Architectural safety principles include:

- Financial calculations use integer-cent arithmetic.
- Product matching scores are not treated as calibrated probabilities.
- Product identification is separate from purchase order authorization.
- Conflicting or unauthorized product identifiers are not silently accepted.
- Ambiguous matching decisions require review.
- Unknown financial differences are not automatically converted to zero.
- Invoice-level disputed amounts are distinguished from exception-level financial differences.
- Evaluation ground truth remains separate from operational reconciliation inputs.

The production matching strategy remains FUZZY using calibrated thresholds established during Day 7.

The application service layer does not alter the underlying reconciliation rules.

## 11. Historical reconciliation and recovery

Each persistent reconciliation execution creates a new run and result record.

```text
Invoice
   |
   +-- Reconciliation Run A
   |       |
   |       +-- Result A: EXCEPTION
   |           Missing goods receipt
   |
   +-- Reconciliation Run B
           |
           +-- Result B: MATCHED
               Goods receipt available
```

Historical results retain their original exceptions, evidence, matching configuration and financial calculations.

This enables investigation agents and future dashboards to compare previous and current invoice outcomes.

## 12. Testing architecture

The testing strategy now includes four complementary levels.

| Testing level | Purpose |
|---|---|
| Unit testing | Verify isolated functions and business rules |
| Repository testing | Verify persistence, constraints and transaction behavior |
| Service testing | Verify orchestration, failure handling and configuration |
| End-to-end testing | Verify actual native PDF ingestion through reconciliation and persistence |

Ground-truth evaluation independently compares reconciliation outcomes against labelled synthetic scenarios.

Day 8 validation results:

- 521 automated tests passed.
- 104 new automated tests introduced.
- 21 native PDF end-to-end integration tests passed.
- All 300 synthetic reconciliation scenarios correctly evaluated.
- All 330 invoices successfully processed by the baseline evaluation.
- All 13 database tables verified.
- Zero foreign key violations.
- SQLite integrity check passed.

## 13. Architecture readiness for future components

```text
                 PLANNED APPLICATION LAYERS

             Dashboard / Human Review Interface
                            |
                         REST API
                            |
                 AI Investigation Agent
                    Read-only Tools
                            |
                 EXISTING SERVICE LAYER
                            |
            +---------------+---------------+
            |                               |
     IngestionService              ReconciliationService
            |                               |
            +---------------+---------------+
                            |
                  EXISTING CORE SYSTEM
                            |
                         SQLite
```

Future REST API endpoints and agent tools should reuse the existing application services.

The investigation agent will retrieve structured evidence and provide recommendations without replacing deterministic financial calculations.

Human approval, authentication, authorization and automated resolution actions remain outside the implemented Day 8 architecture.

## 14. Architectural limitations

- End-to-end verification currently focuses on generated native PDFs.
- Synthetic evaluation performance does not establish production accuracy.
- Interrupted operations may leave unfinished ingestion or reconciliation records.
- Batch reconciliation does not guarantee a single consistent database snapshot.
- SQLite is suitable for the current MVP but may require reconsideration for larger concurrent workloads.
- Historical records are preserved by application behavior rather than enforced database immutability.
- Business document versioning is not implemented.
- Authentication, authorization and human approval workflows are not implemented.
- The service layer currently executes synchronously.

See `docs/service_layer.md` for detailed application service interfaces and implementation behavior.