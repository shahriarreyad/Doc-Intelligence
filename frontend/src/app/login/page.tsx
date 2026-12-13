"use client";

import { Suspense, useEffect, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { useAuth } from "@/lib/auth";
import { API_URL, ApiError } from "@/lib/api";
import { Check, Copy, PlayCircle } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";

const schema = z.object({
  email: z.string().email("Enter a valid email"),
  password: z.string().min(8, "At least 8 characters"),
  full_name: z.string().optional(),
});
type Form = z.infer<typeof schema>;

type DemoAccount = { enabled: boolean; email?: string; password?: string; role?: string };

/** Demo credentials come from the API (server configuration), never from the frontend bundle. */
function DemoAccountCard() {
  const { login } = useAuth();
  const [demo, setDemo] = useState<DemoAccount | null>(null);
  const [busy, setBusy] = useState(false);
  const [copied, setCopied] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    fetch(`${API_URL}/api/v1/auth/demo`).then((r) => (r.ok ? r.json() : null)).then((d) => { if (alive) setDemo(d); }).catch(() => undefined);
    return () => { alive = false; };
  }, []);

  if (!demo?.enabled || !demo.email || !demo.password) return null;

  const signInAsDemo = async () => {
    setBusy(true); setError(null);
    try { await login(demo.email!, demo.password!); }
    catch (e) { setError(e instanceof ApiError ? e.message : "Demo sign-in failed"); setBusy(false); }
  };
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(`Email: ${demo.email}\nPassword: ${demo.password}`);
      setCopied(true); setTimeout(() => setCopied(false), 1500);
    } catch { /* clipboard unavailable */ }
  };

  return (
    <section aria-label="Try demo account" data-testid="demo-account" className="mb-6 rounded-lg border border-brand-200 bg-brand-50 p-4">
      <div className="flex items-start justify-between gap-2">
        <div>
          <h2 className="text-sm font-semibold text-ink-900">Try Demo Account</h2>
          <p className="mt-0.5 text-2xs text-ink-500">Reviewer access: upload, review and verify documents.</p>
        </div>
        <button type="button" onClick={copy} className="inline-flex shrink-0 items-center gap-1 rounded px-1.5 py-1 text-2xs font-medium text-brand-700 hover:bg-brand-100" aria-label="Copy credentials">
          {copied ? <Check className="h-3.5 w-3.5" /> : <Copy className="h-3.5 w-3.5" />}{copied ? "Copied" : "Copy Credentials"}
        </button>
      </div>
      <dl className="mt-3 grid grid-cols-[auto_minmax(0,1fr)] gap-x-3 gap-y-1 text-xs">
        <dt className="text-ink-500">Email</dt><dd className="truncate font-mono text-ink-900">{demo.email}</dd>
        <dt className="text-ink-500">Password</dt><dd className="truncate font-mono text-ink-900">{demo.password}</dd>
      </dl>
      {error ? <p role="alert" className="mt-2 text-xs text-danger-600">{error}</p> : null}
      <Button type="button" className="mt-3 w-full" onClick={signInAsDemo} disabled={busy}>
        <PlayCircle /> {busy ? "Signing in…" : "Login as Demo"}
      </Button>
    </section>
  );
}

function LoginForm() {
  const { login, register: signUp, user } = useAuth();
  const router = useRouter();
  const params = useSearchParams();
  const [mode, setMode] = useState<"login" | "register">("login");
  const [error, setError] = useState<string | null>(null);
  const form = useForm<Form>({ resolver: zodResolver(schema), defaultValues: { email: "", password: "", full_name: "" } });

  useEffect(() => {
    if (user) router.replace(params.get("next") || "/");
  }, [user, router, params]);

  const onSubmit = form.handleSubmit(async (v) => {
    setError(null);
    try {
      if (mode === "login") await login(v.email, v.password);
      else await signUp(v.email, v.password, v.full_name);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Sign in failed");
    }
  });

  return (
    <form onSubmit={onSubmit} className="space-y-4" aria-label={mode === "login" ? "Sign in" : "Create account"}>
      {mode === "register" ? (
        <div className="space-y-1.5">
          <Label htmlFor="full_name">Full name</Label>
          <Input id="full_name" {...form.register("full_name")} autoComplete="name" />
        </div>
      ) : null}
      <div className="space-y-1.5">
        <Label htmlFor="email">Email</Label>
        <Input id="email" type="email" {...form.register("email")} autoComplete="email" />
        {form.formState.errors.email ? <p className="text-xs text-danger-600">{form.formState.errors.email.message}</p> : null}
      </div>
      <div className="space-y-1.5">
        <Label htmlFor="password">Password</Label>
        <Input id="password" type="password" {...form.register("password")} autoComplete={mode === "login" ? "current-password" : "new-password"} />
        {form.formState.errors.password ? <p className="text-xs text-danger-600">{form.formState.errors.password.message}</p> : null}
      </div>
      {error ? <p role="alert" className="rounded-md bg-danger-50 px-3 py-2 text-xs text-danger-600">{error}</p> : null}
      <Button type="submit" className="w-full" disabled={form.formState.isSubmitting}>
        {mode === "login" ? "Sign in" : "Create account"}
      </Button>
      <p className="text-center text-xs text-muted-foreground">
        {mode === "login" ? "No account yet? " : "Already registered? "}
        <button type="button" className="font-semibold text-brand-700 hover:underline" onClick={() => { setMode(mode === "login" ? "register" : "login"); setError(null); }}>
          {mode === "login" ? "Create one" : "Sign in"}
        </button>
      </p>
      {mode === "register" ? <p className="text-center text-2xs text-muted-foreground">The first account on a new installation becomes the administrator.</p> : null}
    </form>
  );
}

export default function LoginPage() {
  return (
    <div className="grid min-h-screen bg-background lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
      <div className="hidden flex-col justify-between border-r border-border bg-white p-12 lg:flex">
        <div className="flex items-center gap-2">
          <span aria-hidden className="flex h-7 w-7 items-center justify-center rounded bg-brand-600 text-xs font-semibold text-white">D</span>
          <span className="text-[15px] font-semibold text-ink-900">DocuMind</span>
        </div>
        <div className="max-w-md space-y-5">
          <h2 className="text-2xl font-semibold leading-snug text-ink-900">Turn invoices, receipts and spreadsheets into verified financial data.</h2>
          <ul className="space-y-3 text-[13px] text-ink-600">
            <li className="border-l-2 border-brand-600 pl-3">OCR and extraction with source evidence for every field</li>
            <li className="border-l-2 border-brand-600 pl-3">Deterministic arithmetic checks, duplicate and conflict detection</li>
            <li className="border-l-2 border-brand-600 pl-3">PDF-to-PDF and PDF-to-Excel reconciliation with an audited review</li>
          </ul>
        </div>
        <p className="text-xs text-ink-500">Technical assessment build</p>
      </div>
      <div className="flex items-center justify-center p-6">
        <div className="w-full max-w-sm">
          <DemoAccountCard />
          <h1 className="text-lg font-semibold text-ink-900">Sign in</h1>
          <p className="mb-6 mt-1 text-[13px] text-ink-500">Use your DocuMind workspace account.</p>
          <Suspense>
            <LoginForm />
          </Suspense>
        </div>
      </div>
    </div>
  );
}
