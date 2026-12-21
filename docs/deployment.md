# BizScope AI — Deployment & Operations Guide

## 1. Recommended Initial Production Stack

| Layer | Provider | Notes |
|---|---|---|
| Frontend | Cloudflare Pages / Static Workers | Connected to GitHub `frontend/`, `npm run build` -> `dist/` |
| Backend | Render Python Web Service | Connected to GitHub `backend/`, `uvicorn app.main:app --host 0.0.0.0 --port $PORT` |
| Database | Supabase Managed PostgreSQL | Use pooled or direct connection string (`postgresql+asyncpg://...`) |
| Exports | Local disk / S3-compatible R2 | Configurable storage directory or S3 adapter |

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

## 3. Rollback Procedure

1. In Render / host dashboard, roll back to the previous healthy release commit.
2. If a database migration introduced breaking changes, run `alembic downgrade -1` using a one-off shell after taking a snapshot.
3. Restore from daily PostgreSQL backup if data corruption occurred.
