# ReconFlow Security Considerations

## Scope

ReconFlow is an accounts payable reconciliation portfolio project. Its security controls are intended to demonstrate defensive application design, reliable financial processing and controlled AI-assisted investigations.

## Implemented Security Controls

| Area | Controls |
|---|---|
| Document ingestion | Filename validation, extension restrictions, file signature checks, upload size limits and image validation |
| Database | Foreign key enforcement, transactional persistence, rollback and integrity verification |
| AI agent tools | Read-only database access, scoped identifiers and validated tool arguments |
| Agent execution | Step limits, tool-call limits, elapsed-time checks and token-budget checks |
| Investigation reports | Structured response validation, evidence verification and resolution policy enforcement |
| Human review | Approval requirements, stale evidence detection and conflicting review protection |
| API | Request validation, structured errors and sanitized failure responses |
| Testing | Temporary databases, generated documents, mocked providers and regression testing |

## Dependency Security Audit

The Day 13 dependency audit was performed using pip-audit 2.10.1.

| Metric | Result |
|---|---:|
| Dependencies audited | 138 |
| Vulnerabilities reported | 1 |
| Dependencies skipped | 0 |

### Open Finding

- Package: Pillow
- Installed version: 13.0.0
- Vulnerability: CVE-2026-137940
- Alias: GHSA-rr9w-vmjp-9cg9
- Status: Open
- Fixed versions reported by auditor: None

The reported vulnerability concerns an integer arithmetic overflow in Pillow's ImageMath functionality that may cause process termination.

ReconFlow does not directly invoke ImageMath in the reviewed application source. Its HTTP upload interface does not accept TIFF files, although local document processing supports TIFF inputs. These observations do not establish that the vulnerable functionality is unreachable through dependencies.

### Remediation Plan

- Monitor the upstream advisory for a compatible fixed release.
- Upgrade Pillow when a suitable patched version becomes available.
- Run targeted document processing and upload regression tests following the upgrade.
- Regenerate the dependency lock file and repeat the security audit.
- Do not suppress the vulnerability solely to obtain a successful CI status.

## Current Security Limitations

- Authentication and role-based access control are not implemented.
- Reviewer identifiers are not authenticated user identities.
- Production rate limiting and network-level protections are not implemented.
- Upload size enforcement does not constitute a complete request-body resource limit.
- Synchronous provider and tool calls cannot always be interrupted immediately by elapsed-time checks.
- Token-budget enforcement does not guarantee a strict pre-request spending limit.
- Persistent database outages and abrupt process termination may prevent failure audit records from being written.
- SQLite concurrency tests represent limited local workloads rather than distributed production-scale execution.
- Automated tests and dependency auditing do not constitute a comprehensive security certification.

## Continuous Integration

The CI workflow includes automated tests and dependency auditing. Security findings are not intentionally suppressed.

The dependency audit job is expected to report failure while the known Pillow vulnerability remains present in the locked dependency set.

## Deployment Guidance

Do not expose ReconFlow directly to untrusted public traffic or use it for autonomous payment processing without additional authentication, authorization, infrastructure security and operational validation.