"""Central RBAC profile definitions and permission groupings for BizScope AI."""

ROLE_DEFINITIONS: dict[str, dict[str, object]] = {
    "super_admin": {
        "label": "Super Admin",
        "description": "Platform-wide governance across all organizations, users, and system health.",
        "permissions": [
            "Manage all organizations & users",
            "Assign any role including Super Admin",
            "Configure scoring weights & system health",
            "Run discovery, audits, AI & exports",
        ],
    },
    "admin": {
        "label": "Admin",
        "description": "Organization administrator managing team profiles, scoring weights, and full operations.",
        "permissions": [
            "Create & manage organization users (Admin, Manager, Employee, Viewer)",
            "Configure Opportunity Score weights",
            "View activity logs & system health",
            "Run discovery, audits, AI & exports",
        ],
    },
    "manager": {
        "label": "Manager",
        "description": "Team lead overseeing discovery pipelines, lead qualification, audits, and team activity.",
        "permissions": [
            "View team users & organization activity logs",
            "Manage leads, verification & remediation statuses",
            "Run discovery, batch audits, AI reports & exports",
        ],
    },
    "employee": {
        "label": "Employee",
        "description": "Sales or audit executive discovering businesses, running audits, and generating reports.",
        "permissions": [
            "Discover businesses & import CSV/Excel",
            "Run website audits & generate AI intelligence",
            "Update follow-up status & export Excel/PDF reports",
        ],
    },
    "standard_user": {
        "label": "Standard User (Employee)",
        "description": "Legacy alias for Employee profile with discovery, audit, and export access.",
        "permissions": [
            "Discover businesses & import CSV/Excel",
            "Run website audits & generate AI intelligence",
            "Export Excel/PDF reports",
        ],
    },
    "viewer": {
        "label": "Viewer",
        "description": "Read-only stakeholder or client profile for viewing dashboards and downloading reports.",
        "permissions": [
            "View Overview dashboard & business profiles",
            "View audit findings, scores & AI reports",
            "Download Excel & PDF reports",
        ],
    },
}

VALID_ROLES = tuple(ROLE_DEFINITIONS.keys())
ASSIGNABLE_ORG_ROLES = ("admin", "manager", "employee", "viewer", "standard_user")

ADMIN_ROLES = ("super_admin", "admin")
MANAGER_AND_ABOVE = ("super_admin", "admin", "manager")
EDITOR_ROLES = ("super_admin", "admin", "manager", "employee", "standard_user")
ALL_ROLES = ("super_admin", "admin", "manager", "employee", "standard_user", "viewer")

PERMISSION_CATALOG: list[dict[str, str]] = [
    {"key": "discover_businesses", "label": "Discover & Import Businesses"},
    {"key": "run_audits", "label": "Run Website, SSL, SEO & Social Audits"},
    {"key": "manage_leads", "label": "Edit Businesses, Assign Leads & Follow-Up"},
    {"key": "generate_ai", "label": "Generate AI Intelligence & Follow-Up Drafts"},
    {"key": "export_reports", "label": "Export Excel & PDF Client Reports"},
    {"key": "view_monitoring", "label": "View Monitoring & Audit History"},
    {"key": "manage_team", "label": "View & Coordinate Team Members"},
    {"key": "configure_scoring", "label": "Configure Scoring Weights & Branding"},
]

VALID_PERMISSION_KEYS = {item["key"] for item in PERMISSION_CATALOG}

ROLE_DEFAULT_PERMISSIONS: dict[str, list[str]] = {
    "super_admin": [item["key"] for item in PERMISSION_CATALOG],
    "admin": [item["key"] for item in PERMISSION_CATALOG],
    "manager": [
        "discover_businesses",
        "run_audits",
        "manage_leads",
        "generate_ai",
        "export_reports",
        "view_monitoring",
        "manage_team",
    ],
    "employee": [
        "discover_businesses",
        "run_audits",
        "manage_leads",
        "generate_ai",
        "export_reports",
        "view_monitoring",
    ],
    "standard_user": [
        "discover_businesses",
        "run_audits",
        "manage_leads",
        "generate_ai",
        "export_reports",
        "view_monitoring",
    ],
    "viewer": [
        "export_reports",
        "view_monitoring",
    ],
}


def get_effective_permissions(
    role: str,
    custom_permissions: list[str] | None = None,
) -> list[str]:
    if custom_permissions is not None:
        return [p for p in custom_permissions if p in VALID_PERMISSION_KEYS]
    return list(ROLE_DEFAULT_PERMISSIONS.get(role, ROLE_DEFAULT_PERMISSIONS["viewer"]))
