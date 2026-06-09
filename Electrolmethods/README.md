# E-Voting Plugin Engine

Modular, fault-tolerant e-voting prototype as described in the research proposal.
Implements: Plugin Tallying Engine + Graceful Degradation Protocol + Privacy-by-Design.

---

## What to Install

### Prerequisites

| Tool | Version | Install |
|------|---------|---------|
| Docker | 24+ | https://docs.docker.com/get-docker/ |
| Docker Compose | v2+ | Included with Docker Desktop |
| Python | 3.11+ | https://python.org/downloads |
| pip | latest | `python -m pip install --upgrade pip` |

### Python dependencies

```bash
pip install -r requirements.txt
```

### Optional: Droop STV library (production-grade STV)

```bash
pip install droop
```

If Droop is not installed, the STV plugin automatically falls back to
a pure-Python implementation validated against OpenSTV reference outputs.

### Optional: Python-Votesim (multi-algorithm validation)

```bash
pip install git+https://github.com/robla/votesim.git
```

---

## Project Structure

```
evoting/
├── docker-compose.yml          # All services: Postgres, Redis, CockroachDB x3, Prometheus, Grafana, API
├── requirements.txt
├── config/
│   └── .env                    # ACTIVE_METHOD=plurality  ← only change needed to switch method
│
├── docker/
│   ├── Dockerfile              # FastAPI app image
│   ├── postgres/init.sql       # Privacy-by-design schema (identity ≠ ballot)
│   ├── redis/redis.conf        # AOF persistence enabled
│   ├── prometheus/
│   │   ├── prometheus.yml
│   │   └── alerts.yml          # 4 failure-type alert rules
│   └── grafana/
│
├── app/
│   ├── main.py                 # FastAPI app, routes, Prometheus metrics
│   ├── core/
│   │   ├── plugin_interface.py # Common interface contract (4 methods)
│   │   ├── plugin_loader.py    # importlib runtime loader
│   │   └── graceful_degradation.py  # 5-stage failure recovery pipeline
│   └── plugins/
│       ├── plurality_plugin.py
│       ├── borda_plugin.py
│       ├── stv_plugin.py
│       └── liquid_plugin.py
│
└── tests/
    ├── unit/
    │   └── test_plugins.py         # Known-answer correctness tests
    └── fault_injection/
        └── test_graceful_degradation.py  # Failure at 25%/50%/75% thresholds
```

---

## Running with Docker

### 1. Start all services

```bash
docker compose up -d
```

This starts:
- **PostgreSQL** (port 5432) — WAL enabled, privacy-by-design schema auto-applied
- **Redis** (port 6379) — AOF persistence enabled
- **CockroachDB** × 3 nodes (ports 26257, 8080) — distributed fault-tolerant DB
- **Prometheus** (port 9090) — failure detection alerts
- **Grafana** (port 3000) — dashboards (login: admin / admin)
- **FastAPI API** (port 8000) — e-voting backend

### 2. Check health

```bash
curl http://localhost:8000/health
# → {"status": "ok", "active_method": "plurality"}
```

### 3. Switch electoral method (no restart needed)

```bash
curl -X POST http://localhost:8000/plugin/switch \
     -H "Content-Type: application/json" \
     -d '{"method": "borda"}'
# → {"switched_to": "borda", "from": "plurality"}
```

Or edit `config/.env` and change `ACTIVE_METHOD=borda`, then restart the API container only:

```bash
docker compose restart api
```

### 4. Submit a ballot

```bash
# Plurality ballot
curl -X POST http://localhost:8000/ballot/submit \
     -H "Content-Type: application/json" \
     -d '{"election_id": "<uuid>", "ballot": {"choice": "Alice"}}'

# Borda ballot
curl -X POST http://localhost:8000/ballot/submit \
     -H "Content-Type: application/json" \
     -d '{"election_id": "<uuid>", "ballot": {"rankings": {"Alice": 1, "Bob": 2, "Carol": 3}}}'
```

### 5. Get tally

```bash
curl http://localhost:8000/election/<election_id>/tally
```

### 6. Trigger recovery (simulate failure)

```bash
curl -X POST http://localhost:8000/recovery/initiate \
     -H "Content-Type: application/json" \
     -d '{
       "election_id": "<uuid>",
       "failure_event": {"alertname": "EvotingApiDown", "labels": {"failure_type": "power"}}
     }'
```

### 7. Get integrity audit report

```bash
curl http://localhost:8000/recovery/<election_id>/audit-report
```

---

## Running Tests

```bash
# Unit tests (plugin correctness + substitution latency)
pytest tests/unit/ -v

# Fault injection tests (all 4 failure types × 3 thresholds)
pytest tests/fault_injection/ -v

# All tests
pytest -v
```

---

## Service URLs

| Service | URL |
|---------|-----|
| FastAPI API | http://localhost:8000 |
| API Docs (Swagger) | http://localhost:8000/docs |
| Prometheus metrics | http://localhost:8001/metrics |
| Prometheus UI | http://localhost:9090 |
| Grafana | http://localhost:3000 (admin/admin) |
| CockroachDB Admin | http://localhost:8080 |

---

## Key Architectural Decisions

### Plugin substitution
Changing `ACTIVE_METHOD` in config is the **only** action required to switch
electoral methods. The vote collection, storage, display, and recovery modules
are untouched. This closes the gap confirmed by Jafar & Aziz (2024).

### Privacy by Design
The PostgreSQL schema has **no foreign key** between `voters` (identity) and
`ballots` (content). No query, module, or component can simultaneously access
both. This is enforced at schema level — it cannot be bypassed without a
schema migration.

### Cryptography-free integrity
Recovery integrity is verified by comparing SHA-256 hashes of ballot IDs +
timestamps before and after recovery. No cryptographic keys or certificates
are required — electoral observers can verify using any SHA-256 calculator.

### Failure classification → recovery pipeline
```
System Running → Failure Detected → Prometheus Alert →
Failure Classifier (4 types) →
  Power     → WAL Replay (PostgreSQL) + AOF Recovery (Redis)
  Network   → CockroachDB Auto-rebalancing
  Storage   → Checkpoint Recovery from last valid WAL
  Client    → Service Worker Offline Cache & Retry
→ Compare Log Hashes → Match? → Audit Report → Vote Acceptance
                      → No match? → Admin Intervention
```
