# CLAUDE.md

This file provides guidance to Claude (claude.ai/code) when working with code in this repository.

## Project Overview

A distributed, high-concurrency **dual-platform AI account pool system** supporting **Cursor** and **Windsurf** (Codeium). The system focuses on:

1. **Account Pool Management** — Checkout/checkin API for channel services to borrow account credentials
2. **Automated Registration** — Playwright RPA for Cursor and Windsurf account registration
3. **Pool Health Monitoring** — Auto-replenishment, zombie cleanup, quota reset scheduling

**Note:** The CCS protocol layer (ConnectRPC + Protobuf) is handled by the channel service, not this system. This system only manages account credentials (`access_token` + `machine_id` for Cursor, `access_token` for Windsurf).

## Commands

### Backend (Master Node)

```bash
# Install dependencies
pip install -r requirements.txt

# Start infrastructure (PostgreSQL + Redis)
docker-compose up -d postgres redis

# Initialize database
python -m master.scripts.init_db

# Run Master API (development)
uvicorn master.main:app --host 0.0.0.0 --port 8000 --reload

# Run all services via Docker Compose
docker-compose up -d
```

### Database Migrations (Alembic)

```bash
# Apply migrations
alembic upgrade head

# Create new migration
alembic revision --autogenerate -m "description"

# Downgrade one step
alembic downgrade -1
```

### Testing

```bash
# Run all unit tests
pytest tests/unit -q

# Run a single test file
pytest tests/unit/test_phase1.py -q

# Run a single test function
pytest tests/unit/test_phase1.py::test_function_name -q

# Run integration tests (requires running services)
RUN_INTEGRATION_TESTS=1 pytest tests/integration -q

# Run contract/route registry tests
pytest tests/unit/test_route_registry.py -q

# Update route contract snapshot (after backend API changes)
python scripts/update_route_contract_snapshot.py
```

### Frontend

```bash
cd frontend

# Install dependencies
npm install

# Development server
npm run dev

# Build for production
npm run build

# Lint
npm run lint

# Format
npm run format
```

## Architecture

### Three-Node Design

```
Master Node (host machine)
  ├── FastAPI REST API       → asset/task/account management
  ├── API Proxy Layer        → OpenAI-compatible /v1/chat/completions
  ├── arq + Redis            → async task queue
  └── Docker SDK             → spawns/destroys Worker containers

Worker Node (ephemeral Docker containers, auto_remove=True)
  └── Playwright RPA         → account registration, credential extraction

Infrastructure (docker-compose)
  ├── PostgreSQL             → persistent storage
  └── Redis                  → queue + cache
```

### Key Directories

- **`master/api/`** — FastAPI route handlers (tasks, accounts, assets, pool checkout/checkin, proxy endpoints)
- **`master/core/`** — Config (`pydantic-settings`), async DB (`SQLAlchemy + asyncpg`), Redis pool, Docker scheduler, quota middleware
- **`master/models/`** — SQLAlchemy ORM models; enums in `enums.py`
- **`master/services/`** — Business logic: pool managers, card circuit breaker, auto-replenishment scheduler, arq worker entry, workflow orchestrator
- **`worker/bot/plugins/`** — Platform-specific RPA bots (`cursor_bot.py`, `windsurf_bot.py`)
- **`tests/unit/route_contract_snapshot.json`** — Route contract snapshot; auto-updated by CI when `master/api/` changes

### Dual-Platform Technical Differences

| | Cursor | Windsurf |
|---|---|---|
| Credentials | `access_token` + `machine_id` (paired) | `access_token` only |
| Token expiry | 24h — auto-refresh via Worker re-login | No fixed expiry |
| Pool Manager | `CursorPoolManager` (credit-based scheduling) | `WindsurfPoolManager` (quota-based scheduling) |

### Task State Machine

Full state transition rules are documented in `docs/task_status_machine_guide.md`. Always update that doc before adding new Worker states or modifying callback protocols.

### Route Contract Governance

`scripts/update_route_contract_snapshot.py` (and `.ps1`) regenerates `tests/unit/route_contract_snapshot.json`. CI auto-runs this when `master/api/` changes. `tests/unit/test_route_registry.py` validates frontend API calls against this snapshot.

## Coding Constraints (from .cursorrules)

- **Python 3.11+**, strictly typed with type hints; pure `async/await` architecture
- **No single `.py` file may exceed 500 lines** — refactor into submodules if approaching limit
- All logging via `loguru`; no `print` or `logging`
- `snake_case` for variables/functions/files, `PascalCase` for classes, `UPPER_SNAKE_CASE` for constants
- All `httpx`, DB session, and browser connections must use `async with` or explicit `finally` cleanup
- Use `tenacity` for retries with exponential backoff on network/RPA calls
- Always set explicit `timeout` on all external requests
- Worker containers launched with `auto_remove=True`, `detach=True`; no sensitive data written to disk
