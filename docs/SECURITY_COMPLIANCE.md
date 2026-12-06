# Security and Compliance Design

This is a control proposal, not legal advice or a certification. The prototype uses optional shared API-key authentication and local SQLite. It does not implement tenant isolation, RBAC, encryption at rest, MFA, mTLS, secret rotation or regulatory submissions.

## Trust and Communication

Ingress alone accepts external requests; payment principals submit transactions, analysts read assigned cases, managers review policies, directors approve policies, auditors query evidence. Production services independently check tenant and operation scopes. Strict mesh mTLS authenticates workloads but does not authorize all calls. Default-deny ingress/egress and explicit service policies permit Ingestion->Profile/Reference/Rules/Anomaly/Graph/Risk; Cases->external bank adapter; producers->Kafka; consumers->their own databases. Notification cannot call Rules. Prometheus and probes require narrowly scoped ingress, not global bypasses. Admin console and data plane use distinct identities.

Use TLS1.3 at external ingress and AES-256 backed managed-volume/object encryption at rest. Keys use Vault/KMS, short-lived workload identity, separate operator roles and logged rotation. Never embed credentials in manifests. Tokenization belongs at the regulated payment boundary; tokens still require protection. Plain hashes of low-entropy PANs are inadequate. Secrets, full payment payloads, CVVs, PINs and OTPs never enter logs/traces. Audit stores necessary pseudonymous evidence, not every sensitive input indiscriminately.

## PCI DSS Requirement Families

| Family | Proposed component/control | Required evidence before production |
| --- | --- | --- |
| 1 Network controls | Gateway, NetworkPolicy, service authorization | Tested permitted/denied communication matrix |
| 2 Secure configuration | Hardened images, restricted pods, managed baselines | Reviewed inventory and configuration scans |
| 3 Stored account data | Tokenization, minimization, retention-locked encrypted evidence | Data discovery, key custody and retention tests |
| 4 Transmission | TLS ingress and strict mTLS | Certificate lifecycle and protocol tests |
| 5 Malware protection | Host/runtime controls and image scanning | Detection coverage and incident exercises |
| 6 Secure development | CI tests, dependency review, signed artifacts | Review records and remediation SLAs |
| 7 Least privilege | Role/tenant/resource authorization | Positive and negative authorization tests |
| 8 Identity | OIDC MFA, short-lived workload identities | Joiner/mover/leaver and break-glass audits |
| 9 Physical access | Assessed infrastructure provider | Applicable provider assurance and scope review |
| 10 Logging | Independent evidence service and alerting | Access logs, retention tests, checkpoint verification |
| 11 Security testing | Vulnerability scans and penetration testing | Independent reports and remediation closure |
| 12 Governance | Named risk owners and incident plan | Training, policies and periodic risk acceptance |

## Jurisdiction and Evidence

India payment workload uses Mumbai primary and Hyderabad standby pending residency/legal scoping, including backups, logs and support access. RBI/FIU reporting thresholds and deadlines require current authoritative review; avoid hard-coding the source's unverified blanket values. A suspected fraud flag is not automatically a regulatory report.

GDPR erasure is evaluated against applicable lawful obligations and exemptions. Pseudonymized identifiers may remain personal data. Separate identity mapping from minimized evidence, restrict reidentification, and record legal hold/retention expiry per class. Do not mutate historical hash-chain entries to erase fields: design minimization and removable identity mapping before collection. Retention-locked archives need approved durations and deletion procedures before locking.

Audit append includes actor identity/role, timestamp, resource, before/after state, justification and trace ID; local runtime does not capture all of these. Production evidence batches have signed manifest hashes externally anchored in a separate trust domain. Dual authorization governs maintenance; no administrator holds both evidence mutation and signing authority. Verify both continuity and expected event completeness, since a valid chain alone cannot prove all actions were captured.
