# EnterpriseIQ

**Enterprise AI Research & Decision Intelligence Platform**

EnterpriseIQ is a multi-tenant, AI-powered research and decision intelligence platform designed to help organizations analyze internal documents, retrieve information, investigate business questions, and generate actionable insights.

The project follows production-oriented engineering practices, including tenant isolation, asynchronous processing, reliable messaging, automated testing, and secure API design.

## Technology Stack

| Category | Technologies |
|---|---|
| Backend | Python 3.12, FastAPI |
| Configuration | Pydantic Settings |
| Database | PostgreSQL, SQLAlchemy |
| Vector Database | pgvector |
| Cache and Messaging | Redis, Redis Streams |
| Database Migrations | Alembic |
| Authentication | JWT, Argon2 |
| Background Processing | Async Python workers |
| Containerization | Docker, Docker Compose |
| AI Orchestration | LangGraph (planned) |
| Cloud | Google Cloud Platform |
| CI/CD | GitHub Actions (planned) |

## Current Development Status

### Completed

#### Foundation and Infrastructure
- [x] Project initialization and Git setup
- [x] Python environment setup
- [x] FastAPI application foundation
- [x] Configuration management
- [x] Docker Compose setup
- [x] PostgreSQL database integration
- [x] Redis connectivity
- [x] Asynchronous SQLAlchemy integration
- [x] Alembic database migrations

#### Authentication and Multi-Tenancy
- [x] Multi-tenant database architecture
- [x] JWT authentication
- [x] Argon2 password hashing
- [x] Role-Based Access Control (RBAC)
- [x] Tenant-scoped user management
- [x] Tenant-scoped role management
- [x] Permission-based authorization
- [x] Tenant isolation through database constraints and application-level authorization

#### Document Management and Ingestion
- [x] Document upload API
- [x] Local document storage
- [x] SHA-256 document checksum
- [x] PDF, DOCX, TXT and CSV text extraction
- [x] Text cleaning and preprocessing
- [x] Recursive text chunking
- [x] PostgreSQL document chunk persistence
- [x] Chunk UPSERT and ID preservation
- [x] Document lifecycle management
- [x] Database transaction rollback
- [x] Batch atomicity tests

#### Reliable Document Processing
- [x] Database-backed document processing leases
- [x] Worker ownership tracking
- [x] Processing heartbeat and lease renewal
- [x] Expired lease recovery
- [x] Concurrent worker protection
- [x] Transient and permanent error classification
- [x] Document processing retry handling

#### Transactional Outbox and Messaging
- [x] Transactional Outbox database model
- [x] Document event creation within database transactions
- [x] Outbox event claiming
- [x] Outbox publishing to Redis Streams
- [x] Publisher retry and failure handling
- [x] Redis consumer group implementation
- [x] Background document worker
- [x] Pending message recovery using Redis Streams
- [x] Redis message acknowledgement
- [x] Application-level retry tracking
- [x] Exponential retry backoff
- [x] Dead Letter Queue (DLQ)
- [x] Duplicate DLQ protection
- [x] Malformed retry payload handling
- [x] Graceful worker shutdown
- [x] Worker-specific integration tests

## In Progress

### Production Hardening
- [ ] Run and validate the standalone worker against the complete local infrastructure
- [ ] Validate worker recovery under real process crashes
- [ ] Add operational metrics for queue depth, retry rates and processing latency
- [ ] Review Redis retention and DLQ operational policies
- [ ] Complete production security hardening

## Pending

### RAG Pipeline
- [ ] Embedding model integration
- [ ] pgvector vector storage
- [ ] Semantic search
- [ ] Tenant-scoped retrieval
- [ ] Metadata filtering
- [ ] Retrieval ranking and optimization
- [ ] RAG response generation with citations

### Agentic AI Architecture
- [ ] LangGraph workflow orchestration
- [ ] Supervisor and planner agents
- [ ] Research agent
- [ ] SQL agent with read-only query execution
- [ ] RAG agent
- [ ] Analyst agent
- [ ] Critic and review agent
- [ ] MCP server integration
- [ ] Human-in-the-loop approval workflows

### Evaluation and Observability
- [ ] RAGAS evaluation
- [ ] Retrieval quality evaluation
- [ ] Agent performance evaluation
- [ ] LangSmith tracing
- [ ] Structured logging and centralized observability
- [ ] Token usage and latency monitoring

### Production Deployment
- [ ] FastAPI and worker containerization
- [ ] Google Cloud Run deployment
- [ ] Cloud SQL integration
- [ ] Google Cloud Storage integration
- [ ] Google Secret Manager
- [ ] GitHub Actions CI/CD
- [ ] Terraform infrastructure
- [ ] Cloud Logging and Monitoring
- [ ] Production deployment and security validation

## Project Timeline

The project follows an eight-week implementation roadmap.

| Week | Milestone | Status |
|---|---|---|
| Week 1 | Project foundation, FastAPI, Docker, PostgreSQL and Redis | Completed |
| Week 2 | Authentication, multi-tenancy, JWT and RBAC | Completed |
| Week 3 | Document management, extraction, chunking and persistence | Completed |
| Week 4 | Document processing reliability, lifecycle and concurrency | Completed |
| Week 5 | Transactional Outbox, Redis messaging and background workers | Completed |
| Week 6 | Embeddings, pgvector and RAG pipeline | Pending |
| Week 7 | LangGraph, MCP, AI agents and evaluation | Pending |
| Week 8 | GCP deployment, CI/CD and production monitoring | Pending |

*Week numbers represent implementation phases, not confirmed calendar completion dates.*

## Current Engineering Metrics

| Metric | Result |
|---|---:|
| Full automated test suite | 232 passed |
| Latest full test execution | 29.77 seconds |
| Document worker integration tests | 29 passed |
| Worker retry integration tests | 9 passed |
| Whitespace validation | Passed |

The latest complete regression run completed with **232 passing tests**.

## Project Architecture

EnterpriseIQ is being developed as a modular monolith with independently executable background workers.

### Current Components

- **API Layer:** FastAPI endpoints and request validation.
- **Security Layer:** JWT authentication, RBAC and tenant isolation.
- **Data Layer:** PostgreSQL and SQLAlchemy.
- **Messaging Layer:** Transactional Outbox and Redis Streams.
- **Document Processing:** Extraction, cleaning, chunking and ingestion.
- **Worker Layer:** Asynchronous processing, leases, retries and failure recovery.
- **Reliability Layer:** Heartbeats, idempotency, message acknowledgement and DLQ.

### Planned Components

- **RAG Layer:** Embeddings, vector retrieval and grounded generation.
- **Agent Layer:** LangGraph workflows and specialized AI agents.
- **Tool Integration:** MCP servers and external research tools.
- **Observability:** LangSmith, structured logging and performance monitoring.
- **Deployment:** Docker and Google Cloud Platform.

## Repository Structure

enterpriseiq-agentic-platform/
│
├── app/
│   ├── api/
│   │   └── v1/
│   ├── core/
│   ├── db/
│   │   └── migrations/
│   ├── models/
│   ├── schemas/
│   ├── services/
│   ├── storage/
│   └── workers/
│       └── document_worker_main.py
│
├── scripts/
│   ├── bootstrap_dev_admin.py
│   └── create_dev_tenant.py
│
├── tests/
│   ├── api/
│   ├── integration/
│   ├── security/
│   ├── unit/
│   └── workers/
│
├── docker-compose.yml
├── alembic.ini
├── pyproject.toml
└── README.md

## Development Setup

### 1. Clone the repository

```bash
git clone https://github.com/sanket4511/enterpriseiq-agentic-platform.git
cd enterpriseiq-agentic-platform
```

### 2. Install dependencies

```bash
uv sync
```

### 3. Configure environment variables

Create a local `.env` file with the required database, Redis and JWT configuration.

Never commit `.env` or expose credentials.

### 4. Start infrastructure

```bash
docker compose up -d
```

### 5. Run database migrations

```bash
uv run alembic upgrade head
```

### 6. Start the FastAPI application

```bash
uv run uvicorn app.main:app --reload
```

### 7. Start the document worker

In a separate terminal:

```bash
uv run python -m app.workers.document_worker_main
```

### 8. Run automated tests

```bash
uv run pytest -v
```

## Engineering Principles

- Multi-tenant data isolation.
- Secure authentication and authorization.
- Asynchronous I/O and background processing.
- Transactional consistency.
- Reliable event-driven communication.
- Idempotent message processing.
- Controlled retries and failure recovery.
- Automated integration and regression testing.
- Modular and independently deployable components.

## Project Goal

Build a production-oriented, secure and scalable Enterprise AI platform combining:

- Retrieval-Augmented Generation (RAG)
- Agentic AI and multi-agent orchestration
- Model Context Protocol (MCP)
- Enterprise document intelligence
- Business data analysis
- Decision intelligence
- Cloud-native deployment

**Development approach:** Modular architecture, tenant isolation, secure data access, reliable asynchronous processing, automated testing and production engineering practices.