# Notes API - Deploy and Observe (ESOF401 Final Project)

Student: **YOUR_NAME** - ID: **YOUR_STUDENT_ID**

A small Flask notes service that is packaged with **Docker**, built/tested/packaged by
**GitHub Actions**, monitored with **Prometheus + Grafana**, and (bonus) has its logs
collected by **Promtail → Loki** and searched in Grafana.

| Phase | Tool | Config file |
|-------|------|-------------|
| Packaging | Docker + Compose | `Dockerfile`, `docker-compose.yml` |
| Deployment (CI/CD) | GitHub Actions | `.github/workflows/ci.yml` |
| Monitoring | Prometheus + Grafana | `prometheus/prometheus.yml`, `prometheus/alerts.yml`, `grafana/` |
| Logging (bonus) | Grafana Loki + Promtail | `loki/loki-config.yml`, `promtail/promtail-config.yml` |

## Architecture

```mermaid
flowchart LR
    Dev[Developer] -- git push --> GH[GitHub repo]
    GH -- triggers --> CI["GitHub Actions<br/>build → test → package"]
    CI -- docker push --> GHCR[(GHCR image)]

    subgraph Compose[docker compose]
      App["notes-app :5000<br/>/notes /health /metrics"]
      Prom[Prometheus :9090]
      Promtail[Promtail]
      Loki[Loki :3100]
      Graf[Grafana :3000]
      Vol[(applogs volume)]
    end

    Prom -- scrapes /metrics every 5s --> App
    App -- JSON logs --> Vol
    Promtail -- reads --> Vol
    Promtail -- push --> Loki
    Graf -- PromQL --> Prom
    Graf -- LogQL --> Loki
```

## Run everything

Requirements: Docker with Compose, 8 GB RAM.

```bash
cp .env.example .env          # then put your student ID (and a Grafana password) in .env
docker compose up --build -d
./scripts/generate_traffic.sh # normal requests, 404/400 warnings, 500 errors, slow requests
```

| Service | URL |
|---------|-----|
| App | http://localhost:5000/health |
| Metrics | http://localhost:5000/metrics |
| Prometheus | http://localhost:9090 (Status → Targets, Alerts) |
| Grafana | http://localhost:3000 (login from `.env`, default `admin` / `admin`) |

The Grafana dashboard **"Notes App Monitoring"** and both data sources are provisioned
automatically. Before taking screenshots, replace `YOUR_NAME (YOUR_STUDENT_ID)` in the
title inside `grafana/dashboards/notes-dashboard.json` and restart Grafana
(`docker compose restart grafana`).

Stop: `docker compose down` (add `-v` to also delete stored data).

## API

| Method | Path | Description |
|--------|------|-------------|
| GET | `/health` | status, student id, note count, uptime |
| GET | `/metrics` | Prometheus metrics |
| GET / POST | `/notes` | list / create (`{"title": "...", "content": "..."}`) |
| GET / DELETE | `/notes/<id>` | read / delete |
| GET | `/demo/slow`, `/demo/error` | helpers that create a ~2 s request and a 500 error for the demo |

Logs are one JSON object per line, e.g.
`{"timestamp": "...", "level": "WARNING", "message": "note not found", "student_id": "...", "note_id": 99999}`.

## Tests

```bash
pip install -r requirements.txt
pytest -v
```

## Useful queries for the demo / screenshots

PromQL (Prometheus or Grafana → Explore):

```
sum by (endpoint) (rate(http_requests_total[1m]))
histogram_quantile(0.95, sum by (le) (rate(http_request_duration_seconds_bucket[1m])))
sum(rate(http_requests_total{status=~"5.."}[1m]))
```

LogQL (Grafana → Explore → Loki):

```
{job="notes-app"}                              # all logs (search)
{job="notes-app", level="ERROR"}               # filter by level
{job="notes-app"} | json | status = 500        # filter by a JSON field
{job="notes-app"} |= "not found"               # free-text search
```

## CI/CD pipeline

`.github/workflows/ci.yml` runs on every push and pull request:
**build** (install + compile) → **test** (`pytest`) → **package** (build image, smoke-test
`/health` inside the container, and on `main` push it to `ghcr.io/<owner>/<repo>`).
No secrets are stored in the repo: the push uses the built-in `GITHUB_TOKEN`.

## Design notes

- Gunicorn runs **one worker with threads**: notes are kept in memory and
  `prometheus_client` counts per process, so more workers would split the data.
- `/health` and `/metrics` are not written to the log, so Prometheus scrapes do not flood Loki.
- Metric labels use the route pattern (`/notes/<int:note_id>`), not the raw URL, to keep
  cardinality low.
