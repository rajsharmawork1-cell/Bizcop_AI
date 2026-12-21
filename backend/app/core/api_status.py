from typing import Any, Optional

API_STATUS_OK = "OK"
API_STATUS_LIMIT_REACHED = "API Limit Reached"
API_STATUS_PERMISSION_REQUIRED = "Permission Required"
API_STATUS_NO_RESULTS = "No Results"
API_STATUS_UNABLE_TO_VERIFY = "Unable to Verify"


def classify_google_api_error(
    status_code: int,
    payload: Optional[dict[str, Any]] = None,
) -> tuple[str, str]:
    """
    Distinguish Google API quota exhaustion vs permission/API-key errors vs generic failures
    without ever leaking API keys or credentials.
    """
    err = (payload or {}).get("error") or {}
    msg = str(err.get("message") or "").strip()
    g_status = str(err.get("status") or "").upper()
    reasons: set[str] = set()
    for item in err.get("errors") or []:
        if isinstance(item, dict) and item.get("reason"):
            reasons.add(str(item["reason"]).lower())
    for det in err.get("details") or []:
        if isinstance(det, dict) and det.get("reason"):
            reasons.add(str(det["reason"]).lower())

    quota_markers = {
        "quotaexceeded",
        "ratelimitexceeded",
        "dailylimitexceeded",
        "userratelimitexceeded",
        "rate_limit_exceeded",
        "resource_exhausted",
    }
    perm_markers = {
        "keyinvalid",
        "api_key_invalid",
        "accessnotconfigured",
        "forbidden",
        "iprefererblocked",
        "permission_denied",
        "service_disabled",
    }

    if (
        status_code == 429
        or g_status == "RESOURCE_EXHAUSTED"
        or bool(reasons & quota_markers)
        or "quota" in msg.lower()
        or "rate limit" in msg.lower()
    ):
        return API_STATUS_LIMIT_REACHED, msg or f"Google API quota or rate limit exceeded (HTTP {status_code})."

    if (
        status_code in (401, 403)
        or g_status in ("PERMISSION_DENIED", "UNAUTHENTICATED")
        or bool(reasons & perm_markers)
        or "api key" in msg.lower()
        or "not been used" in msg.lower()
        or "disabled" in msg.lower()
        or "permission" in msg.lower()
    ):
        return API_STATUS_PERMISSION_REQUIRED, msg or f"API key permission or enablement required (HTTP {status_code})."

    return API_STATUS_UNABLE_TO_VERIFY, msg or f"Google API returned HTTP {status_code}."


def classify_meta_api_error(
    status_code: int,
    payload: Optional[dict[str, Any]] = None,
) -> tuple[str, str]:
    """
    Distinguish Meta Ad Library rate limit / quota exhaustion vs permission / token errors.
    """
    err = (payload or {}).get("error") or {}
    code = err.get("code")
    msg = str(err.get("message") or "").strip()

    if status_code == 429 or code in (4, 17, 32, 613):
        return API_STATUS_LIMIT_REACHED, msg or f"Meta API rate limit reached (code={code}, HTTP {status_code})."

    if status_code in (401, 403) or code in (10, 190, 200, 294):
        return API_STATUS_PERMISSION_REQUIRED, msg or f"Meta Ad Library API permission or valid token required (code={code})."

    return API_STATUS_UNABLE_TO_VERIFY, msg or f"Meta Ad Library API returned HTTP {status_code}."
