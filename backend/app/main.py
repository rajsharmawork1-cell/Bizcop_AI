from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from sqlalchemy import text
from starlette.middleware.base import BaseHTTPMiddleware

import app.models  # noqa: F401
import app.services.admin_governance  # noqa: F401 — register ORM immutability listeners
from app.api import (
    admin,
    ai,
    audits,
    auth,
    contact,
    dashboard,
    discovery,
    leads,
    remote_jobs,
    reports,
    security_center,
    social,
    staff,
)
from app.core.config import get_settings
from app.db.base import Base
from app.db.session import AsyncSessionLocal, engine


def _ensure_business_monitoring_columns_sync(sync_conn: Any) -> None:
    dialect = sync_conn.dialect.name
    if dialect == "sqlite":
        res = sync_conn.execute(text("PRAGMA table_info(businesses)"))
        existing = {row[1] for row in res.fetchall()}
        if "is_monitored" not in existing:
            sync_conn.execute(
                text("ALTER TABLE businesses ADD COLUMN is_monitored BOOLEAN NOT NULL DEFAULT 0")
            )
        if "monitoring_stage" not in existing:
            sync_conn.execute(
                text("ALTER TABLE businesses ADD COLUMN monitoring_stage VARCHAR(40)")
            )
        if "monitored_at" not in existing:
            sync_conn.execute(
                text("ALTER TABLE businesses ADD COLUMN monitored_at DATETIME")
            )

        user_cols = {
            row[1] for row in sync_conn.execute(text("PRAGMA table_info(users)")).fetchall()
        }
        if "account_status" not in user_cols:
            sync_conn.execute(
                text("ALTER TABLE users ADD COLUMN account_status VARCHAR(30) NOT NULL DEFAULT 'ACTIVE'")
            )
        if "token_version" not in user_cols:
            sync_conn.execute(
                text("ALTER TABLE users ADD COLUMN token_version INTEGER NOT NULL DEFAULT 1")
            )
        if "reporting_manager_id" not in user_cols:
            sync_conn.execute(
                text("ALTER TABLE users ADD COLUMN reporting_manager_id VARCHAR(36)")
            )
        if "mfa_enabled" not in user_cols:
            sync_conn.execute(
                text("ALTER TABLE users ADD COLUMN mfa_enabled BOOLEAN NOT NULL DEFAULT 0")
            )
        if "mfa_secret_encrypted" not in user_cols:
            sync_conn.execute(
                text("ALTER TABLE users ADD COLUMN mfa_secret_encrypted VARCHAR(500)")
            )
        if "profile_image_path" not in user_cols:
            sync_conn.execute(
                text("ALTER TABLE users ADD COLUMN profile_image_path VARCHAR(500)")
            )

        sp_cols = {
            row[1] for row in sync_conn.execute(text("PRAGMA table_info(social_profiles)")).fetchall()
        }
        for col_name, ddl in (
            ("normalized_url", "VARCHAR(600)"),
            ("source_page_url", "VARCHAR(600)"),
            ("verification_status", "VARCHAR(40) NOT NULL DEFAULT 'Pending'"),
            ("identity_match_status", "VARCHAR(40) NOT NULL DEFAULT 'Pending'"),
            ("corrected_by_user_id", "VARCHAR(36)"),
            ("corrected_at", "DATETIME"),
            ("audit_notes", "TEXT"),
        ):
            if col_name not in sp_cols:
                sync_conn.execute(text(f"ALTER TABLE social_profiles ADD COLUMN {col_name} {ddl}"))

        spa_cols = {
            row[1]
            for row in sync_conn.execute(text("PRAGMA table_info(social_profile_audits)")).fetchall()
        }
        for col_name, ddl in (
            ("audit_session_id", "VARCHAR(36)"),
            ("activity_status", "VARCHAR(40)"),
            ("last_post_date", "DATETIME"),
            ("posts_30_days", "INTEGER"),
            ("posts_90_days", "INTEGER"),
            ("follower_count", "INTEGER"),
            ("engagement_metrics", "JSON"),
            ("evidence_coverage", "FLOAT"),
            ("audited_at", "DATETIME"),
        ):
            if col_name not in spa_cols:
                sync_conn.execute(
                    text(f"ALTER TABLE social_profile_audits ADD COLUMN {col_name} {ddl}")
                )

        sec_cols = {
            row[1]
            for row in sync_conn.execute(text("PRAGMA table_info(platform_security_settings)")).fetchall()
        }
        if "require_login_captcha" not in sec_cols:
            sync_conn.execute(
                text(
                    "ALTER TABLE platform_security_settings "
                    "ADD COLUMN require_login_captcha BOOLEAN NOT NULL DEFAULT 1"
                )
            )

        # DB-level SQLite triggers protecting immutable audit logs & Root Admin identity
        sync_conn.execute(
            text(
                """
                CREATE TRIGGER IF NOT EXISTS trg_prevent_admin_audit_update
                BEFORE UPDATE ON administrative_audit_logs
                BEGIN
                    SELECT RAISE(ABORT, 'administrative_audit_logs is append-only and cannot be updated');
                END;
                """
            )
        )
        sync_conn.execute(
            text(
                """
                CREATE TRIGGER IF NOT EXISTS trg_prevent_admin_audit_delete
                BEFORE DELETE ON administrative_audit_logs
                BEGIN
                    SELECT RAISE(ABORT, 'administrative_audit_logs is append-only and cannot be deleted');
                END;
                """
            )
        )
        sync_conn.execute(
            text(
                """
                CREATE TRIGGER IF NOT EXISTS trg_protect_root_admin_user_delete
                BEFORE DELETE ON users
                WHEN EXISTS (
                    SELECT 1 FROM admin_hierarchy
                    WHERE admin_hierarchy.user_id = OLD.id
                      AND admin_hierarchy.admin_level = 'ROOT_ADMIN'
                )
                BEGIN
                    SELECT RAISE(ABORT, 'Protected Root Admin user cannot be deleted');
                END;
                """
            )
        )
        sync_conn.execute(
            text(
                """
                CREATE TRIGGER IF NOT EXISTS trg_protect_root_admin_hierarchy_delete
                BEFORE DELETE ON admin_hierarchy
                WHEN OLD.admin_level = 'ROOT_ADMIN'
                BEGIN
                    SELECT RAISE(ABORT, 'Protected ROOT_ADMIN entry cannot be deleted');
                END;
                """
            )
        )
    elif dialect == "postgresql":
        sync_conn.execute(
            text(
                "ALTER TABLE businesses "
                "ADD COLUMN IF NOT EXISTS is_monitored BOOLEAN NOT NULL DEFAULT FALSE, "
                "ADD COLUMN IF NOT EXISTS monitoring_stage VARCHAR(40), "
                "ADD COLUMN IF NOT EXISTS monitored_at TIMESTAMPTZ"
            )
        )
        sync_conn.execute(
            text(
                "ALTER TABLE users "
                "ADD COLUMN IF NOT EXISTS account_status VARCHAR(30) NOT NULL DEFAULT 'ACTIVE', "
                "ADD COLUMN IF NOT EXISTS token_version INTEGER NOT NULL DEFAULT 1, "
                "ADD COLUMN IF NOT EXISTS reporting_manager_id VARCHAR(36), "
                "ADD COLUMN IF NOT EXISTS mfa_enabled BOOLEAN NOT NULL DEFAULT FALSE, "
                "ADD COLUMN IF NOT EXISTS mfa_secret_encrypted VARCHAR(500)"
            )
        )
        sync_conn.execute(
            text(
                "ALTER TABLE social_profiles "
                "ADD COLUMN IF NOT EXISTS normalized_url VARCHAR(600), "
                "ADD COLUMN IF NOT EXISTS source_page_url VARCHAR(600), "
                "ADD COLUMN IF NOT EXISTS verification_status VARCHAR(40) NOT NULL DEFAULT 'Pending', "
                "ADD COLUMN IF NOT EXISTS identity_match_status VARCHAR(40) NOT NULL DEFAULT 'Pending', "
                "ADD COLUMN IF NOT EXISTS corrected_by_user_id VARCHAR(36), "
                "ADD COLUMN IF NOT EXISTS corrected_at TIMESTAMPTZ, "
                "ADD COLUMN IF NOT EXISTS audit_notes TEXT"
            )
        )
        sync_conn.execute(
            text(
                "ALTER TABLE social_profile_audits "
                "ADD COLUMN IF NOT EXISTS audit_session_id VARCHAR(36), "
                "ADD COLUMN IF NOT EXISTS activity_status VARCHAR(40), "
                "ADD COLUMN IF NOT EXISTS last_post_date TIMESTAMPTZ, "
                "ADD COLUMN IF NOT EXISTS posts_30_days INTEGER, "
                "ADD COLUMN IF NOT EXISTS posts_90_days INTEGER, "
                "ADD COLUMN IF NOT EXISTS follower_count INTEGER, "
                "ADD COLUMN IF NOT EXISTS engagement_metrics JSONB, "
                "ADD COLUMN IF NOT EXISTS evidence_coverage DOUBLE PRECISION, "
                "ADD COLUMN IF NOT EXISTS audited_at TIMESTAMPTZ"
            )
        )
        sync_conn.execute(
            text(
                "ALTER TABLE platform_security_settings "
                "ADD COLUMN IF NOT EXISTS require_login_captcha BOOLEAN NOT NULL DEFAULT TRUE"
            )
        )


def _bootstrap_root_admin_sync(sync_conn: Any) -> None:
    """Ensure existing databases designate one Root Admin if users exist without hierarchy."""
    import uuid

    root_cnt = sync_conn.execute(
        text("SELECT COUNT(*) FROM admin_hierarchy WHERE admin_level = 'ROOT_ADMIN'")
    ).scalar_one()
    if int(root_cnt or 0) > 0:
        return

    first_admin = sync_conn.execute(
        text(
            "SELECT id FROM users WHERE role IN ('super_admin', 'admin') "
            "ORDER BY CASE WHEN role = 'super_admin' THEN 0 ELSE 1 END, "
            "CASE WHEN email LIKE '%@bizscope.example.com' THEN 1 ELSE 0 END, "
            "created_at ASC LIMIT 1"
        )
    ).fetchone()
    if first_admin is None:
        return

    root_id = first_admin[0]
    existing_ah = sync_conn.execute(
        text("SELECT id FROM admin_hierarchy WHERE user_id = :uid"),
        {"uid": root_id},
    ).fetchone()
    if existing_ah is None:
        sync_conn.execute(
            text(
                "INSERT INTO admin_hierarchy (id, user_id, admin_level, created_by, created_at, status) "
                "VALUES (:id, :uid, 'ROOT_ADMIN', :uid, CURRENT_TIMESTAMP, 'ACTIVE')"
            ),
            {"id": str(uuid.uuid4()), "uid": root_id},
        )
    else:
        sync_conn.execute(
            text("UPDATE admin_hierarchy SET admin_level = 'ROOT_ADMIN' WHERE user_id = :uid"),
            {"uid": root_id},
        )

    other_admins = sync_conn.execute(
        text(
            "SELECT id FROM users WHERE role IN ('super_admin', 'admin') AND id != :rid"
        ),
        {"rid": root_id},
    ).fetchall()
    for (uid,) in other_admins:
        has_ah = sync_conn.execute(
            text("SELECT id FROM admin_hierarchy WHERE user_id = :uid"), {"uid": uid}
        ).fetchone()
        if has_ah is None:
            sync_conn.execute(
                text(
                    "INSERT INTO admin_hierarchy (id, user_id, admin_level, created_by, created_at, status) "
                    "VALUES (:id, :uid, 'ADMIN', :rid, CURRENT_TIMESTAMP, 'ACTIVE')"
                ),
                {"id": str(uuid.uuid4()), "uid": uid, "rid": root_id},
            )


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Ensure schema exists when running in fresh dev environment; migrations remain primary in prod
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        await conn.run_sync(_ensure_business_monitoring_columns_sync)
        await conn.run_sync(_bootstrap_root_admin_sync)
    yield
    await engine.dispose()


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="BizScope AI API",
        version="1.0.0",
        description="AI-powered Business Discovery, Digital Presence Intelligence & Website Audit Platform",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Client-Timezone"],
    )

    class SecurityHeadersMiddleware(BaseHTTPMiddleware):
        async def dispatch(self, request, call_next):
            response: Response = await call_next(request)
            response.headers["Content-Security-Policy"] = (
                "default-src 'none'; frame-ancestors 'none'; base-uri 'none'; "
                "form-action 'none'; object-src 'none'"
            )
            response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
            response.headers["X-Content-Type-Options"] = "nosniff"
            response.headers["X-Frame-Options"] = "DENY"
            response.headers["Cross-Origin-Opener-Policy"] = "same-origin"
            response.headers["Cross-Origin-Embedder-Policy"] = "credentialless"
            response.headers["Cross-Origin-Resource-Policy"] = "same-origin"
            response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
            response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
            return response

    app.add_middleware(SecurityHeadersMiddleware)

    prefix = settings.API_V1_PREFIX
    app.include_router(auth.router, prefix=prefix)
    app.include_router(contact.router, prefix=prefix)
    app.include_router(discovery.router, prefix=prefix)
    app.include_router(audits.router, prefix=prefix)
    app.include_router(ai.router, prefix=prefix)
    app.include_router(reports.router, prefix=prefix)
    app.include_router(dashboard.router, prefix=prefix)
    app.include_router(admin.router, prefix=prefix)
    app.include_router(social.router, prefix=prefix)
    app.include_router(staff.router, prefix=prefix)
    app.include_router(security_center.router, prefix=prefix)
    app.include_router(leads.router, prefix=prefix)
    app.include_router(remote_jobs.router, prefix=prefix)

    @app.get(f"{prefix}/health", tags=["Health"])
    async def health_check() -> dict[str, Any]:
        db_status = "connected"
        try:
            async with AsyncSessionLocal() as session:
                await session.execute(text("SELECT 1"))
        except Exception:
            db_status = "error"

        return {
            "status": "ok" if db_status == "connected" else "degraded",
            "app": settings.APP_NAME,
            "environment": settings.APP_ENV,
            "database": db_status,
            "ai_provider": settings.AI_PROVIDER,
        }

    return app


app = create_app()
