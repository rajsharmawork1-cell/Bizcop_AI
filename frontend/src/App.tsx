import React, { Suspense, lazy } from "react";
import { BrowserRouter, Navigate, Route, Routes, useParams } from "react-router-dom";
import { AuthProvider, useAuth } from "@/hooks/useAuth";
import { ToastProvider } from "@/hooks/useToast";
import { AppShell } from "@/layouts/AppShell";
import { PageSpinner } from "@/components/ui";
import { LandingPage } from "@/pages/LandingPage";
import { ForgotPasswordPage, LoginPage, RegisterPage } from "@/pages/AuthPages";
import { TermsPage } from "@/pages/TermsPage";

const OverviewPage = lazy(() => import("@/pages/OverviewPage").then((m) => ({ default: m.OverviewPage })));
const DiscoverPage = lazy(() => import("@/pages/DiscoverPage").then((m) => ({ default: m.DiscoverPage })));
const BusinessesPage = lazy(() => import("@/pages/BusinessesPage").then((m) => ({ default: m.BusinessesPage })));
const BusinessDetailPage = lazy(() => import("@/pages/BusinessDetailPage").then((m) => ({ default: m.BusinessDetailPage })));
const ReportsPage = lazy(() => import("@/pages/ReportsPage").then((m) => ({ default: m.ReportsPage })));
const AdminPage = lazy(() => import("@/pages/SettingsAdminPages").then((m) => ({ default: m.AdminPage })));
const SettingsPage = lazy(() => import("@/pages/SettingsAdminPages").then((m) => ({ default: m.SettingsPage })));
const OrganizationManagementPage = lazy(() => import("@/pages/OrganizationManagementPage").then((m) => ({ default: m.OrganizationManagementPage })));
const SecurityMonitoringPage = lazy(() => import("@/pages/SecurityMonitoringPage").then((m) => ({ default: m.SecurityMonitoringPage })));
const FollowUpsPage = lazy(() => import("@/pages/FollowUpsPage").then((m) => ({ default: m.FollowUpsPage })));
const ApiManagementPage = lazy(() => import("@/pages/ApiManagementPage").then((m) => ({ default: m.ApiManagementPage })));
const SocialAuditPage = lazy(() => import("@/pages/SocialAuditPage").then((m) => ({ default: m.SocialAuditPage })));
const MonitoringPage = lazy(() => import("@/pages/MonitoringPage").then((m) => ({ default: m.MonitoringPage })));
const ContactInquiriesPage = lazy(() => import("@/pages/ContactInquiriesPage").then((m) => ({ default: m.ContactInquiriesPage })));

function ProtectedRoute({ children }: { children: React.ReactNode }) {
  const { user, loading } = useAuth();
  if (loading) return <PageSpinner label="Verifying session..." />;
  if (!user) return <Navigate to="/login" replace />;
  return <>{children}</>;
}

function LegacyBusinessRedirect() {
  const { businessId } = useParams<{ businessId: string }>();
  return <Navigate to={businessId ? `/businesses/${businessId}` : "/businesses"} replace />;
}

function LegacySocialRedirect() {
  const { businessId } = useParams<{ businessId: string }>();
  return <Navigate to={businessId ? `/social/${businessId}` : "/social"} replace />;
}

export function App() {
  return (
    <ToastProvider>
      <AuthProvider>
        <BrowserRouter>
          <Suspense fallback={<PageSpinner label="Loading page..." />}>
          <Routes>
            <Route path="/" element={<LandingPage />} />
            <Route path="/terms" element={<TermsPage />} />
            <Route path="/login" element={<LoginPage />} />
            <Route path="/register" element={<RegisterPage />} />
            <Route path="/forgot-password" element={<ForgotPasswordPage />} />

            {/* Clean top-level SaaS routes wrapped in authenticated AppShell */}
            <Route
              element={
                <ProtectedRoute>
                  <AppShell />
                </ProtectedRoute>
              }
            >
              <Route path="/dashboard" element={<OverviewPage />} />
              <Route path="/overview" element={<Navigate to="/dashboard" replace />} />
              <Route path="/discover" element={<DiscoverPage />} />
              <Route
                path="/businesses"
                element={
                  <BusinessesPage
                    title="All Businesses"
                    subtitle="Full directory of discovered and imported businesses"
                  />
                }
              />
              <Route path="/businesses/:businessId" element={<BusinessDetailPage />} />
              <Route
                path="/audit"
                element={
                  <BusinessesPage
                    title="Website Audits"
                    subtitle="Audited businesses list — inspect results, monitor clients, or re-run audits"
                    defaultSort="last_audited_at"
                    auditedOnly
                  />
                }
              />
              <Route path="/audits" element={<Navigate to="/audit" replace />} />
              <Route
                path="/security"
                element={
                  <BusinessesPage
                    title="Security Analysis"
                    subtitle="Focus on HTTP-only, unreachable, or TLS certificate review candidates"
                    defaultClassification="HTTP Only"
                  />
                }
              />
              <Route
                path="/seo"
                element={
                  <BusinessesPage
                    title="SEO Analysis"
                    subtitle="Evaluate title, meta description, viewport, sitemap, and broken links"
                    defaultSort="technical_health_score"
                  />
                }
              />
              <Route
                path="/ai"
                element={
                  <BusinessesPage
                    title="AI Intelligence"
                    subtitle="Open any business profile to generate grounded intelligence summaries and follow-up drafts"
                  />
                }
              />
              <Route
                path="/leads"
                element={
                  <BusinessesPage
                    title="Opportunity Leads"
                    subtitle="Businesses ranked by explainable digital improvement opportunity signals"
                    defaultSort="opportunity_score"
                    minOpportunity={30}
                  />
                }
              />
              <Route path="/reports" element={<ReportsPage />} />
              <Route path="/social" element={<SocialAuditPage />} />
              <Route path="/social/:businessId" element={<SocialAuditPage />} />
              <Route path="/monitoring" element={<MonitoringPage />} />
              <Route path="/settings" element={<SettingsPage />} />
              <Route path="/employees" element={<AdminPage />} />
              <Route path="/admin" element={<AdminPage />} />
              <Route path="/admin/security" element={<SecurityMonitoringPage />} />
              <Route path="/admin/api-management" element={<ApiManagementPage />} />
              <Route path="/admin/login-management" element={<AdminPage />} />
              <Route path="/admin/contact-inquiries" element={<ContactInquiriesPage />} />
              <Route path="/followups" element={<FollowUpsPage />} />
              <Route path="/organizations" element={<OrganizationManagementPage />} />
            </Route>

            {/* Backward-compatible redirects for any legacy /app/* URLs */}
            <Route path="/app" element={<Navigate to="/dashboard" replace />} />
            <Route path="/app/overview" element={<Navigate to="/dashboard" replace />} />
            <Route path="/app/discover" element={<Navigate to="/discover" replace />} />
            <Route path="/app/businesses" element={<Navigate to="/businesses" replace />} />
            <Route path="/app/businesses/:businessId" element={<LegacyBusinessRedirect />} />
            <Route path="/app/audits" element={<Navigate to="/audit" replace />} />
            <Route path="/app/security" element={<Navigate to="/security" replace />} />
            <Route path="/app/seo" element={<Navigate to="/seo" replace />} />
            <Route path="/app/ai" element={<Navigate to="/ai" replace />} />
            <Route path="/app/leads" element={<Navigate to="/leads" replace />} />
            <Route path="/app/reports" element={<Navigate to="/reports" replace />} />
            <Route path="/app/social" element={<Navigate to="/social" replace />} />
            <Route path="/app/social/:businessId" element={<LegacySocialRedirect />} />
            <Route path="/app/monitoring" element={<Navigate to="/monitoring" replace />} />
            <Route path="/app/settings" element={<Navigate to="/settings" replace />} />
            <Route path="/app/admin" element={<Navigate to="/admin" replace />} />
            <Route path="/app/organizations" element={<Navigate to="/organizations" replace />} />

            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
          </Suspense>
        </BrowserRouter>
      </AuthProvider>
    </ToastProvider>
  );
}

export default App;
