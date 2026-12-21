import asyncio
import json
import shutil
from datetime import datetime, timezone
from typing import Any, Optional

from app.core.config import get_settings
from app.scanner.ssrf_guard import SSRFBlockedError, validate_url_for_scan


def is_lighthouse_cli_available() -> bool:
    settings = get_settings()
    if (settings.PERFORMANCE_PROVIDER or "lighthouse").strip().lower() != "lighthouse":
        return False
    cmd = (settings.LIGHTHOUSE_CLI_CMD or "lighthouse").strip()
    return bool(shutil.which(cmd))


def parse_lighthouse_json_report(raw_json: dict[str, Any], *, target_url: str) -> dict[str, Any]:
    """
    Parse official Google Lighthouse CLI JSON report into normalized scores (0-100)
    and key Core Web Vitals metrics without fabricating unavailable entries.
    """
    categories = raw_json.get("categories") or {}
    audits = raw_json.get("audits") or {}

    def _cat_score(cat_key: str) -> Optional[float]:
        raw = (categories.get(cat_key) or {}).get("score")
        return round(float(raw) * 100.0, 1) if raw is not None else None

    def _audit_num(audit_key: str, decimals: int = 1) -> Optional[float]:
        val = (audits.get(audit_key) or {}).get("numericValue")
        return round(float(val), decimals) if val is not None else None

    perf = _cat_score("performance")
    a11y = _cat_score("accessibility")
    seo = _cat_score("seo")
    bp = _cat_score("best-practices")

    fcp = _audit_num("first-contentful-paint", 1)
    lcp = _audit_num("largest-contentful-paint", 1)
    cls = _audit_num("cumulative-layout-shift", 4)
    tbt = _audit_num("total-blocking-time", 1)

    return {
        "target_url": raw_json.get("finalDisplayedUrl") or raw_json.get("finalUrl") or target_url,
        "source": "Google Lighthouse CLI",
        "verification_status": "verified" if any(s is not None for s in (perf, a11y, seo, bp)) else "failed",
        "performance_score": perf,
        "accessibility_score": a11y,
        "seo_score": seo,
        "best_practices_score": bp,
        "first_contentful_paint_ms": fcp,
        "largest_contentful_paint_ms": lcp,
        "cumulative_layout_shift": cls,
        "total_blocking_time_ms": tbt,
        "raw_metrics": {
            "lighthouse_version": raw_json.get("lighthouseVersion"),
            "fetch_time": raw_json.get("fetchTime"),
            "form_factor": (raw_json.get("configSettings") or {}).get("formFactor"),
        },
        "error_detail": None,
        "collected_at": datetime.now(timezone.utc),
    }


async def run_lighthouse_audit(
    target_url: str,
    *,
    force: bool = False,
) -> dict[str, Any]:
    """
    Execute Google Lighthouse CLI locally (no paid PageSpeed API key required)
    against an SSRF-validated HTTP/HTTPS URL.
    When Lighthouse CLI is disabled or not installed, returns an honest
    verification_status='unavailable' structure without blocking core audits.
    """
    collected_at = datetime.now(timezone.utc)
    try:
        validate_url_for_scan(target_url)
    except SSRFBlockedError as exc:
        return {
            "target_url": target_url,
            "source": "Google Lighthouse CLI",
            "verification_status": "failed",
            "performance_score": None,
            "accessibility_score": None,
            "seo_score": None,
            "best_practices_score": None,
            "first_contentful_paint_ms": None,
            "largest_contentful_paint_ms": None,
            "cumulative_layout_shift": None,
            "total_blocking_time_ms": None,
            "raw_metrics": {},
            "error_detail": f"SSRF protection blocked URL: {exc}",
            "collected_at": collected_at,
        }

    settings = get_settings()
    if (settings.PERFORMANCE_PROVIDER or "lighthouse").strip().lower() == "disabled":
        return {
            "target_url": target_url,
            "source": "Google Lighthouse CLI",
            "verification_status": "unavailable",
            "performance_score": None,
            "accessibility_score": None,
            "seo_score": None,
            "best_practices_score": None,
            "first_contentful_paint_ms": None,
            "largest_contentful_paint_ms": None,
            "cumulative_layout_shift": None,
            "total_blocking_time_ms": None,
            "raw_metrics": {"reason": "PERFORMANCE_PROVIDER=disabled"},
            "error_detail": "Performance provider is disabled.",
            "collected_at": collected_at,
        }

    if not force and not settings.LIGHTHOUSE_ENABLED:
        return {
            "target_url": target_url,
            "source": "Google Lighthouse CLI",
            "verification_status": "unavailable",
            "performance_score": None,
            "accessibility_score": None,
            "seo_score": None,
            "best_practices_score": None,
            "first_contentful_paint_ms": None,
            "largest_contentful_paint_ms": None,
            "cumulative_layout_shift": None,
            "total_blocking_time_ms": None,
            "raw_metrics": {"reason": "LIGHTHOUSE_ENABLED=false"},
            "error_detail": "Automatic Lighthouse CLI execution disabled; trigger on-demand or set LIGHTHOUSE_ENABLED=true.",
            "collected_at": collected_at,
        }

    cmd_name = (settings.LIGHTHOUSE_CLI_CMD or "lighthouse").strip()
    resolved_bin = shutil.which(cmd_name)
    if not resolved_bin:
        return {
            "target_url": target_url,
            "source": "Google Lighthouse CLI",
            "verification_status": "unavailable",
            "performance_score": None,
            "accessibility_score": None,
            "seo_score": None,
            "best_practices_score": None,
            "first_contentful_paint_ms": None,
            "largest_contentful_paint_ms": None,
            "cumulative_layout_shift": None,
            "total_blocking_time_ms": None,
            "raw_metrics": {"reason": "lighthouse_cli_not_installed", "cmd": cmd_name},
            "error_detail": f"Local Lighthouse CLI binary '{cmd_name}' was not found on PATH.",
            "collected_at": collected_at,
        }

    args = [
        resolved_bin,
        target_url,
        "--output=json",
        "--output-path=stdout",
        "--quiet",
        "--only-categories=performance,accessibility,seo,best-practices",
        '--chrome-flags=--headless=new --no-sandbox --disable-gpu',
    ]

    try:
        proc = await asyncio.create_subprocess_exec(
            *args,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await asyncio.wait_for(
            proc.communicate(),
            timeout=float(settings.LIGHTHOUSE_TIMEOUT_SECONDS),
        )
        if proc.returncode != 0 or not stdout:
            err_msg = (stderr or b"").decode("utf-8", errors="ignore").strip()[:300]
            return {
                "target_url": target_url,
                "source": "Google Lighthouse CLI",
                "verification_status": "failed",
                "performance_score": None,
                "accessibility_score": None,
                "seo_score": None,
                "best_practices_score": None,
                "first_contentful_paint_ms": None,
                "largest_contentful_paint_ms": None,
                "cumulative_layout_shift": None,
                "total_blocking_time_ms": None,
                "raw_metrics": {"returncode": proc.returncode},
                "error_detail": err_msg or f"Lighthouse exited with status {proc.returncode}",
                "collected_at": collected_at,
            }

        raw_json = json.loads(stdout.decode("utf-8", errors="ignore"))
        return parse_lighthouse_json_report(raw_json, target_url=target_url)
    except asyncio.TimeoutError:
        return {
            "target_url": target_url,
            "source": "Google Lighthouse CLI",
            "verification_status": "failed",
            "performance_score": None,
            "accessibility_score": None,
            "seo_score": None,
            "best_practices_score": None,
            "first_contentful_paint_ms": None,
            "largest_contentful_paint_ms": None,
            "cumulative_layout_shift": None,
            "total_blocking_time_ms": None,
            "raw_metrics": {"reason": "timeout"},
            "error_detail": f"Lighthouse CLI exceeded timeout ({settings.LIGHTHOUSE_TIMEOUT_SECONDS}s).",
            "collected_at": collected_at,
        }
    except Exception as exc:
        return {
            "target_url": target_url,
            "source": "Google Lighthouse CLI",
            "verification_status": "failed",
            "performance_score": None,
            "accessibility_score": None,
            "seo_score": None,
            "best_practices_score": None,
            "first_contentful_paint_ms": None,
            "largest_contentful_paint_ms": None,
            "cumulative_layout_shift": None,
            "total_blocking_time_ms": None,
            "raw_metrics": {},
            "error_detail": f"Lighthouse runner error ({exc.__class__.__name__}): {exc}",
            "collected_at": collected_at,
        }
