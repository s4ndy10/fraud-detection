# Planning Cost Model

Illustrative USD unit prices, not current provider quotes. Workload is 2.4m transactions/day and 72m per 30-day month; 300 TPS initial burst, 3000 TPS future stress target. Assumed 2KB average transaction event gives about 144GB/month before replication, indexes and derived events.

| Item | Assumption | Monthly USD |
| --- | --- | ---: |
| Application workers | 12 workers * 730h * $0.20/h | 1752.00 |
| PostgreSQL primary/replicas | 3 nodes * 730h * $0.45/h | 985.50 |
| Managed Kafka | 3 brokers * 730h * $0.50/h | 1095.00 |
| Neo4j compute/license reserve | Planning allowance | 1800.00 |
| Redis | 3 nodes * 730h * $0.12/h | 262.80 |
| Storage/backups/evidence | 20TB blended * $0.04/GB-month | 800.00 |
| Monitoring/log storage | Planning allowance | 900.00 |
| Network/replication | 10TB * $0.08/GB | 800.00 |
| Warm standby | Planning allowance | 3500.00 |
| Gateway, KMS, support reserve | Planning allowance | 697.50 |
| Subtotal | Sum above | 12592.80 |
| Contingency | 20% | 2518.56 |
| Total | Subtotal * 1.2 | **15111.36** |

Cost per transaction = $15111.36 / 72,000,000 = approximately **$0.000210**, excluding engineering, tax, vendor fraud feeds, notifications, card-network charges and egress variation. A provisional legacy cost of $20000/month would imply $4888.64/month infrastructure reduction; this is an explicitly hypothetical comparator, not supplied evidence. At 10x volume, if compute/network/storage tripled while the rest remained fixed, recalculate each row rather than assuming cost remains constant or is strictly linear.

Business ROI must include staffed delivery, migration overlap and incremental customer friction. If 10% of scenario INR53 crore quarterly loss were prevented, gross avoidance would be INR5.3 crore/quarter; effectiveness and attribution are unproven. Obtain actual cloud quotes, qualified Neo4j licensing terms, and mature fraud-label evidence before funding approval. Buy managed infrastructure/identity/messaging when operational savings exceed fees; retain ownership of risk policy and explainability.
