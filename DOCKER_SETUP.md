# BizScope AI — Portable Docker Setup Guide (Any PC)

This package includes everything needed to build and run **BizScope AI** (PostgreSQL + FastAPI Backend + React Nginx Frontend) on any Windows, macOS, or Linux PC with Docker Desktop or Docker Engine.

## 1. Prerequisites on the Target PC
- **Docker Desktop** (Windows/macOS) or **Docker Engine + Compose v2** (Linux)

## 2. Configure Environment (Optional Keys)
In the extracted project root folder:

```bash
cp .env.example .env
```
*(On Windows PowerShell: `Copy-Item .env.example .env`)*

Open `.env` and optionally set:
- `GOOGLE_PLACES_API_KEY` — for live Google Business discovery
- `PAGESPEED_API_KEY` — for Google PageSpeed mobile scores
- `SECRET_KEY` — set a long random string before exposing externally
- `POSTGRES_PASSWORD` — set a strong database password

## 3. Build & Start Everything in One Command

```bash
docker compose up --build -d
```

Docker will automatically:
1. Start **PostgreSQL 16** (`db`) and wait until healthy.
2. Build **FastAPI Backend** (`backend`) with Python 3.12 and all libraries from `backend/requirements.txt`, run `alembic upgrade head`, seed the optional demo account (`SEED_DEMO_DATA=true`), and launch Uvicorn on port `8000`.
3. Build **React TypeScript Frontend** (`frontend`) with Node 22, compile Vite production assets, and serve them via Nginx on port `3000` (proxying `/api/` to `backend:8000`).

## 4. Access the Application
- **Web App**: `http://localhost:3000`
- **Backend API Docs**: `http://localhost:8000/docs`
- **Demo Account** *(if `SEED_DEMO_DATA=true`)*: `demo@bizscope.example.com` / `DemoPass123!`

## 5. Useful Docker Commands

- View logs: `docker compose logs -f`
- Stop containers (keeps database & exports): `docker compose down`
- Stop and delete database volumes: `docker compose down -v`
