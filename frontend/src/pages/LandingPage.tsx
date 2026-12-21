import { useState } from "react";
import { Link } from "react-router-dom";
import {
  ArrowRight,
  BarChart3,
  Bot,
  CheckCircle2,
  Compass,
  FileSpreadsheet,
  Globe,
  Menu,
  ShieldCheck,
  Sparkles,
  X,
} from "lucide-react";

export function LandingPage() {
  const [menuOpen, setMenuOpen] = useState(false);

  return (
    <div className="min-h-screen bg-white text-slate-900">
      {/* Header */}
      <header className="sticky top-0 z-30 border-b border-slate-200 bg-white">
        <div className="flex w-full items-center justify-between px-3 py-3 sm:px-6">
          <div className="flex items-center gap-2.5">
            <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-navy-900 text-white">
              <BarChart3 className="h-5 w-5" />
            </div>
            <span className="text-lg font-bold tracking-tight text-slate-900">BizScope AI</span>
          </div>
          <nav className="hidden md:flex items-center gap-7 text-sm font-medium text-slate-600">
            <a href="#features" className="hover:text-slate-900">Features</a>
            <a href="#how-it-works" className="hover:text-slate-900">How It Works</a>
            <a href="#pricing" className="hover:text-slate-900">Plans</a>
          </nav>
          <div className="hidden md:flex items-center gap-3">
            <Link
              to="/login"
              className="rounded-lg px-3.5 py-2 text-sm font-medium text-slate-700 hover:bg-slate-100"
            >
              Log in
            </Link>
            <Link
              to="/register"
              className="rounded-lg bg-blue-600 px-4 py-2 text-sm font-medium text-white hover:bg-blue-700"
            >
              Get Started
            </Link>
          </div>
          <button
            type="button"
            onClick={() => setMenuOpen((prev) => !prev)}
            className="md:hidden inline-flex items-center justify-center rounded-lg border border-slate-200 p-2 text-slate-700 hover:bg-slate-100"
            aria-label="Toggle landing navigation menu"
            aria-expanded={menuOpen}
          >
            {menuOpen ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}
          </button>
        </div>
        {menuOpen && (
          <div className="md:hidden border-t border-slate-200 bg-white px-4 py-4 space-y-3">
            <nav className="flex flex-col space-y-2 text-sm font-medium text-slate-700">
              <a href="#features" onClick={() => setMenuOpen(false)} className="rounded-lg px-3 py-2 hover:bg-slate-100">
                Features
              </a>
              <a href="#how-it-works" onClick={() => setMenuOpen(false)} className="rounded-lg px-3 py-2 hover:bg-slate-100">
                How It Works
              </a>
              <a href="#pricing" onClick={() => setMenuOpen(false)} className="rounded-lg px-3 py-2 hover:bg-slate-100">
                Plans
              </a>
            </nav>
            <div className="flex flex-col gap-2 pt-2 border-t border-slate-100">
              <Link
                to="/login"
                onClick={() => setMenuOpen(false)}
                className="rounded-lg border border-slate-200 px-4 py-2 text-center text-sm font-medium text-slate-700 hover:bg-slate-50"
              >
                Log in
              </Link>
              <Link
                to="/register"
                onClick={() => setMenuOpen(false)}
                className="rounded-lg bg-blue-600 px-4 py-2 text-center text-sm font-medium text-white hover:bg-blue-700"
              >
                Get Started
              </Link>
            </div>
          </div>
        )}
      </header>

      {/* Hero */}
      <section className="bg-navy-900 text-white py-14 lg:py-20">
        <div className="w-full px-3 sm:px-6 space-y-10">
          <div className="w-full">
            <span className="inline-flex items-center gap-1.5 rounded-full bg-blue-500/15 border border-blue-400/30 px-3 py-1 text-xs font-medium text-blue-300 mb-5">
              <Sparkles className="h-3.5 w-3.5" />
              AI-Powered Business Discovery & Website Intelligence
            </span>
            <h1 className="text-4xl sm:text-5xl font-bold tracking-tight leading-tight max-w-4xl">
              Turn local business discovery into evidence-backed client opportunities.
            </h1>
            <p className="mt-4 text-base sm:text-lg text-slate-300 leading-relaxed max-w-3xl">
              Discover businesses from permitted sources, inspect website reachability, TLS/SSL certificates,
              and SEO fundamentals with SSRF-hardened scanners, and export agency-ready Excel & PDF reports.
            </p>
            <div className="mt-7 flex flex-wrap items-center gap-4">
              <Link
                to="/register"
                className="inline-flex items-center gap-2 rounded-lg bg-blue-600 px-6 py-3 text-sm font-semibold text-white hover:bg-blue-500"
              >
                Create Organization Account
                <ArrowRight className="h-4 w-4" />
              </Link>
              <Link
                to="/login"
                className="inline-flex items-center gap-2 rounded-lg border border-slate-600 px-6 py-3 text-sm font-semibold text-slate-200 hover:bg-slate-800"
              >
                Sign In to Workspace
              </Link>
            </div>
          </div>

          <div className="grid md:grid-cols-3 gap-4 border-t border-slate-800 pt-8 text-sm">
            <div className="flex items-center justify-between border border-slate-800 bg-slate-900/50 rounded-md px-4 py-3 text-slate-200">
              <span>1. Permitted Discovery (OSM Overpass / CSV / Excel)</span>
              <CheckCircle2 className="h-4 w-4 text-emerald-400 shrink-0 ml-2" />
            </div>
            <div className="flex items-center justify-between border border-slate-800 bg-slate-900/50 rounded-md px-4 py-3 text-slate-200">
              <span>2. SSRF-Hardened TLS, Security Headers & SEO Audit</span>
              <CheckCircle2 className="h-4 w-4 text-emerald-400 shrink-0 ml-2" />
            </div>
            <div className="flex items-center justify-between border border-slate-800 bg-slate-900/50 rounded-md px-4 py-3 text-slate-200">
              <span>3. Grounded AI Intelligence & 11-Sheet Excel / PDF</span>
              <CheckCircle2 className="h-4 w-4 text-emerald-400 shrink-0 ml-2" />
            </div>
          </div>
        </div>
      </section>

      {/* Features */}
      <section id="features" className="py-14 bg-slate-50">
        <div className="w-full px-3 sm:px-6">
          <div className="text-center max-w-2xl mx-auto mb-14">
            <h2 className="text-3xl font-bold text-slate-900">Built for Agencies, Consultants & Sales Teams</h2>
            <p className="mt-3 text-slate-600">
              Every observation is backed by recorded source evidence—zero fabricated contacts or unsupported claims.
            </p>
          </div>
          <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-6">
            {[
              {
                icon: Compass,
                title: "Permitted Business Discovery",
                desc: "Search OpenStreetMap Overpass by city and category with attribution, or bulk-import CSV/Excel sheets with automatic deduplication.",
              },
              {
                icon: Globe,
                title: "Website & Redirect Classification",
                desc: "Detect No Website, HTTPS, HTTP Only, Unreachable, DNS Error, and Redirect Chains with transient-failure safeguards.",
              },
              {
                icon: ShieldCheck,
                title: "TLS/SSL & SSRF-Safe Inspection",
                desc: "Inspect certificate expiry, hostname match, HTTP-to-HTTPS redirect, and security headers behind strict private-IP & DNS SSRF protection.",
              },
              {
                icon: BarChart3,
                title: "Separate Health & Opportunity Scores",
                desc: "Explainable 0–100 Technical Health and admin-configurable Opportunity Signal scores with full evidence logs.",
              },
              {
                icon: Bot,
                title: "Hybrid AI Intelligence",
                desc: "Works deterministically offline with zero API costs, or connects optionally to a local GGUF model or cloud OpenAI-compatible provider.",
              },
              {
                icon: FileSpreadsheet,
                title: "11-Sheet Excel & PDF Reports",
                desc: "Export filtered agency-grade Excel workbooks and client-ready PDF audit dossiers in one click.",
              },
            ].map((f) => {
              const Icon = f.icon;
              return (
                <div key={f.title} className="rounded-lg border border-slate-200 bg-white p-6">
                  <div className="flex h-10 w-10 items-center justify-center rounded-lg bg-blue-50 text-blue-600 mb-4">
                    <Icon className="h-5 w-5" />
                  </div>
                  <h3 className="text-base font-semibold text-slate-900">{f.title}</h3>
                  <p className="mt-2 text-sm text-slate-600 leading-relaxed">{f.desc}</p>
                </div>
              );
            })}
          </div>
        </div>
      </section>

      {/* How it works */}
      <section id="how-it-works" className="py-14 bg-white">
        <div className="w-full px-3 sm:px-6">
          <h2 className="text-3xl font-bold text-center text-slate-900 mb-12">How BizScope AI Works</h2>
          <div className="grid md:grid-cols-4 gap-6">
            {[
              ["Step 1", "Discover or Import", "Query city + business category via Overpass API or upload a CSV/Excel directory."],
              ["Step 2", "Run Safe Audits", "Execute SSRF-validated website detection, TLS checks, SEO extraction, and identity matching."],
              ["Step 3", "Review Intelligence", "Inspect evidence-backed findings, dual scores, remediation steps, and grounded AI summaries."],
              ["Step 4", "Export & Follow Up", "Generate 11-sheet Excel or PDF client reports and track outreach and audit history."],
            ].map(([step, title, body]) => (
              <div key={step} className="rounded-xl border border-slate-200 p-6">
                <span className="text-xs font-bold uppercase tracking-wider text-blue-600">{step}</span>
                <h3 className="mt-2 text-lg font-semibold text-slate-900">{title}</h3>
                <p className="mt-2 text-sm text-slate-600">{body}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* Pricing-ready section */}
      <section id="pricing" className="py-14 bg-slate-50 border-t border-slate-200">
        <div className="w-full px-3 sm:px-6">
          <div className="text-center max-w-2xl mx-auto mb-12">
            <h2 className="text-3xl font-bold text-slate-900">Commercial-Ready Plan Architecture</h2>
            <p className="mt-2 text-slate-600">
              Multi-tenant organization isolation with configurable usage limits and subscription tracking.
            </p>
          </div>
          <div className="grid md:grid-cols-3 gap-6">
            {[
              {
                name: "Starter",
                desc: "For solo consultants evaluating local business opportunities.",
                features: ["500 website audits / month", "OSM Discovery & CSV/Excel import", "Deterministic intelligence & PDF/Excel exports"],
              },
              {
                name: "Agency Growth",
                desc: "For digital marketing & web agencies managing client pipelines.",
                features: ["2,500 website audits / month", "Custom Opportunity Score weights", "Team RBAC & activity audit logs"],
                highlighted: true,
              },
              {
                name: "Enterprise",
                desc: "For multi-region sales teams and dedicated deployments.",
                features: ["Custom audit volume & dedicated PostgreSQL", "Configurable Cloud/Private AI adapters", "Priority deployment & SLA options"],
              },
            ].map((plan) => (
              <div
                key={plan.name}
                className={`rounded-lg border p-7 bg-white ${
                  plan.highlighted ? "border-blue-600 ring-1 ring-blue-600/20" : "border-slate-200"
                }`}
              >
                <h3 className="text-lg font-bold text-slate-900">{plan.name}</h3>
                <p className="mt-2 text-sm text-slate-600">{plan.desc}</p>
                <ul className="mt-6 space-y-2.5 text-sm text-slate-700">
                  {plan.features.map((item) => (
                    <li key={item} className="flex items-start gap-2">
                      <CheckCircle2 className="h-4 w-4 text-blue-600 mt-0.5 shrink-0" />
                      <span>{item}</span>
                    </li>
                  ))}
                </ul>
                <Link
                  to="/register"
                  className={`mt-7 block text-center rounded-lg px-4 py-2.5 text-sm font-semibold ${
                    plan.highlighted
                      ? "bg-blue-600 text-white hover:bg-blue-700"
                      : "bg-slate-900 text-white hover:bg-slate-800"
                  }`}
                >
                  Start with {plan.name}
                </Link>
              </div>
            ))}
          </div>
        </div>
      </section>

      <footer className="border-t border-slate-200 bg-white py-8 text-center text-xs text-slate-500">
        BizScope AI — OpenStreetMap data © OpenStreetMap contributors (ODbL). Built for lawful, evidence-backed business intelligence.
      </footer>
    </div>
  );
}
