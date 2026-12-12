"use client";

import { Suspense, useEffect, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { FileSearch, ShieldCheck, Sparkles, Workflow } from "lucide-react";
import { useAuth } from "@/lib/auth";
import { ApiError } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";

const schema = z.object({
  email: z.string().email("Enter a valid email"),
  password: z.string().min(8, "At least 8 characters"),
  full_name: z.string().optional(),
});
type Form = z.infer<typeof schema>;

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
        <button type="button" className="font-semibold text-teal-700 hover:underline" onClick={() => { setMode(mode === "login" ? "register" : "login"); setError(null); }}>
          {mode === "login" ? "Create one" : "Sign in"}
        </button>
      </p>
      {mode === "register" ? <p className="text-center text-[11px] text-muted-foreground">The first account on a new installation becomes the administrator.</p> : null}
    </form>
  );
}

export default function LoginPage() {
  return (
    <div className="grid min-h-screen lg:grid-cols-2">
      <div className="relative hidden flex-col justify-between overflow-hidden bg-navy-900 p-12 text-white lg:flex">
        <div className="absolute -right-24 -top-24 h-96 w-96 rounded-full bg-teal-500/20 blur-3xl" />
        <div className="absolute -bottom-32 -left-16 h-96 w-96 rounded-full bg-forest-600/30 blur-3xl" />
        <div className="relative flex items-center gap-2">
          <span className="flex h-9 w-9 items-center justify-center rounded-md bg-gradient-to-br from-teal-500 to-forest-600"><FileSearch className="h-5 w-5" /></span>
          <span className="text-lg font-semibold">DocuMind <span className="text-teal-400">AI</span></span>
        </div>
        <div className="relative max-w-md space-y-6">
          <h2 className="text-3xl font-semibold leading-tight">Turn invoices, receipts and spreadsheets into verified financial data.</h2>
          <ul className="space-y-3 text-sm text-navy-100/80">
            <li className="flex gap-3"><Sparkles className="h-5 w-5 shrink-0 text-teal-400" />OCR and AI extraction with source evidence for every field</li>
            <li className="flex gap-3"><ShieldCheck className="h-5 w-5 shrink-0 text-teal-400" />Deterministic arithmetic checks, duplicate and conflict detection</li>
            <li className="flex gap-3"><Workflow className="h-5 w-5 shrink-0 text-teal-400" />PDF-to-PDF and PDF-to-Excel reconciliation with audited review</li>
          </ul>
        </div>
        <p className="relative text-xs text-navy-100/50">Technical assessment build</p>
      </div>
      <div className="flex items-center justify-center p-6">
        <div className="w-full max-w-sm">
          <h1 className="text-xl font-semibold text-navy-900">Welcome</h1>
          <p className="mb-6 mt-1 text-sm text-muted-foreground">Sign in to your workspace.</p>
          <Suspense>
            <LoginForm />
          </Suspense>
        </div>
      </div>
    </div>
  );
}
