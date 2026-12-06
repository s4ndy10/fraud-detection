# Event Storming Map

The [60-event catalog](../docs/EVENT_ARCHITECTURE.md) is the detailed source. Each aggregate group below expands to its six catalog events, with commands, policies and read models in that table. This source diagram summarizes boundaries rather than displaying 60 unreadable boxes.

```mermaid
flowchart LR
    Payment[External payment channel] --> Submit[SubmitTransaction command]
    Submit --> Transaction[Transaction aggregate: six receipt/enrichment events]
    Transaction --> Evaluate[Evaluate command]
    Rules[RuleSet aggregate: six lifecycle events] --> Evaluate
    Profile[FeatureProfile aggregate: six feature events] --> Evaluate
    Evaluate --> Results[RuleEvaluation aggregate: six evaluation events]
    Model[ModelRelease aggregate: six deployment events] --> Score[Score command]
    Transaction --> Score
    Graph[GraphProjection aggregate: six graph events] --> Combine[ComputeDecision command]
    Results --> Combine
    Score --> Combine
    Combine --> Decision[RiskDecision aggregate: six decision events]
    Decision --> Open[OpenCase policy]
    Open --> Case[FraudCase aggregate: six investigation events]
    Case --> Contain[Containment policy]
    Contain --> Control[CardControlSaga: six control events]
    Control --> Bank[External core banking]
    Decision --> Notify[Notification aggregate: six delivery events]
    Notify --> Provider[External messaging provider]
    Decision --> Stats[Decision/geography read models]
    Case --> Backlog[Backlog and mature-label read models]
    Results --> Effectiveness[Rule effectiveness read model]
    Model --> Performance[Model performance read model]
    Decision --> Evidence[Independent audit evidence]
    Case --> Evidence
    Rules --> Evidence
```

Commands are imperatives, events are facts, policies react to facts, and projections are rebuildable query state. Audit is a subscriber across all boundaries, not an authority to mutate other aggregates.
