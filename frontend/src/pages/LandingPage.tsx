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
  X,
} from "lucide-react";
import { ContactSection } from "@/components/ContactSection";
import { HelpChatbot } from "@/components/HelpChatbot";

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
            <a href="#how-it-works" className="hover:text-slate-900">How it works</a>
            <a href="#contact" className="hover:text-slate-900">Contact</a>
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
                How it works
              </a>
              <a href="#contact" onClick={() => setMenuOpen(false)} className="rounded-lg px-3 py-2 hover:bg-slate-100">
                Contact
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
            <p className="mb-5 text-sm font-medium text-blue-200">
              Business research, website checks, and lead organization
            </p>
            <h1 className="text-4xl sm:text-5xl font-bold tracking-tight leading-tight max-w-4xl">
              Find the businesses you want to work with. Understand what they may need.
            </h1>
            <p className="mt-4 text-base sm:text-lg text-slate-300 leading-relaxed max-w-3xl">
              Search by place and category, review public business information, and get a clear picture
              of website and digital-presence issues. Keep the evidence together, then decide what to do next.
            </p>
            <div className="mt-7 flex flex-wrap items-center gap-4">
              <Link
                to="/register"
                className="inline-flex items-center gap-2 rounded-lg bg-blue-600 px-6 py-3 text-sm font-semibold text-white hover:bg-blue-500"
              >
                Create a workspace
                <ArrowRight className="h-4 w-4" />
              </Link>
              <Link
                to="/login"
                className="inline-flex items-center gap-2 rounded-lg border border-slate-600 px-6 py-3 text-sm font-semibold text-slate-200 hover:bg-slate-800"
              >
                Sign in to your workspace
              </Link>
            </div>
          </div>

          <div className="grid md:grid-cols-3 gap-4 border-t border-slate-800 pt-8 text-sm">
            <div className="flex items-center justify-between border border-slate-800 bg-slate-900/50 rounded-md px-4 py-3 text-slate-200">
              <span>1. Search available sources or bring your own list</span>
              <CheckCircle2 className="h-4 w-4 text-emerald-400 shrink-0 ml-2" />
            </div>
            <div className="flex items-center justify-between border border-slate-800 bg-slate-900/50 rounded-md px-4 py-3 text-slate-200">
              <span>2. Review website security and SEO signals</span>
              <CheckCircle2 className="h-4 w-4 text-emerald-400 shrink-0 ml-2" />
            </div>
            <div className="flex items-center justify-between border border-slate-800 bg-slate-900/50 rounded-md px-4 py-3 text-slate-200">
              <span>3. Keep findings organized and share clear reports</span>
              <CheckCircle2 className="h-4 w-4 text-emerald-400 shrink-0 ml-2" />
            </div>
          </div>
        </div>
      </section>

      {/* Features */}
      <section id="features" className="py-14 bg-slate-50">
        <div className="w-full px-3 sm:px-6">
          <div className="text-center max-w-2xl mx-auto mb-14">
            <h2 className="text-3xl font-bold text-slate-900">A calmer way to research prospects</h2>
            <p className="mt-3 text-slate-600">
              Spend less time switching between tabs. See where information came from, and check important details before reaching out.
            </p>
          </div>
          <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-6">
            {[
              {
                icon: Compass,
                title: "Find and organize businesses",
                desc: "Search supported business sources by area and category, or import a CSV or Excel list. Results depend on source coverage.",
              },
              {
                icon: Globe,
                title: "Get a useful website overview",
                desc: "See whether a site loads, uses HTTPS, and has common SEO basics in place, alongside the checks that need a closer look.",
              },
              {
                icon: ShieldCheck,
                title: "Understand security signals",
                desc: "Review certificate status, redirects, and selected security headers. Findings are automated observations, not a security certification.",
              },
              {
                icon: BarChart3,
                title: "Scores with the evidence behind them",
                desc: "Use capped technical and digital-presence scores as a starting point, with findings available to help explain them.",
              },
              {
                icon: Bot,
                title: "Helpful summaries when you need them",
                desc: "Turn recorded audit details into a readable summary. Review any generated text before sharing it with a prospect.",
              },
              {
                icon: FileSpreadsheet,
                title: "Reports you can work with",
                desc: "Export findings to Excel or PDF so your team can review the details and prepare its next steps.",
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
          <h2 className="text-3xl font-bold text-center text-slate-900 mb-12">A straightforward workflow</h2>
          <div className="grid md:grid-cols-4 gap-6">
            {[
              ["Step 1", "Choose your area", "Search by location and business type, or import a list you already have."],
              ["Step 2", "Review what’s public", "Check the website, security basics, and visible digital-presence signals."],
              ["Step 3", "Make your own call", "Read the evidence and suggestions; confirm details before acting on them."],
              ["Step 4", "Keep work moving", "Save businesses, prepare an outreach draft, or export a report for your team."],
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

      <section className="border-t border-slate-200 bg-slate-50 py-14">
        <div className="mx-auto max-w-4xl px-4 text-center sm:px-6">
          <h2 className="text-3xl font-semibold text-slate-900">Built to support your judgment</h2>
          <p className="mx-auto mt-4 max-w-2xl leading-7 text-slate-600">
            BizScope helps bring public business information and website observations into one
            workspace. It doesn’t replace careful research, your team’s experience, or a personal
            review before contacting a business.
          </p>
        </div>
      </section>

      <ContactSection />

      <footer className="flex flex-col items-center justify-between gap-3 border-t border-slate-200 bg-white px-4 py-7 text-xs text-slate-500 sm:flex-row sm:px-6">
        <span>BizScope AI · Business research, with the evidence kept in view.</span>
        <Link className="text-sm font-medium text-blue-700 hover:text-blue-900" to="/terms">
          Terms and conditions
        </Link>
      </footer>
      <HelpChatbot />
    </div>
  );
}
