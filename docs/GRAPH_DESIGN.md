# Graph Design and Query Fixtures

Design-only Neo4j 5 Cypher. These queries have not been executed against Neo4j. Runtime implements SQLite shared-device relationships, not Louvain/PageRank.

Nodes: Card(card_hash,product,created_at), Account(account_id,status), Customer(customer_hash,risk_tier), Device(device_fingerprint,first_seen), IPAddress(ip_hash,country), PhoneNumber(phone_hash,carrier), Email(email_hash,domain), PhysicalAddress(address_hash,country), Merchant(merchant_id,mcc,name). Identifiers are tenant-scoped pseudonyms. All nodes include tenant_id. Edges: Card-USED_DEVICE->Device, Card-TRANSACTED_WITH->Merchant, Account-OWNS->Card, Customer-HOLDS->Account, Customer-REGISTERED_PHONE->PhoneNumber, Customer-REGISTERED_EMAIL->Email, Customer-LIVES_AT->PhysicalAddress, Card-USED_IP->IPAddress and Account-TRANSFERRED_TO->Account. Transaction/transfer edges include event_id, timestamp, amount_minor and currency. Multi-currency values are never summed without conversion provenance.

Use composite uniqueness constraints on tenant_id plus each node identifier, e.g.:

```cypher
CREATE CONSTRAINT card_key IF NOT EXISTS FOR (c:Card)
REQUIRE (c.tenant_id, c.card_hash) IS UNIQUE;
CREATE CONSTRAINT device_key IF NOT EXISTS FOR (d:Device)
REQUIRE (d.tenant_id, d.device_fingerprint) IS UNIQUE;
CREATE FULLTEXT INDEX merchant_name IF NOT EXISTS FOR (m:Merchant) ON EACH [m.name];
```

Apply the same tenant/key constraint to each remaining node label. Filter full-text results by tenant before returning them.

## Five Worked Patterns

1. **Shared device:** fixture cards A/B/C of tenant T use device D; query returns D,3. Device sharing is evidence, not automatic confirmation.

```cypher
MATCH (c:Card {tenant_id:$tenant})-[:USED_DEVICE]->(d:Device {tenant_id:$tenant})
WITH d, count(DISTINCT c) AS cards WHERE cards >= $minimum
RETURN d.device_fingerprint AS device, cards LIMIT 100;
```

2. **Known fraud neighbor:** fixture A uses D and confirmed-fraud B uses D; input card A returns B, two relationship hops.

```cypher
MATCH (a:Card {tenant_id:$tenant,card_hash:$card})-[:USED_DEVICE]->(d:Device {tenant_id:$tenant})
      <-[:USED_DEVICE]-(b:Card {tenant_id:$tenant,confirmed_fraud:true})
WHERE a <> b
RETURN DISTINCT b.card_hash AS neighbor, d.device_fingerprint AS device, 2 AS hops LIMIT 100;
```

3. **Connection growth:** fixture D receives 11 distinct cards whose edges first_seen timestamps are within seven days; returns D,11. Repeated transactions from one card do not count as new cards.

```cypher
MATCH (c:Card {tenant_id:$tenant})-[r:USED_DEVICE]->(d:Device {tenant_id:$tenant})
WHERE r.first_seen >= datetime($cutoff)
WITH d, count(DISTINCT c) AS new_cards WHERE new_cards > 10
RETURN d.device_fingerprint AS device, new_cards LIMIT 100;
```

4. **Mule fan-in:** fixture 6 accounts transfer INR to beneficiary M in one hour; returns M,6,total minor units. Restrict currency and time.

```cypher
MATCH (a:Account {tenant_id:$tenant})-[r:TRANSFERRED_TO]->(b:Account {tenant_id:$tenant})
WHERE r.timestamp >= datetime($cutoff) AND r.currency = $currency
WITH b, count(DISTINCT a) AS senders, sum(r.amount_minor) AS total
WHERE senders >= 5
RETURN b.account_id, senders, total LIMIT 100;
```

5. **Shared infrastructure and merchant:** fixture A/B share D and both transact at M; returns A,B,D,M once. This is a ring-candidate topology, not proof of collusion.

```cypher
MATCH (a:Card {tenant_id:$tenant})-[:USED_DEVICE]->(d:Device {tenant_id:$tenant})
      <-[:USED_DEVICE]-(b:Card {tenant_id:$tenant}),
      (a)-[:TRANSACTED_WITH]->(m:Merchant {tenant_id:$tenant})<-[:TRANSACTED_WITH]-(b)
WHERE a.card_hash < b.card_hash
RETURN DISTINCT a.card_hash, b.card_hash, d.device_fingerprint, m.merchant_id LIMIT 100;
```

Three topology templates are shared-device rings, beneficiary fan-in mule networks, and multi-identity/shared-address rings (Customer-LIVES_AT-PhysicalAddress with distinct Accounts). Triangulation needs shipping-address evidence not currently present; do not infer shipment from billing address. Offline Louvain and centrality run on bounded tenant projections with GDS version pinned. Modularity is not a fraud probability; a provisional modularity >0.4 requires additional confirmed-fraud density and investigation before flagging. Tune against labeled communities.

## Synchronization and Maintenance

Consume enriched events with MERGE on tenant keys and event IDs; write inbox dedup marker in the same graph transaction. Preserve first_seen and update last_seen monotonically. Target lag 1-5 seconds versus estimated synchronous write cost 5-15ms; these are assumptions requiring benchmarks. Record signal watermark/age in decisions and fall back if stale. Daily reconciliation compares authoritative export counts, IDs and checksums at a common watermark; replay only missing events. Archive edges older than 180 days before pruning in bounded batches, respecting legal holds. Run community analytics on a separate replica/projection so it cannot exhaust online traversal capacity. Page results and cap traversal fan-out as well as depth.
