# BizScope AI — Deployment & Operations Guide

## 1. Recommended Initial Production Stack

| Layer | Provider | Notes |
|---|---|---|
| Frontend | Netlify | Repository-root `netlify.toml` builds the Vite SPA from `frontend/` and publishes `dist/` |
| Backend | Render Python Web Service | Connected to GitHub `backend/`, `uvicorn app.main:app --host 0.0.0.0 --port $PORT` |
| Database | Managed PostgreSQL | Use a persistent managed database and an async SQLAlchemy URL (`postgresql+asyncpg://...`) |
| Backend files and exports | Render persistent disk | The app writes to local paths; ephemeral service files are not durable across deploys |

> [!IMPORTANT]
> Free tiers on Render and Supabase are suitable only for initial testing and demos (Render free instances spin down after inactivity; Supabase free tier pauses on inactivity and has storage caps). Upgrade to paid tiers before onboarding commercial customers.
> Keep `AI_PROVIDER=disabled` or `cloud_openai_compatible` on memory-constrained servers; do not run local GGUF models on low-RAM production containers.

## 2. Production Environment Checklist

- Set `APP_ENV=production` and `DEBUG=false`.
- Generate a 48+ byte random `SECRET_KEY`.
- Set `CORS_ORIGINS` strictly to your frontend HTTPS origin(s).
- Set `DATABASE_URL` to your PostgreSQL URL (`postgresql+asyncpg://...`).
- Run migrations on deploy: `alembic upgrade head`.
- Verify `/api/health` returns `200 OK` with `database: "connected"`.

## 3. Netlify Frontend + Render API

The FastAPI application is not deployed by Netlify's static-site build. Deploy the frontend to Netlify and the API to Render; do not use SQLite or depend on local export files for production data on an ephemeral service.

1. Connect this GitHub repository to Netlify. The checked-in `netlify.toml` selects `frontend/`, builds with Node.js 22, publishes `dist/`, and routes SPA paths to `index.html`.
2. Deploy the backend using the existing `render.yaml` Blueprint. Provision a persistent managed PostgreSQL database and set Render's `DATABASE_URL` to its SQLAlchemy async URL. Render runs `alembic upgrade head` during the backend build.
3. In Netlify, set the build environment variable `VITE_API_BASE_URL` to the Render API's complete base URL, ending in `/api` (for example, `https://<your-render-service>.onrender.com/api`). Set it for production and any deploy-preview contexts you use, then trigger a new deploy; Vite embeds this value at build time.
4. In Render, set `CORS_ORIGINS` to the exact HTTPS origin of the Netlify site and any production custom domain, comma-separated with no wildcard. Set `FRONTEND_URL` to the primary frontend origin if the deployment uses it.
5. Add optional API credentials only to the backend's secret environment. A `VITE_` variable is public in the built JavaScript; only use a browser key there if it is restricted to the required API and your allowed referrers.
6. Test the deployed frontend's login, API health endpoint, contact form, and admin inbox. Confirm database migrations and backups before production use.

## 4. Rollback Procedure

1. In Render / host dashboard, roll back to the previous healthy release commit.
2. If a database migration introduced breaking changes, run `alembic downgrade -1` using a one-off shell after taking a snapshot.
3. Restore from daily PostgreSQL backup if data corruption occurred.
