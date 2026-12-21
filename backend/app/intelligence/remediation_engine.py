from typing import Any

REMEDIATION_TEMPLATES: dict[str, dict[str, Any]] = {
    "NO_WEBSITE": {
        "why_it_matters": "Potential customers searching online cannot verify services, hours, or credibility without an official website.",
        "implementation_steps": [
            "Register a clean, memorable domain matching the business name.",
            "Launch a fast, mobile-first website with Home, Services, About, and Contact pages.",
            "Enable HTTPS/TLS and add local SEO schema markup (LocalBusiness JSON-LD).",
        ],
        "developer_example": '<script type="application/ld+json">{"@context":"https://schema.org","@type":"LocalBusiness","name":"Business Name"}</script>',
        "complexity": "Medium",
    },
    "NO_HTTPS": {
        "why_it_matters": "Modern browsers warn visitors with 'Not Secure' badges on HTTP sites, hurting user trust and search rankings.",
        "implementation_steps": [
            "Provision a free or commercial TLS certificate (e.g., Let's Encrypt / Cloudflare).",
            "Configure TLS termination on the web server or CDN.",
            "Add a permanent 301 redirect from http:// to https://.",
        ],
        "developer_example": "server {\n  listen 80;\n  return 301 https://$host$request_uri;\n}",
        "complexity": "Low",
    },
    "INVALID_TLS_CERT": {
        "why_it_matters": "Visitors encounter full-screen browser security warnings and cannot access the website safely.",
        "implementation_steps": [
            "Verify certificate Subject Alternative Names (SAN) include both apex and www domains.",
            "Install the full intermediate certificate chain.",
            "Enable automated certificate renewal (Certbot / ACME).",
        ],
        "developer_example": "certbot --nginx -d example.com -d www.example.com",
        "complexity": "Low",
    },
    "EXPIRED_TLS_CERT": {
        "why_it_matters": "An expired certificate blocks browsers from loading the site without manual security overrides.",
        "implementation_steps": [
            "Renew the expired TLS certificate immediately.",
            "Verify cron/systemd auto-renewal timers are active.",
        ],
        "developer_example": "certbot renew --dry-run",
        "complexity": "Low",
    },
    "NO_HTTP_TO_HTTPS_REDIRECT": {
        "why_it_matters": "Users typing the domain without https:// may remain on an unencrypted connection or create duplicate SEO URLs.",
        "implementation_steps": [
            "Add an HTTP 301 redirect rule forwarding port 80 traffic to https://.",
            "Set a canonical tag pointing to the HTTPS URL.",
        ],
        "developer_example": "RewriteEngine On\nRewriteCond %{HTTPS} off\nRewriteRule ^ https://%{HTTP_HOST}%{REQUEST_URI} [L,R=301]",
        "complexity": "Low",
    },
    "MISSING_SECURITY_HEADERS": {
        "why_it_matters": "Security headers add defense-in-depth against clickjacking, MIME-sniffing, and downgrade attacks.",
        "implementation_steps": [
            "Add X-Content-Type-Options: nosniff and X-Frame-Options: SAMEORIGIN.",
            "Add Referrer-Policy: strict-origin-when-cross-origin.",
            "Add Strict-Transport-Security once HTTPS is verified across subdomains.",
        ],
        "developer_example": "add_header X-Content-Type-Options \"nosniff\" always;\nadd_header X-Frame-Options \"SAMEORIGIN\" always;",
        "complexity": "Low",
    },
    "MISSING_TITLE": {
        "why_it_matters": "The <title> tag is one of the strongest on-page SEO signals and acts as the clickable headline in search results.",
        "implementation_steps": [
            "Add a unique <title> in <head> (50–60 characters).",
            "Include primary service, city/locality, and brand name.",
        ],
        "developer_example": "<title>ABC Waterproofing Services in Pune | Leak & Terrace Repair</title>",
        "complexity": "Low",
    },
    "MISSING_META_DESCRIPTION": {
        "why_it_matters": "Without a meta description, search engines auto-generate snippets that may not highlight core services or calls-to-action.",
        "implementation_steps": [
            "Write a concise 120–155 character meta description summarizing services and service area.",
            "Place it inside the <head> section of each public page.",
        ],
        "developer_example": '<meta name="description" content="Certified terrace and basement waterproofing services in Pune with inspection and warranty.">',
        "complexity": "Low",
    },
    "MISSING_H1": {
        "why_it_matters": "An H1 heading clarifies page topic for visitors, screen readers, and search engines.",
        "implementation_steps": [
            "Ensure each page has one descriptive <h1> above the fold.",
        ],
        "developer_example": "<h1>Professional Waterproofing & Damp Proofing in Pune</h1>",
        "complexity": "Low",
    },
    "MISSING_MOBILE_VIEWPORT": {
        "why_it_matters": "Most local business searches happen on mobile devices; without a viewport tag, pages render zoomed out.",
        "implementation_steps": [
            "Insert the standard responsive viewport meta tag in <head>.",
            "Test layout responsiveness across 375px and 768px widths.",
        ],
        "developer_example": '<meta name="viewport" content="width=device-width, initial-scale=1">',
        "complexity": "Low",
    },
    "MISSING_CONTACT_SIGNALS": {
        "why_it_matters": "Visitors ready to inquire may leave if they cannot quickly find a phone number, email, or contact form.",
        "implementation_steps": [
            "Create a dedicated /contact page with clickable tel: and mailto: links and business address.",
            "Add a clear Contact button in the main navigation.",
        ],
        "developer_example": '<a href="tel:+91205550101">Call +91 20 555 0101</a>',
        "complexity": "Low",
    },
    "BROKEN_INTERNAL_LINKS": {
        "why_it_matters": "Broken links frustrate visitors and prevent search crawlers from indexing key pages.",
        "implementation_steps": [
            "Identify the returning 404/5xx URLs from the audit evidence.",
            "Update navigation links or configure 301 redirects to live pages.",
        ],
        "developer_example": None,
        "complexity": "Medium",
    },
    "IMAGES_MISSING_ALT": {
        "why_it_matters": "Alt attributes support screen-reader accessibility and help search engines understand image content.",
        "implementation_steps": [
            "Add descriptive alt text to all informational <img> tags (empty alt='' only for decorative icons).",
        ],
        "developer_example": '<img src="/terrace-coating.jpg" alt="Completed waterproof terrace coating project">',
        "complexity": "Low",
    },
    "MISSING_SITEMAP": {
        "why_it_matters": "An XML sitemap helps search engines discover and index all service pages reliably.",
        "implementation_steps": [
            "Generate /sitemap.xml containing canonical URLs of public pages.",
            "Add Sitemap: https://yourdomain.com/sitemap.xml to /robots.txt.",
        ],
        "developer_example": "Sitemap: https://example.com/sitemap.xml",
        "complexity": "Low",
    },
    "SLOW_RESPONSE_TIME": {
        "why_it_matters": "Slow server response increases bounce rate and degrades Core Web Vitals.",
        "implementation_steps": [
            "Enable HTTP compression (Brotli/Gzip) and page/CDN caching.",
            "Optimize oversized hero images to WebP/AVIF.",
        ],
        "developer_example": None,
        "complexity": "Medium",
    },
}


def build_remediation_items(
    business_id: str,
    classification: str,
    findings: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []

    if classification == "No Website":
        tpl = REMEDIATION_TEMPLATES["NO_WEBSITE"]
        items.append(
            {
                "business_id": business_id,
                "finding_id": None,
                "code": "NO_WEBSITE",
                "title": "Launch a foundational business website",
                "problem_description": "No website URL is associated with this business record.",
                "why_it_matters": tpl["why_it_matters"],
                "recommended_fix": "Create a responsive, HTTPS-secured business website with service descriptions and contact channels.",
                "implementation_steps": tpl["implementation_steps"],
                "developer_example": tpl["developer_example"],
                "complexity": tpl["complexity"],
            }
        )

    for f in findings:
        code = f["code"]
        tpl = REMEDIATION_TEMPLATES.get(code)
        items.append(
            {
                "business_id": business_id,
                "finding_id": f.get("id"),
                "code": code,
                "title": f["title"],
                "problem_description": f["description"],
                "why_it_matters": (
                    tpl["why_it_matters"]
                    if tpl
                    else "Resolving this issue improves technical reliability, trust, or search visibility."
                ),
                "recommended_fix": f["recommendation"],
                "implementation_steps": (
                    tpl["implementation_steps"]
                    if tpl
                    else [f["recommendation"], "Re-run BizScope AI audit to verify resolution."]
                ),
                "developer_example": tpl["developer_example"] if tpl else None,
                "complexity": tpl["complexity"] if tpl else "Medium",
            }
        )
    return items
