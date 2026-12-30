import { useCallback, useEffect, useState } from "react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { Link, useNavigate } from "react-router-dom";
import { BarChart3, Landmark, RefreshCw, ShieldCheck } from "lucide-react";
import { useAuth } from "@/hooks/useAuth";
import { useToast } from "@/hooks/useToast";
import { api, getErrorMessage } from "@/services/api";
import { Button, Card } from "@/components/ui";

interface CaptchaState {
  required: boolean;
  captchaId: string;
  imageDataUrl: string;
  answer: string;
  enabledOptional: boolean;
  loading: boolean;
  error: string;
}

function useCaptchaChallenge() {
  const [state, setState] = useState<CaptchaState>({
    required: true,
    captchaId: "",
    imageDataUrl: "",
    answer: "",
    enabledOptional: true,
    loading: true,
    error: "",
  });

  const refreshCaptcha = useCallback(async () => {
    setState((prev) => ({
      ...prev,
      captchaId: "",
      imageDataUrl: "",
      answer: "",
      loading: true,
      error: "",
    }));
    let lastError: unknown = null;
    for (let attempt = 0; attempt < 3; attempt += 1) {
      try {
        const res = await api.get<{
          required: boolean;
          captcha_id: string;
          image_data_url: string;
        }>("/auth/captcha", {
          timeout: 180000,
        });
        if (!res.data.captcha_id || !res.data.image_data_url) {
          throw new Error("CAPTCHA response did not contain a challenge.");
        }
        setState((prev) => ({
          ...prev,
          required: Boolean(res.data.required),
          captchaId: res.data.captcha_id,
          imageDataUrl: res.data.image_data_url,
          loading: false,
        }));
        return;
      } catch (error) {
        lastError = error;
        if (attempt < 2) {
          await new Promise((resolve) => window.setTimeout(resolve, 1500 * (attempt + 1)));
        }
      }
    }

    setState((prev) => ({
      ...prev,
      loading: false,
      error:
        lastError instanceof Error
          ? `The secure login service is still starting. ${lastError.message} Refresh to retry.`
          : "Could not load CAPTCHA. Refresh to retry.",
    }));
  }, []);

  useEffect(() => {
    void refreshCaptcha();
  }, [refreshCaptcha]);

  const isActive = state.required || state.enabledOptional;
  const canSubmit =
    !isActive ||
    (!state.loading && Boolean(state.captchaId) && Boolean(state.imageDataUrl));

  return {
    state,
    isActive,
    canSubmit,
    setAnswer: (answer: string) => setState((prev) => ({ ...prev, answer })),
    setEnabledOptional: (enabledOptional: boolean) =>
      setState((prev) => ({ ...prev, enabledOptional })),
    refreshCaptcha,
  };
}

function CaptchaWidget({
  captcha,
}: {
  captcha: ReturnType<typeof useCaptchaChallenge>;
}) {
  const { state, isActive, setAnswer, setEnabledOptional, refreshCaptcha } = captcha;

  return (
    <div className="rounded-lg border border-slate-200 bg-slate-50/80 p-3 space-y-2.5">
      <div className="flex items-center justify-between gap-2">
        <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-slate-700">
          <ShieldCheck className="h-3.5 w-3.5 text-blue-600" />
          Security CAPTCHA {state.required ? "(Required)" : "(Optional)"}
        </span>
        {!state.required && (
          <label className="inline-flex items-center gap-1.5 text-[11px] text-slate-600 cursor-pointer">
            <input
              type="checkbox"
              checked={state.enabledOptional}
              onChange={(e) => setEnabledOptional(e.target.checked)}
            />
            <span>Use CAPTCHA</span>
          </label>
        )}
      </div>

      {isActive && (
        <div className="space-y-2">
          <div className="flex items-center gap-2">
            {state.imageDataUrl ? (
              <img
                src={state.imageDataUrl}
                alt="Security verification CAPTCHA"
                className="h-[54px] w-[186px] rounded-md border border-slate-300 bg-white object-contain"
              />
            ) : (
              <div className="h-[54px] w-[186px] rounded-md border border-slate-200 bg-white flex items-center justify-center text-xs text-slate-400">
                {state.loading ? "Loading..." : "Unavailable"}
              </div>
            )}
            <button
              type="button"
              onClick={() => void refreshCaptcha()}
              disabled={state.loading}
              className="inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white px-2.5 py-2 text-xs font-medium text-slate-700 hover:bg-slate-100 disabled:opacity-50"
              title="Generate new CAPTCHA challenge"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${state.loading ? "animate-spin" : ""}`} />
              Refresh
            </button>
          </div>
          {state.error ? (
            <p role="alert" className="text-xs text-rose-600">{state.error}</p>
          ) : state.imageDataUrl ? (
            <input
              type="text"
              required={isActive}
              autoComplete="off"
              value={state.answer}
              onChange={(e) => setAnswer(e.target.value.toUpperCase())}
              placeholder="Enter the 6-character code above"
              className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm uppercase tracking-widest focus:border-blue-500 focus:outline-none"
            />
          ) : null}
        </div>
      )}
    </div>
  );
}

const loginSchema = z.object({
  email: z.string().email("Enter a valid email"),
  password: z.string().min(1, "Password is required"),
  mfa_code: z.string().optional(),
  termsAccepted: z.boolean().refine((accepted) => accepted, {
    message: "Please agree to the Terms and Conditions to sign in.",
  }),
});

const registerSchema = z.object({
  full_name: z.string().min(2, "Full name is required"),
  organization_name: z.string().min(2, "Organization name is required"),
  email: z.string().email("Enter a valid email"),
  password: z.string().min(8, "Password must be at least 8 characters"),
});

export function LoginPage() {
  const { login } = useAuth();
  const { notify } = useToast();
  const navigate = useNavigate();
  const [submitting, setSubmitting] = useState(false);
  const [showMfaInput, setShowMfaInput] = useState(false);
  const [publicRegistrationOpen, setPublicRegistrationOpen] = useState<boolean | null>(null);
  const captcha = useCaptchaChallenge();

  useEffect(() => {
    api
      .get<{ public_registration_open: boolean }>("/auth/registration-status")
      .then((res) => setPublicRegistrationOpen(Boolean(res.data?.public_registration_open)))
      .catch(() => setPublicRegistrationOpen(false));
  }, []);
  const {
    register,
    handleSubmit,
    formState: { errors },
  } = useForm<z.infer<typeof loginSchema>>({ resolver: zodResolver(loginSchema) });

  const onSubmit = async (values: z.infer<typeof loginSchema>) => {
    if (!captcha.canSubmit) return;
    setSubmitting(true);
    try {
      await login(
        values.email,
        values.password,
        values.mfa_code?.trim() || undefined,
        captcha.isActive ? captcha.state.captchaId : undefined,
        captcha.isActive ? captcha.state.answer : undefined
      );
      notify("Signed in to BizScope AI", "success");
      navigate("/dashboard");
    } catch (err) {
      const msg = getErrorMessage(err);
      if (msg.toLowerCase().includes("mfa")) {
        setShowMfaInput(true);
      }
      if (captcha.isActive) {
        void captcha.refreshCaptcha();
      }
      notify(msg, "error");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="min-h-screen flex items-center justify-center bg-slate-100 px-4 py-12">
      <Card className="w-full max-w-md p-8">
        <Link to="/" className="flex items-center gap-2 mb-6">
          <div className="h-8 w-8 rounded-lg bg-navy-900 text-white flex items-center justify-center">
            <BarChart3 className="h-5 w-5" />
          </div>
          <span className="text-lg font-bold text-slate-900">BizScope AI</span>
        </Link>
        <h1 className="text-2xl font-bold text-slate-900">Sign in to your account</h1>
        <p className="mt-1 text-sm text-slate-500">Access your organization workspace</p>

        <form onSubmit={handleSubmit(onSubmit)} className="mt-6 space-y-4">
          <div>
            <label className="block text-sm font-medium text-slate-700 mb-1">Work Email</label>
            <input
              type="email"
              {...register("email")}
              placeholder="you@agency.com"
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none"
            />
            {errors.email && <p className="mt-1 text-xs text-rose-600">{errors.email.message}</p>}
          </div>
          <div>
            <label className="block text-sm font-medium text-slate-700 mb-1">Password</label>
            <input
              type="password"
              {...register("password")}
              placeholder="••••••••"
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none"
            />
            {errors.password && <p className="mt-1 text-xs text-rose-600">{errors.password.message}</p>}
          </div>
          {showMfaInput ? (
            <div>
              <label className="block text-sm font-medium text-slate-700 mb-1">
                Root Admin MFA Code (6 digits)
              </label>
              <input
                type="text"
                inputMode="numeric"
                maxLength={6}
                {...register("mfa_code")}
                placeholder="123456"
                className="w-full rounded-lg border border-blue-400 px-3 py-2 text-sm tracking-widest focus:border-blue-500 focus:outline-none"
              />
            </div>
          ) : (
            <div className="flex items-center justify-between">
              <button
                type="button"
                onClick={() => setShowMfaInput(true)}
                className="text-xs text-slate-500 hover:text-slate-700"
              >
                Have a Root Admin MFA code?
              </button>
              <Link to="/forgot-password" className="text-xs text-blue-600 hover:underline">
                Forgot password?
              </Link>
            </div>
          )}
          <div>
            <div className="flex items-start gap-2 text-sm text-slate-600">
              <input
                id="login-terms"
                type="checkbox"
                {...register("termsAccepted")}
                className="mt-1 h-4 w-4 rounded border-slate-300 text-blue-600 focus:ring-blue-600"
              />
              <div className="leading-6">
                <label htmlFor="login-terms">I have read and agree to the </label>
                <Link
                  to="/terms"
                  target="_blank"
                  rel="noreferrer"
                  className="font-medium text-blue-700 underline hover:text-blue-900"
                >
                  Terms and Conditions
                </Link>
                .
              </div>
            </div>
            {errors.termsAccepted && (
              <p className="mt-1 text-xs text-rose-600">{errors.termsAccepted.message}</p>
            )}
          </div>
          <CaptchaWidget captcha={captcha} />
          <Button type="submit" loading={submitting} disabled={!captcha.canSubmit} className="w-full">
            Sign In
          </Button>
        </form>

        {publicRegistrationOpen ? (
          <p className="mt-6 text-center text-sm text-slate-600">
            Initial setup:{" "}
            <Link to="/register" className="font-semibold text-blue-600 hover:underline">
              Initialize Root Admin &amp; Organization
            </Link>
          </p>
        ) : (
          <p className="mt-6 text-center text-xs text-slate-500">
            New organization accounts are provisioned exclusively by the Root Admin via Organization Management.
          </p>
        )}
      </Card>
    </div>
  );
}

export function RegisterPage() {
  const { register: registerUser } = useAuth();
  const { notify } = useToast();
  const navigate = useNavigate();
  const [submitting, setSubmitting] = useState(false);
  const [checkingStatus, setCheckingStatus] = useState(true);
  const [publicRegistrationOpen, setPublicRegistrationOpen] = useState(false);
  const captcha = useCaptchaChallenge();

  useEffect(() => {
    api
      .get<{ public_registration_open: boolean }>("/auth/registration-status")
      .then((res) => setPublicRegistrationOpen(Boolean(res.data?.public_registration_open)))
      .catch(() => setPublicRegistrationOpen(false))
      .finally(() => setCheckingStatus(false));
  }, []);

  const {
    register,
    handleSubmit,
    formState: { errors },
  } = useForm<z.infer<typeof registerSchema>>({ resolver: zodResolver(registerSchema) });

  const onSubmit = async (values: z.infer<typeof registerSchema>) => {
    if (!captcha.canSubmit) return;
    setSubmitting(true);
    try {
      await registerUser({
        ...values,
        ...(captcha.isActive
          ? { captcha_id: captcha.state.captchaId, captcha_answer: captcha.state.answer }
          : {}),
      });
      notify("Root Admin & organization workspace created!", "success");
      navigate("/dashboard");
    } catch (err) {
      if (captcha.isActive) {
        void captcha.refreshCaptcha();
      }
      notify(getErrorMessage(err), "error");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="min-h-screen flex items-center justify-center bg-slate-100 px-4 py-12">
      <Card className="w-full max-w-md p-8">
        <Link to="/" className="flex items-center gap-2 mb-6">
          <div className="h-8 w-8 rounded-lg bg-navy-900 text-white flex items-center justify-center">
            <BarChart3 className="h-5 w-5" />
          </div>
          <span className="text-lg font-bold text-slate-900">BizScope AI</span>
        </Link>
        {checkingStatus ? (
          <p className="text-sm text-slate-500 py-6 text-center">Checking platform registration status...</p>
        ) : !publicRegistrationOpen ? (
          <div className="space-y-4">
            <div className="h-11 w-11 rounded-xl bg-amber-50 border border-amber-200 flex items-center justify-center text-amber-700">
              <Landmark className="h-6 w-6" />
            </div>
            <h1 className="text-xl font-bold text-slate-900">
              Organization Creation Restricted
            </h1>
            <p className="text-sm text-slate-600 leading-relaxed">
              Public self-registration is disabled. New organization accounts can only be created by the platform{" "}
              <strong>Root Admin</strong> from the <strong>Organization Management</strong> console.
            </p>
            <Link
              to="/login"
              className="inline-flex w-full items-center justify-center rounded-lg bg-navy-900 px-4 py-2.5 text-sm font-semibold text-white hover:bg-slate-800 transition-colors"
            >
              Go to Sign In
            </Link>
          </div>
        ) : (
          <>
        <h1 className="text-2xl font-bold text-slate-900">Initialize Root Admin Workspace</h1>
        <p className="mt-1 text-sm text-slate-500">First-time platform setup (creates designated Root Admin)</p>

        <form onSubmit={handleSubmit(onSubmit)} className="mt-6 space-y-4">
          <div>
            <label className="block text-sm font-medium text-slate-700 mb-1">Full Name</label>
            <input
              type="text"
              {...register("full_name")}
              placeholder="Aarav Mehta"
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none"
            />
            {errors.full_name && <p className="mt-1 text-xs text-rose-600">{errors.full_name.message}</p>}
          </div>
          <div>
            <label className="block text-sm font-medium text-slate-700 mb-1">Agency / Company Name</label>
            <input
              type="text"
              {...register("organization_name")}
              placeholder="Summit Digital Agency"
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none"
            />
            {errors.organization_name && (
              <p className="mt-1 text-xs text-rose-600">{errors.organization_name.message}</p>
            )}
          </div>
          <div>
            <label className="block text-sm font-medium text-slate-700 mb-1">Work Email</label>
            <input
              type="email"
              {...register("email")}
              placeholder="you@agency.com"
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none"
            />
            {errors.email && <p className="mt-1 text-xs text-rose-600">{errors.email.message}</p>}
          </div>
          <div>
            <label className="block text-sm font-medium text-slate-700 mb-1">Password</label>
            <input
              type="password"
              {...register("password")}
              placeholder="8+ chars (upper, lower, number, symbol)"
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none"
            />
            {errors.password && <p className="mt-1 text-xs text-rose-600">{errors.password.message}</p>}
          </div>
          <CaptchaWidget captcha={captcha} />
          <Button type="submit" loading={submitting} disabled={!captcha.canSubmit} className="w-full">
            Create Account
          </Button>
        </form>

        <p className="mt-6 text-center text-sm text-slate-600">
          Already have an account?{" "}
          <Link to="/login" className="font-semibold text-blue-600 hover:underline">
            Sign in
          </Link>
        </p>
          </>
        )}
      </Card>
    </div>
  );
}

export function ForgotPasswordPage() {
  const [email, setEmail] = useState("");
  const [sent, setSent] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const { notify } = useToast();
  const captcha = useCaptchaChallenge();

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!captcha.canSubmit) return;
    setSubmitting(true);
    try {
      await api.post("/auth/forgot-password", {
        email,
        ...(captcha.isActive
          ? { captcha_id: captcha.state.captchaId, captcha_answer: captcha.state.answer }
          : {}),
      });
      setSent(true);
      notify("Password reset request processed", "success");
    } catch (err) {
      if (captcha.isActive) {
        void captcha.refreshCaptcha();
      }
      notify(getErrorMessage(err), "error");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="min-h-screen flex items-center justify-center bg-slate-100 px-4">
      <Card className="w-full max-w-md p-8">
        <h1 className="text-xl font-bold text-slate-900">Reset your password</h1>
        <p className="mt-1 text-sm text-slate-500">
          Enter your account email to request a password reset token.
        </p>
        {sent ? (
          <div className="mt-6 rounded-lg bg-emerald-50 border border-emerald-200 p-4 text-sm text-emerald-800">
            If an account exists for <strong>{email}</strong>, reset instructions have been issued.
          </div>
        ) : (
          <form onSubmit={submit} className="mt-6 space-y-4">
            <input
              type="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="you@agency.com"
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none"
            />
            <CaptchaWidget captcha={captcha} />
            <Button type="submit" loading={submitting} disabled={!captcha.canSubmit} className="w-full">
              Request Reset
            </Button>
          </form>
        )}
        <p className="mt-5 text-center text-sm">
          <Link to="/login" className="text-blue-600 hover:underline">
            Back to Sign In
          </Link>
        </p>
      </Card>
    </div>
  );
}
