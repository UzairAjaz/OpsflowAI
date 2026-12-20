# 01 — OpsFlow AI: Plain-English Flow

![OpsFlow AI simple flow](./01-simple-flow.png)

## Mermaid source

```mermaid
flowchart LR
  A["1. An error happens<br/>Customer-facing app"] --> B["2. Error is captured<br/>CloudWatch logs + secure queue"]
  B --> C["3. Incident is opened<br/>Duplicates merged, timeline starts"]
  C --> D["4. AI proposes a fix<br/>Local model reads the exact deployed code"]
  D --> E["5. Safety checks run<br/>Apply, compile, lint, secret scan, tests"]
  E --> F["6. Engineer reviews a Draft PR<br/>Only a human can approve and merge"]
  F --> G["7. Post-merge watch<br/>Verification window"]
  G -->|"No error returns"| H["Resolved"]
  G -->|"Error returns"| I["Resurfaced<br/>Draft revert PR"]

  subgraph SAFETY["Always-on safety rails"]
    S1["Local AI<br/>Code stays on your machine"]
    S2["Human approval only<br/>No auto-merge, no deploy"]
    S3["Tenant isolation + audit trail"]
  end
```

## In one sentence

OpsFlow AI turns a production error into a small, tested, human-reviewed fix — and keeps watching after merge so a returning error can be reverted.
