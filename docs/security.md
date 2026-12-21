# BizScope AI — Security Architecture & Controls

## 1. Website Scanner SSRF Hardening (`app/scanner/ssrf_guard.py`)

Because BizScope AI inspects URLs discovered from external directories or imported CSV files, outbound scanning is treated as an untrusted-input boundary.

Implemented controls:
1. **Scheme Allowlist**: Strictly `http` and `https`. Rejects `file://`, `ftp://`, `gopher://`, `javascript:`, `data:`, etc.
2. **Port Allowlist**: Strictly ports `80` and `443` (configurable via `SCANNER_ALLOWED_PORTS`, defaults to `{80, 443}`).
3. **Hostname & Literal IP Blocking**:
   - Rejects `localhost`, `*.localhost`, `*.local`, `*.internal`, `metadata.google.internal`, and empty hostnames.
   - Blocks IPv4 and IPv6 loopback (`127.0.0.0/8`, `::1`), private (`10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16`, `fc00::/7`), link-local / cloud metadata (`169.254.0.0/16`, `fe80::/10`), multicast, unspecified (`0.0.0.0/8`, `::`), and reserved ranges.
4. **Pre-Connect DNS Resolution & Pinning Validation**:
   - Resolves DNS `A`/`AAAA` records via `socket.getaddrinfo` prior to making any HTTP or TLS connection.
   - Validates **every** returned IP address against the blocked IP networks. If any resolved IP is private/internal, the request is blocked.
5. **Redirect Hop Re-Validation**:
   - Automatic redirect following is **disabled** (`follow_redirects=False`).
   - Each redirect `Location` (up to max 5 hops) is resolved and re-validated through `validate_url_for_scan()` before issuing the next request.
6. **Resource & Abuse Caps**:
   - Connect timeout: 5s, Read timeout: 10s.
   - Maximum response body streamed: 2 MB (`SCANNER_MAX_RESPONSE_BYTES`).
   - Maximum pages scanned per audit: 5 pages (homepage + up to 4 internal key pages such as `/contact`, `/about`, `/services`, or broken-link sample).
   - Per-host rate limit delay (`SCANNER_RATE_LIMIT_PER_HOST_SECONDS`).
   - Non-HTML binary downloads are skipped without buffering.
   - Downloaded HTML is parsed statically with `BeautifulSoup` — **never executed**.
7. **Compliance & Responsible Identification**:
   - Sends `User-Agent: BizScopeAI-AuditBot/1.0 (+contact)`.
   - Checks and respects `robots.txt` rules when enabled.
   - No vulnerability exploitation, port scanning, brute-forcing, or active penetration testing.

## 2. Authentication, RBAC & Multi-Tenant Isolation

- **Password Hashing**: `bcrypt` via `passlib` / `bcrypt` direct with strong per-user salts.
- **JWT Tokens**: Short-lived signed `HS256` access tokens with `sub`, `org_id`, `role`, and `exp`.
- **Role-Based Access Control (RBAC)**:
  - `super_admin`: Platform-wide visibility and administration.
  - `admin`: Organization user management, scoring weight configuration, org activity logs.
  - `standard_user`: Discovery, imports, audits, AI reports, dashboards, exports within their organization.
- **Tenant Isolation**: Every query on `businesses`, `audits`, `ai_reports`, `exports`, and `scoring_configs` filters explicitly by `current_user.organization_id`.
- **Activity Logging**: Auth events, imports, audits, exports, and admin role changes are recorded in `user_activity_logs`.
- **Rate Limiting**: In-memory sliding-window rate limiter on auth and scan endpoints to prevent abuse.
