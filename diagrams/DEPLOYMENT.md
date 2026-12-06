# Deployment and Recovery Topology

Design only; no cloud deployment performed.

```mermaid
flowchart TB
    Clients[Tokenized clients] --> Edge[Health-aware ingress routing]
    Edge --> Mumbai[Mumbai primary: three availability zones]
    Edge -.->|Authorized failover after fencing| Hyderabad[Hyderabad warm standby]
    Mumbai --> Apps[Independent service pods / Istio]
    Apps --> PrimaryDB[(Synchronous in-region database quorum)]
    Apps --> Kafka[Kafka RF3 / min ISR2]
    Apps --> Evidence[India retention-locked evidence]
    PrimaryDB -.->|Async checkpointed replication| Replica[(Standby databases)]
    Kafka -.->|MirrorMaker and translated offsets| Mirror[Standby Kafka]
    Evidence -.-> Backup[India evidence replica and separate checkpoints]
    Hyderabad --> Replica
    Hyderabad --> Mirror
    Hyderabad --> Backup
    Observability[Independent regional monitoring] --> Mumbai
    Observability --> Hyderabad
```

Failover does not imply zero loss. Gate on measured replication lag, explicitly fence old writers, reconcile outstanding receipts and verify external bank operation status. Failback is a separate controlled operation. Singapore is not an automatic replication destination for Indian payment records.
