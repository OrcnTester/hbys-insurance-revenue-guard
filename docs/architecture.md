# Architecture

```mermaid
flowchart LR
    A[HBYS Data Export / Read-only DB View] --> B[FastAPI Ingestion]
    B --> C[Rule Engine]
    C --> D[Risk Flags]
    D --> E[Hasta Hizmetleri Review]
    D --> F[Daily Revenue Risk Summary]
```

## Core Data Flow

```mermaid
sequenceDiagram
    participant HBYS
    participant API as Revenue Guard API
    participant Rules as Rule Engine
    participant DB as SQLite/PostgreSQL
    participant User as Hasta Hizmetleri

    HBYS->>API: Patient case, procedures, invoice items, documents
    API->>Rules: Validate case
    Rules-->>API: Flags + missing revenue
    API->>DB: Persist case and flags
    User->>API: View daily reconciliation
    API-->>User: Risk list and summary
```
