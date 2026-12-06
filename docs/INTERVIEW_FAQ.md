# ShieldPay Interview FAQ

## Quick Answers for Common Questions

### Q1: How does your system ensure reliability?

**Answer**: "I use the outbox pattern for reliability. When a transaction is scored, it's written atomically to SQLite along with an outbox record. A separate relay worker polls the outbox and publishes events to Kafka. If Kafka is down, events wait in the outbox. If the app crashes after writing but before committing, the transaction rolls back entirely - no partial state."

### Q2: How does your scoring work?

**Answer**: "The scoring combines three types of signals:
- **20 deterministic rules** (velocity, amount, geo, MCC, watchlist, behavioral, device categories) with configurable weights
- **Statistical deviation** (z-score of amount vs historical mean, up to 180 points)
- **Graph relationships** (shared devices, confirmed-fraud neighbors, up to 220 points)

The raw score is capped at 1000. Policy bands are: 0-199 approve, 200-599 step-up, 600-799 review, 800-1000 decline. A 'block' flag on any rule forces decline regardless of score."

### Q3: How do you handle duplicate submissions?

**Answer**: "Idempotency is critical. The same transaction ID with identical content returns the cached decision - no re-scoring. But if someone reuses the same ID with different content, we return 409 Conflict. This prevents both accidental retries and malicious replay attacks."

### Q4: How do you track who did what?

**Answer**: "Every action is recorded in an append-only audit table with a SHA-256 hash chain. Each record includes the event type, entity ID, payload, and the hash of the previous record. The chain head is verified on each boot. This makes tampering evident - though a privileged admin could still rewrite the chain, it would break the chain's integrity."

### Q5: Why did you choose SQLite instead of PostgreSQL?

**Answer**: "For this learning project, SQLite lets me demonstrate the architecture patterns without operational complexity. The code is structured so that switching to PostgreSQL would be mechanical - just the database driver and some connection handling. In production, I'd use PostgreSQL for its better concurrency handling and managed service options."

### Q6: How does the graph service work?

**Answer**: "The graph service is Neo4j-owned. When a transaction is scored, an event is published to Kafka. The graph service consumes this event and projects it to Neo4j using MERGE queries. This creates Card and Device nodes with Transaction relationships. The service runs independently, so scoring doesn't block on graph writes."

### Q7: What's the difference between the prototype and production design?

**Answer**: "The prototype merges all services into one FastAPI process for simplicity. But the code shows the production architecture:
- Each bounded context is isolated with separate data ownership
- gRPC is used for inter-service communication
- Kafka handles event distribution
- The outbox pattern ensures reliable event delivery

In production, I'd extract these into separate services running in Kubernetes."

### Q8: Why is this suitable as a learning/project?

**Answer**: "This project demonstrates real architectural patterns (event sourcing, CQRS, bounded contexts) using simple, well-known technologies. I can explain every component clearly because it's not buried in complex infrastructure. The synthetic data approach also means I can share the code freely without privacy concerns."

### Q9: What would you need for a real production system?

**Answer**: "Beyond the patterns already implemented:
- Proper identity provider (OAuth2/OIDC) instead of API keys
- PostgreSQL instead of SQLite
- Redis for caching and rate limiting
- TLS everywhere
- Backup and disaster recovery
- Automated deployment (K8s/ECS)
- Monitoring dashboards with alerts
- PCI DSS compliance measures

Each of these is an infrastructure concern that wouldn't change the core fraud detection logic."

### Q10: How would you scale this?

**Answer**: "For horizontal scaling:
- **Scoring**: Stateless gRPC service - add more pods
- **Rules**: Cache compiled rules in Redis, update on change
- **Graph**: Use Neo4j cluster (Causal Clustering)
- **Events**: Kafka partitions by card_token for ordering
- **Read models**: Pre-compute dashboard metrics in background jobs

The key is that each service owns its data, so we can scale them independently."