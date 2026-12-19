# Ridgeline Quote Desk

## Repository

Repository: https://github.com/saivardhan2703/Ridgeline_Fresh_Attempt

This repository contains a local RFQ extraction and matching prototype. Answer-key data is kept in `answer_key/` and is read only by `src/evaluate.py`.

## How to Run

Create or activate the project Python environment, install dependencies, and run the local pipeline:

```powershell
python -m pip install -r requirements.txt
python -m src.pipeline
```

Run the isolated evaluation:

```powershell
python -m src.evaluate
```

The pipeline writes six JSON drafts under `outputs/`. Evaluation reads those drafts and the three RFQs in `answer_key/`, and writes `evaluation/results.json`.

## Approach

### Implemented extraction

The prototype processes text, PDF, Excel, and handwritten-image RFQs locally. Text extraction handles line-oriented requests and forwarded-email correction text. PDF and Excel extractors use `pdfplumber` and `openpyxl`. Handwritten images use the permitted review-required stub because OCR is not implemented.

Customer names are resolved against `customers.csv`. Product matching uses:

1. exact Ridgeline part numbers;
2. competitor cross references;
3. RapidFuzz description fallback.

The matching module also records ambiguous cross references or part numbers, discontinued products, incompatible specifications, low-confidence matches, and unmatched items.

### Schema validation

Pydantic models in `src/schemas.py` define `RFQDraft` and `RFQLine`. They require sequential line numbers, non-empty `as_written`, nullable quantities, units, part numbers, match methods and confidence values, boolean review flags, string flags, and nullable notes. The submission checker in `check_submission.py` defines the required JSON shape and accepted match methods.

### Confidence and human review

Exact part-number and cross-reference matches are assigned 1.0. Description fallback confidence is derived from RapidFuzz similarity and is compared with a matching threshold. Unknown or ambiguous values remain null rather than guessed. Human-review flags include missing or ambiguous values, discontinued products, low-confidence matches, unmatched items, and the handwritten stub. The current pipeline default is 0.70 based on the rerun-based evaluation below.

## Evaluation

`src/evaluate.py` is answer-key-only: extraction and matching modules do not read `answer_key/`.

Verified metrics from `evaluation/results.json`:

| Metric | Value |
|---|---:|
| Extraction accuracy | 0.9696969696969697 |
| Match precision | 0.9230769230769231 |
| Match recall | 0.7500000000000000 |
| Matching coverage | 0.6842105263157895 |

Counts:

- true positives: 12
- false positives: 1
- false negatives: 4
- predicted: 13
- generated lines: 19
- expected matches: 17
- extraction correct checks: 64
- extraction total checks: 66

Formulas:

- Extraction accuracy = aggregate correct extraction checks / aggregate extraction checks = 64 / 66.
- Precision = TP / (TP + FP) = 12 / (12 + 1).
- Recall = TP / (TP + FN) = 12 / (12 + 4).
- Coverage = predicted part matches / generated lines = 13 / 19.

Actual matching-threshold reruns:

| Threshold | Precision | Recall | Coverage |
|---:|---:|---:|---:|
| 0.70 | 0.9230769230769231 | 0.7500 | 0.6842105263157895 |
| 0.80 | 0.9166666666666666 | 0.6875 | 0.631578947368421 |
| 0.90 | 0.9166666666666666 | 0.6875 | 0.631578947368421 |

At 0.70, precision is higher and recall is higher than at 0.80. This rerun evidence supports selecting 0.70 rather than retaining 0.80.

Post-generation filtering of already-generated outputs is reported separately and is not equivalent to rerunning matching. It cannot restore matches removed by the pipeline cutoff.

Limitations:

- The labeled set contains only three answer-key RFQs.
- Text extraction accuracy is positional and tolerant for substring inclusion, not a full semantic extraction metric.
- Post-generation threshold filtering cannot recover matches removed at generation time.
- Historical and approved-code expansion is needed before production deployment.

Labeled dataset growth:

- Export historical RFQs, source documents, approved final line mappings, review decisions, and reviewer corrections.
- Preserve document format, customer, original text, date, approval state, and de-identification status.
- Add human-verified expected part numbers and match methods for each line.
- Stratify additions across formats, ambiguous requests, forwarded corrections, discontinued replacements, and customer-specific descriptions.
- Split records by customer/document time to reduce leakage; keep answer keys isolated from extraction and matching code.
- Use reviewer-approved outputs, not source documents alone, as labels.

## Production

**Implemented vs proposed:** extraction, Pydantic validation, matching, JSON generation, review flags, and evaluation are implemented in this prototype. Pricing, inventory integration, durable document storage, deployment, monitoring, alerts, and human approval workflow are proposed production functionality unless separately deployed.

```mermaid
flowchart LR
  IN[RFQ channels] --> ING[RFQ ingestion]
  ING --> STORE[(Document storage)]
  STORE --> EXT[Extraction]
  EXT --> VAL[Schema validation]
  VAL --> MATCH[Production matching]
  MATCH --> PRICE[Existing pricing systems]
  MATCH --> INV[Existing inventory systems]
  PRICE --> REVIEW[Human approval]
  INV --> REVIEW
  REVIEW --> DELIVERY[Code delivery]
  REVIEW --> FB[Correction feedback]
  FB --> DATA[(Labeled dataset)]
  DATA --> MATCH
```

Proposed production handling:

- Failure handling: retry transient document/storage failures, quarantine malformed files, produce review-required stubs for OCR or extraction failures, and avoid silent partial success.
- New formats: version format adapters and validation tests before enabling formats; unsupported formats should remain manual-review work items.
- Monitoring and alerts: track ingestion volume, extraction/validation failures, match distribution, confidence, review rate, latency, and downstream integration errors.
- Estimated cost and latency: no production measurements exist. A planning assumption is approximately 0.5-3 seconds for text extraction/matching and 5-30 seconds for scanned-document OCR or complex PDF processing per RFQ, plus US cloud and OCR/service usage. Unit cost depends on document volume and provider pricing and should be measured before commitment.
- US data residency: propose US-region storage and processing for customer and RFQ data, with access controls, retention, deletion, encryption, and vendor/region verification.
- Human corrections: approved corrections should feed versioned labeled datasets and re-evaluation; corrected parts and review decisions should require human approval before use.
- Next two weeks:
  1. Define document/adapters and durable storage;
  2. Add robust OCR and format tests;
  3. Implement human-review workflow and audit trail;
  4. Integrate sandboxed pricing/inventory systems;
  5. Add monitoring, alerting, US-region controls, and a larger representative labeled evaluation set.

No automatic quote sending or invented price/availability is implemented or proposed in this document.
