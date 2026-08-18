# HIPAA Compliance

## Overview

While the primary regulatory framework is GDPR (EU institutions), the platform
follows HIPAA-equivalent safeguards as a best practice for any future US
collaborations and to align with international healthcare data standards.

---

## PHI Handling

Protected Health Information (PHI) identifiers are de-identified at the source
institution before transmission to the platform. The 18 HIPAA safe harbor
identifiers are **not** retained:

- Names, geographic data below state level, dates (except year), phone/fax numbers,
  email addresses, SSNs, medical record numbers, health plan numbers, account numbers,
  certificate/license numbers, VINs, device identifiers, URLs, IPs, biometrics,
  full-face photos, any other unique identifier.

---

## Administrative Safeguards

| Safeguard | Implementation |
|-----------|---------------|
| Security Officer | Designated per institution |
| Workforce training | Mandatory HIPAA training for all personnel |
| Access management | Role-based access; principle of least privilege |
| Audit controls | CloudWatch logs for all API calls; Prometheus metrics |
| Contingency plan | DVC + S3 versioning; RDS automated backups |

---

## Physical Safeguards

Data is hosted in AWS eu-central-1 (Frankfurt) data centers with ISO 27001,
SOC 2 Type II, and HIPAA Business Associate Agreement (BAA) from AWS.

---

## Technical Safeguards

| Safeguard | Implementation |
|-----------|---------------|
| Access Control | X-API-Key auth; IAM roles (least privilege) |
| Audit Controls | Structured logging per request (institution_id, patient_id hash) |
| Integrity | S3 versioning + checksums; DVC content-addressable hashing |
| Transmission Security | TLS 1.2+ for all data in transit; VPN for hybrid cloud |
| Encryption at Rest | S3 SSE-AES256; RDS storage encryption; EBS encryption |

---

## Business Associate Agreements

AWS BAA is in place for S3, RDS, Lambda, CloudWatch, EKS.
Each institution acts as a Covered Entity; the platform acts as a Business Associate.

---

## Audit Trails

Implemented, in PostgreSQL. Two append-only tables carry the trail, and both are written on
the request path rather than by a log shipper.

`predictions`, one row per served prediction:
- Timestamp, patient id, institution id
- The model inputs, the probability, the predicted class and the risk band
- The version of the model that produced it
- The caller: the username for a JWT, or a hash prefix of the API key. The key itself is
  never stored.

`ingested_records`, one row per accepted FHIR resource:
- Timestamp, resource type and id, institution id
- A stable hash of the payload, and the object key of the stored payload
- The source, `api` or `airflow`, and the caller

A prediction whose audit row cannot be written returns 503 rather than succeeding silently.
See `src/db/__init__.py` and `docs/VERIFIED_FACTS.md`.

Not implemented: no shipping to CloudWatch, no six year retention enforcement per
HIPAA §164.530(j), and no tamper evidence on the tables. Retention today is whatever the
database keeps. These are described in `docs/LIMITATIONS.md` as gaps, not as features.

---

## Incident Response

Security incidents are handled per the institution's incident response plan
and reported to HHS within 60 days of discovery (for breaches affecting ≥500 individuals).
