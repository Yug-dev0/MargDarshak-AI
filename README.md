<div align="center">

<img src="./logo/banner.svg" alt="MargDarshak-AI" width="560" />

**AI-powered Pan-India logistics intelligence & disaster-resilience platform.**

MargDarshak-AI brings together **H3 spatial risk prediction (RandomForest)**, **dynamic A\* highway rerouting**, **Groq LLM detour intelligence**, and **real-time WebSocket telemetry** to keep critical supply chains moving across India's most disruption-prone terrain.

[![Stars](https://img.shields.io/github/stars/Yug-dev0/MargDarshak-AI?label=Stars&style=flat-square&color=FF5B22)](https://github.com/Yug-dev0/MargDarshak-AI/stargazers)
[![Forks](https://img.shields.io/github/forks/Yug-dev0/MargDarshak-AI?label=Forks&style=flat-square&color=4a9eff)](https://github.com/Yug-dev0/MargDarshak-AI/forks)
[![Issues](https://img.shields.io/github/issues/Yug-dev0/MargDarshak-AI?style=flat-square&color=e3624b)](https://github.com/Yug-dev0/MargDarshak-AI/issues)
[![License](https://img.shields.io/badge/license-MIT-blue?style=flat-square)](./LICENSE)
[![Python](https://img.shields.io/badge/python-3.12-yellow?style=flat-square&logo=python&logoColor=white)](https://python.org)
[![Expo SDK](https://img.shields.io/badge/Expo-SDK%2054-000000?style=flat-square&logo=expo&logoColor=white)](https://expo.dev)

<br />

[**Report a Bug**](https://github.com/Yug-dev0/MargDarshak-AI/issues/new) · [**Request a Feature**](https://github.com/Yug-dev0/MargDarshak-AI/issues/new) · [**API Docs**](http://localhost:8000/docs) · [**Contributing**](./CONTRIBUTING.md)

</div>

---

## Overview

Moving essential commodities—medicines, food grains, fuel, and relief supplies—across India means navigating vastly different geographies and seasonal hazards. Himalayan landslides sever NH-7 and NH-44, monsoon squalls disrupt Western Ghats passes like NH-766 in Wayanad, cyclonic storms flood coastal NH-16, and river basins across Assam and Bihar regularly submerge trunk highways.

**To address this end-to-end**, MargDarshak-AI operates across **four synchronized layers**, ensuring that every weather shift or ground report translates directly into actionable routing decisions:

1. **Web Command Center (`web/`)** — A real-time React + MapLibre GL control tower featuring Pan-India fleet tracking, OSRM road-snapped polylines, H3 disruption heatmaps, region quick-jump controls, and an analytics suite.
2. **Government Fleet Manager (`fleet-manager/`)** — A dedicated provisioning portal backed by its own database (`fleet_manager_db`), allowing authorities to register heavy-duty trucks, 4x4 pickups, ambulances, and NDRF boats across any Indian district.
3. **Offline-First Field Mobile App (`mobile/`)** — An Expo React Native app for field officials to capture geo-tagged hazard photos with an `AsyncStorage` sync queue and a compressed SMS bridge (`NNER|...`) for zero-connectivity zones.
4. **AI & GIS Backend Engine (`backend/`)** — A FastAPI + PostgreSQL/PostGIS service that ingests live Open-Meteo weather, evaluates H3 hexagonal risk cells via RandomForest, computes NetworkX A\* detours, generates Groq AI route alternatives, and streams everything over WebSockets.

---

## Live Platform Previews

### 1. Pan-India Map Command Center
First, dispatchers get a bird's-eye view of all active shipments, live incidents, and H3 risk hexagons across India—complete with one-click regional quick-jumps (*All India*, *Himalayas*, *North-East*, *Western Ghats*, *East Coast*, and *West / Central*).

![MargDarshak-AI Command Center Map](./docs/screenshots/command-center-map.png)

### 2. Operations Analytics & AI Delay Matrix
Beyond live map tracking, the Command Center transitions seamlessly into a multi-state analytics view—surfacing active consignments, ML-predicted delay probabilities, and a real-time reroute audit trail.

![MargDarshak-AI Operations Analytics](./docs/screenshots/operations-analytics.png)

### 3. Government Fleet Manager Portal
Meanwhile, at the provisioning layer, authorities manage national fleet capacity, inspect district-wise deployments, monitor hazard-affected corridors, and track live transit status synced directly to the command center.

![MargDarshak-AI Government Fleet Dashboard](./docs/screenshots/govt-fleet-dashboard.png)

---

## Key Capabilities

### From Prediction to Action (AI & Routing)
- **RandomForest Spatial Risk Scoring** — Evaluates H3 hexagonal grid cells across 25 Indian states & UTs using terrain slope, elevation, baseline susceptibility, live rainfall (1h & 24h), and soil saturation from **Open-Meteo**.
- **Dynamic A\* Highway Rerouting** — Models 62 connected National Highway hubs in NetworkX, setting blocked edges to infinite cost and penalizing hazard-intersecting segments via $C(e) = T_{\text{base}}(e) \cdot (1 + \alpha \cdot R_{\text{hazard}} + \beta \cdot G_{\text{gradient}})$.
- **Groq AI Detour Intelligence** — Generates ranked `OPTIMAL`, `ALTERNATE`, and `LAST_RESORT` highway detour recommendations with human-readable context when a corridor is disrupted.
- **4-Tier Alert Dispatch** — Separates `CRITICAL` hazard events (immediate dispatch with optional AWS SNS) from `INFORMATIONAL` advisories (hourly batched summaries) to eliminate alert fatigue.

### Bridging the Last Mile (Field & Real-Time Telemetry)
- **Sub-Second WebSocket Streaming (`/ws`)** — Pushes `telemetry_update`, `new_incident`, `risk_update`, `reroute_alert`, `incident_image_synced`, and `driver_sms_alert` events to every connected dashboard.
- **Offline Sync & Satellite SMS Bridge** — Queues field reports locally during intermittent connectivity and falls back to a ≤160-character pipe-delimited SMS payload ingested via `/api/v1/sms/webhook` when mobile data is unavailable.

---

## Architecture

As data flows upward from field sensors and weather APIs, each module processes and enriches it before broadcasting live state to operators:

```mermaid
flowchart TD

subgraph web["Web Command Center (React + Vite)"]
  node_map["MapCanvas\nMapLibre GL + Region Bar"]
  node_analytics["AnalyticsDashboard\nDelay Matrix · Reroute Audit"]
  node_ws_hook["useWebSocket\nLive Event Stream"]
  node_fleet_hook["useFleetStatus / useHazardMap"]
end

subgraph govt["Govt Fleet Manager"]
  node_govt_ui["VAHAN-Style Portal\nProvisioning & Transit Log"]
end

subgraph mobile["Mobile Field App (Expo)"]
  node_mapscreen["MapScreen\nLive Fleet Map"]
  node_fieldreport["FieldReportScreen\nPhoto + GPS + Offline Queue"]
  node_sms["SMS Bridge\nCompressed Payload"]
end

subgraph backend["FastAPI Backend"]
  node_api["REST Routers\ntelemetry · incidents · routing · govt"]
  node_ws["WebSocket Manager\n/ws broadcast"]
  node_risk["RiskEngine\nRandomForest H3 Scoring"]
  node_router["RoutingEngine\nA* Graph + Groq AI"]
  node_alerts["AlertDispatcher\nCritical & Batched SNS"]
  node_scheduler["Scheduler\n30m Open-Meteo Sweep"]
end

subgraph data["Data Layer"]
  node_pg[("PostgreSQL 16\n+ PostGIS 3.4")]
  node_govt_db[("Fleet Manager DB\nProvisioning Store")]
end

node_ws_hook -->|"WebSocket"| node_ws
node_fleet_hook -->|"REST"| node_api
node_govt_ui -->|"REST + WS"| node_api
node_map --> node_ws_hook
node_analytics --> node_fleet_hook
node_mapscreen -->|"REST"| node_api
node_fieldreport -->|"POST /incident"| node_api
node_sms -->|"POST /sms/webhook"| node_api
node_api --> node_risk
node_api --> node_router
node_risk --> node_alerts
node_scheduler --> node_risk
node_api --> node_pg
node_api --> node_govt_db
node_ws --> node_ws_hook
```

---

## Tech Stack

| Layer | Technology |
| --- | --- |
| **Database** | PostgreSQL 16 + PostGIS 3.4 (dual-DB architecture: operational + fleet provisioning) |
| **Backend** | Python 3.12, FastAPI, SQLAlchemy (async), GeoAlchemy2, Alembic, APScheduler |
| **AI / Routing** | scikit-learn RandomForest, H3 v4, NetworkX A\*, Shapely, Groq LLM, Open-Meteo, OSRM |
| **Web Command Center** | React 19, Vite 8, MapLibre GL JS, Turf.js |
| **Govt Fleet Portal** | React 19, Vite 8 |
| **Mobile Field App** | React Native, Expo SDK 54, `react-native-maps`, `expo-sqlite`, AsyncStorage |
| **Cloud / Infra** | Docker Compose, AWS CDK (`infra/`), Kinesis, Redshift, Step Functions, SNS |

---

## Quick Start

### Prerequisites
- [Docker Desktop](https://www.docker.com/products/docker-desktop/) (PostgreSQL 16 + PostGIS 3.4)
- [Python](https://www.python.org/) ≥ 3.11 (tested on 3.12)
- [Node.js](https://nodejs.org/) ≥ 18
- [Expo Go](https://expo.dev/go) (optional, for mobile preview)

### 1. Start PostGIS Database
```bash
docker compose up -d
```
If you already have a native PostgreSQL server on port `5432`, map Docker to `5433` in `docker-compose.override.yml` and ensure the second database `fleet_manager_db` exists:
```bash
docker exec margdarshak-db psql -U margdarshak -d margdarshak_ai -c "CREATE DATABASE fleet_manager_db;"
```

### 2. Configure & Launch Backend
```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt

cp .env.example .env
# Optional: add GROQ_API_KEY=... to backend/.env for AI detour recommendations

alembic upgrade head
alembic -c alembic_govt.ini upgrade head
python reseed.py            # Seeds Pan-India H3 cells, highways, vehicles & govt fleet
uvicorn app.main:app --reload --port 8000
```
API docs are available at `http://localhost:8000/docs`.

### 3. Launch Web Command Center
```bash
cd web
npm install
npm run dev
```
Opens at `http://localhost:5173` (or next available port).

### 4. Launch Govt Fleet Manager Portal
```bash
cd fleet-manager
npm install
npm run dev
```
Opens at `http://localhost:5174`.

### 5. Launch Mobile Field App (Optional)
```bash
cd mobile
npm install
npx expo start
```

---

## Key API Endpoints

| Method | Endpoint | Description |
| --- | --- | --- |
| `GET` | `/health` | Basic liveness probe |
| `GET` | `/health/ready` | Readiness probe verifying both PostGIS & Govt DB connectivity |
| `GET` | `/api/v1/map-state` | Active vehicles and open incidents across India |
| `POST` | `/api/v1/telemetry` | Ingest a live vehicle GPS ping |
| `GET` | `/api/v1/incidents` | List incidents with optional status & type filters |
| `POST` | `/api/v1/incident` | Submit a geo-tagged incident report with optional photo |
| `PATCH` | `/api/v1/incidents/{incident_id}/status` | Update incident resolution status (`open` / `in_progress` / `resolved`) |
| `POST` | `/api/v1/sms/webhook` | Twilio webhook for compressed offline SMS reports |
| `GET` | `/api/v1/analytics/hazard-map` | Pan-India H3 hazard polygons & risk scores (GeoJSON) |
| `POST` | `/api/v1/analytics/evaluate-grid` | Trigger live Open-Meteo + RandomForest grid evaluation |
| `GET` | `/api/v1/routing/hubs` | Directory of 62 connected Pan-India National Highway hubs |
| `GET` | `/api/v1/routing/fleet-status` | Active trips, routes, and delay states |
| `POST` | `/api/v1/routing/trips` | Dispatch a new shipment and compute its initial A\* route |
| `PATCH` | `/api/v1/routing/trips/{trip_id}/status` | Update trip status (`IN_TRANSIT`, `PENDING`, `COMPLETED`) |
| `POST` | `/api/v1/routing/calculate-route` | Compute optimal A\* detour avoiding hazards |
| `GET` | `/api/v1/routing/trip/{trip_id}/alternatives` | Generate Groq AI detour options for a blocked trip |
| `GET` | `/api/v1/govt/dashboard-summary` | National KPI blocks and district deployment stats |
| `POST` | `/api/v1/govt/fleet` | Register a government vehicle and sync to operational DB |
| `WS` | `/ws` | Real-time WebSocket stream for all dashboards |

---

## Testing & Verification

```bash
# Backend unit & API tests
cd backend && pytest -v

# Web Command Center lint & production build
cd web && npm run lint && npm run build

# Government Fleet Manager lint & production build
cd fleet-manager && npm run lint && npm run build
```

---

## License

See [LICENSE](./LICENSE) for details.
