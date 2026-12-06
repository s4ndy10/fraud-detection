# Critical Review of the Source Brief

These are independently identified corrections, not a claim to know the author's intended five embedded errors. Page numbers refer to the supplied PDF.

| Page | Claim or issue | Correction and design consequence |
| --- | --- | --- |
| 3 | Monolith scaling is limited to vertical scaling | Stateless monolith replicas can scale horizontally. Their limitation is coarse deployment/scaling granularity and shared bottlenecks, not impossibility of replication. |
| 26 | Chaining each entry to its predecessor is a Merkle tree | A linear hash chain and a Merkle tree are distinct structures. This prototype implements a linear chain; it does not provide logarithmic Merkle inclusion proofs. |
| 26 | Infinite-retention Kafka or a custom chain cannot be changed by administrators | Privileged operators can delete topics or rewrite chain and head. Require retention-locked evidence storage, separately controlled keys and external signed checkpoints. Local verification is tamper-evidence, not absolute immutability. |
| 17, 33 | A small canary establishes fraud accuracy in hours | Page 33 explicitly describes labels arriving 30-90 days later. Canary latency/error rates can be measured promptly; recall and false positives require sufficiently mature, representative labels and confidence intervals. |
| 30 | Day 5 heading says OPENAI | The intended API specification standard is OpenAPI, not OpenAI. The executable FastAPI contract uses OpenAPI 3.1; production contract compatibility must be reviewed separately. |
| 11 | O(1) relationship traversal implies fast graph queries | Index-free adjacency can make locating an adjacent relationship efficient; multi-hop traversal still scales with visited vertices/edges. Cap depth, fan-out, duration and freshness. |
| 17 | Singapore as unconditional Indian payment DR | Cross-border replication must be assessed against applicable payment-data localization and transfer rules. Proposed Indian workload standby is Hyderabad; obtain legal review before any cross-border copy. |
| 13, 26 | Pseudonymization resolves erasure and blanket retention conflicts | Pseudonymous data may remain personal data. Legal obligations and erasure exceptions depend on purpose, record class and jurisdiction. Minimize evidence inputs and maintain an approved retention schedule. |
| 32 | Unlimited expression nesting | Unbounded recursion and regex complexity create denial-of-service risks. Runtime deliberately limits nesting/nodes and supports no regex. |

Regulatory thresholds and retention statements in the source are not validated legal advice. Verify current RBI directions, PCI DSS requirements and applicable privacy law with qualified reviewers before deployment. This repository has no compliance certification.
