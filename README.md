# EnterpriseIQ

**Enterprise AI Research & Decision Intelligence Platform**

EnterpriseIQ is a multi-tenant AI-powered research and decision intelligence platform designed to help organizations analyze internal documents, retrieve information, investigate business questions, and generate actionable insights.

## Technology Stack

- Python 3.12
- FastAPI
- Pydantic Settings
- LangGraph
- PostgreSQL
- pgvector
- Redis
- SQLAlchemy
- Alembic
- Docker
- Google Cloud Platform (GCP)
- GitHub Actions

## Current Development Status

### Completed

- [x] Project initialization and Git setup
- [x] Python environment setup
- [x] FastAPI application foundation
- [x] Configuration management
- [x] Docker Compose setup
- [x] PostgreSQL database integration
- [x] Redis connectivity
- [x] SQLAlchemy asynchronous database integration
- [x] Alembic database migrations
- [x] Multi-tenant database architecture
- [x] JWT authentication
- [x] Argon2 password hashing
- [x] Role-Based Access Control (RBAC)
- [x] Tenant-scoped user management
- [x] Tenant-scoped role management
- [x] Permission-based authorization
- [x] Document upload API
- [x] Local document storage
- [x] SHA-256 document checksum
- [x] PDF, DOCX, TXT and CSV text extraction
- [x] Text cleaning and preprocessing
- [x] Recursive text chunking
- [x] PostgreSQL document chunk persistence
- [x] Chunk UPSERT and ID preservation
- [x] Document lifecycle management
- [x] Worker concurrency protection
- [x] Database transaction rollback and batch atomicity tests

### In Progress

- [ ] Finalize document processing reliability
- [ ] Transactional Outbox implementation
- [ ] Redis background job publishing
- [ ] Background worker architecture
- [ ] Job retry and failure handling
- [ ] Worker crash recovery

### Pending

**RAG Pipeline**
- [ ] Embedding model integration
- [ ] pgvector vector storage
- [ ] Semantic search
- [ ] Tenant-scoped retrieval
- [ ] Metadata filtering
- [ ] Retrieval ranking and optimization
- [ ] RAG response generation with citations

**Agentic AI Architecture**
- [ ] LangGraph workflow orchestration
- [ ] Supervisor and planner agents
- [ ] Research agent
- [ ] SQL agent with read-only query execution
- [ ] RAG agent
- [ ] Analyst agent
- [ ] Critic and review agent
- [ ] MCP server integration
- [ ] Human-in-the-loop approval workflows

**Evaluation & Observability**
- [ ] RAGAS evaluation
- [ ] Retrieval quality evaluation
- [ ] Agent performance evaluation
- [ ] LangSmith tracing
- [ ] Structured logging
- [ ] Token usage and latency monitoring

**Production Deployment**
- [ ] FastAPI and worker containerization
- [ ] Google Cloud Run deployment
- [ ] Cloud SQL integration
- [ ] Google Cloud Storage integration
- [ ] Google Secret Manager
- [ ] GitHub Actions CI/CD
- [ ] Terraform infrastructure
- [ ] Cloud Logging and Monitoring
- [ ] Production security hardening

## Project Timeline

The project follows an eight-week implementation roadmap.

| Week | Milestone | Status |
|---|---|---|
| Week 1 | Project foundation, FastAPI, Docker, PostgreSQL and Redis | Completed |
| Week 2 | Authentication, multi-tenancy, JWT and RBAC | Completed |
| Week 3 | Document management, extraction, chunking and persistence | Completed |
| Week 4 | Worker reliability, lifecycle, concurrency and UPSERT | In Progress |
| Week 5 | Transactional Outbox and background job processing | Pending |
| Week 6 | Embeddings, pgvector and RAG pipeline | Pending |
| Week 7 | LangGraph, MCP, AI agents and evaluation | Pending |
| Week 8 | GCP deployment, CI/CD and production monitoring | Pending |

*Week numbers represent planned implementation phases, not confirmed calendar completion dates.*

## Current Engineering Metrics

| Metric | Result |
|---|---:|
| Automated tests passed | 158 |
| Full test suite execution | 14.79 seconds |
| Document processor tests | 7 passed |
| Chunk storage tests | 7 passed |
| Ingestion persistence tests | 2 passed |

All 158 tests passed in the latest full regression run.

## Project Architecture

The planned platform architecture includes:

- **API Layer:** FastAPI endpoints and authentication.
- **Security Layer:** Multi-tenancy, JWT and RBAC.
- **Data Layer:** PostgreSQL and pgvector.
- **Cache and Messaging:** Redis.
- **Document Processing:** Extraction, cleaning, chunking and ingestion.
- **RAG Layer:** Embeddings, retrieval and grounded generation.
- **Agent Layer:** LangGraph workflows and specialized AI agents.
- **Tool Integration:** MCP servers and external research tools.
- **Deployment:** Docker and Google Cloud Platform.

## Repository Structure

```text
enterpriseiq-agentic-platform/
├── app/
│   ├── api/
│   ├── core/
│   ├── db/
│   ├── models/
│   ├── schemas/
│   ├── services/
│   └── storage/
├── tests/
│   ├── api/
│   ├── integration/
│   ├── security/
│   └── unit/
├── docker-compose.yml
├── alembic.ini
├── pyproject.toml
├── README.md
└── .env
```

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

Do not commit `.env` or expose credentials.

### 4. Start infrastructure

```bash
docker compose up -d
```

### 5. Run database migrations

```bash
uv run alembic upgrade head
```

### 6. Start FastAPI

```bash
uv run uvicorn app.main:app --reload
```

### 7. Run tests

```bash
uv run pytest -v
```

## Project Goal

Build a production-oriented, secure and scalable Enterprise AI platform combining:

- Retrieval-Augmented Generation (RAG)
- Agentic AI and multi-agent orchestration
- Model Context Protocol (MCP)
- Enterprise document intelligence
- Business data analysis
- Decision intelligence
- Cloud-native deployment

**Development approach:** Modular architecture, tenant isolation, secure data access, automated testing and production engineering practices.