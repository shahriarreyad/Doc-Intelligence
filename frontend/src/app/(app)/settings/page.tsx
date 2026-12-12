"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, CheckCircle2 } from "lucide-react";
import { api, ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { titleCase } from "@/lib/utils";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Select } from "@/components/ui/input";
import { ErrorState, Skeleton } from "@/components/ui/misc";
import { Table, TBody, TD, TH, THead, TR } from "@/components/ui/table";
import { PageHeader } from "@/components/page-header";

function Row({ label, value, ok }: { label: string; value: React.ReactNode; ok?: boolean }) {
  return (
    <div className="flex items-center justify-between gap-4 border-b py-2 text-xs last:border-0">
      <span className="text-muted-foreground">{label}</span>
      <span className="flex items-center gap-1 text-right font-medium text-navy-900">
        {ok === true ? <CheckCircle2 className="h-3.5 w-3.5 text-forest-600" /> : ok === false ? <AlertTriangle className="h-3.5 w-3.5 text-amber-600" /> : null}
        {value}
      </span>
    </div>
  );
}

export default function SettingsPage() {
  const { user } = useAuth();
  const qc = useQueryClient();
  const info = useQuery({ queryKey: ["system-info"], queryFn: api.systemInfo });
  const isAdmin = user?.role === "admin";
  const users = useQuery({ queryKey: ["users"], queryFn: api.users, enabled: isAdmin });
  const setRole = useMutation({ mutationFn: ({ id, role }: { id: string; role: string }) => api.setRole(id, role), onSuccess: () => qc.invalidateQueries({ queryKey: ["users"] }) });

  return (
    <div>
      <PageHeader title="Settings" description="Live runtime configuration reported by the API. Configuration is changed through environment variables (see .env.example); secrets are never shown here." />
      {info.isError ? <ErrorState error={info.error} onRetry={() => info.refetch()} /> : !info.data ? <Skeleton className="h-64" /> : (
        <div className="grid gap-4 lg:grid-cols-2">
          <Card>
            <CardHeader><CardTitle>Extraction</CardTitle>
              <CardDescription>
                {info.data.llm.is_real_llm ? "A real LLM provider is configured." : "No LLM is configured: extraction uses deterministic heuristic rules, labelled as such on every record."}
              </CardDescription>
            </CardHeader>
            <CardContent>
              <Row label="Provider" value={info.data.llm.provider} ok={info.data.llm.configured} />
              <Row label="Model" value={info.data.llm.model ?? "—"} />
              <Row label="Real LLM" value={info.data.llm.is_real_llm ? "yes" : "no"} />
              <Row label="Heuristic fallback on LLM failure" value={info.data.llm.fallback_to_heuristic ? "enabled" : "disabled"} />
            </CardContent>
          </Card>
          <Card>
            <CardHeader><CardTitle>OCR</CardTitle></CardHeader>
            <CardContent>
              <Row label="Primary engine" value={info.data.ocr.primary} />
              <Row label="Fallbacks" value={info.data.ocr.fallbacks.join(", ") || "none"} />
              <Row label="Tesseract available" value={info.data.ocr.tesseract_available ? "yes" : "no"} ok={info.data.ocr.tesseract_available} />
              <Row label="PaddleOCR available" value={info.data.ocr.paddle_available ? "yes" : "no (optional)"} />
              <Row label="Render DPI" value={info.data.ocr.dpi} />
            </CardContent>
          </Card>
          <Card>
            <CardHeader><CardTitle>Search embeddings</CardTitle>
              <CardDescription>{info.data.embeddings.semantic ? "Semantic embeddings are active." : "Hashing embeddings: lexical similarity only, not true semantic search."}</CardDescription>
            </CardHeader>
            <CardContent>
              <Row label="Provider" value={info.data.embeddings.provider} ok={info.data.embeddings.semantic} />
              <Row label="Model" value={info.data.embeddings.model} />
              <Row label="Dimensions" value={info.data.embeddings.dim} />
            </CardContent>
          </Card>
          <Card>
            <CardHeader><CardTitle>Infrastructure & limits</CardTitle></CardHeader>
            <CardContent>
              <Row label="Environment" value={info.data.environment} />
              <Row label="Queue mode" value={`${info.data.queue.mode} (concurrency ${info.data.queue.concurrency})`} />
              <Row label="Storage backend" value={info.data.storage.backend} />
              {Object.entries(info.data.limits).map(([k, v]) => <Row key={k} label={titleCase(k)} value={v} />)}
              {Object.entries(info.data.validation).map(([k, v]) => <Row key={k} label={titleCase(k)} value={v} />)}
            </CardContent>
          </Card>
        </div>
      )}

      <Card className="mt-4">
        <CardHeader><CardTitle>Users & roles</CardTitle>
          <CardDescription>Admins manage roles. Reviewers can correct and approve; viewers are read-only.</CardDescription>
        </CardHeader>
        <CardContent>
          {!isAdmin ? <p className="text-xs text-muted-foreground">Signed in as {user?.email} ({user?.role}). Only admins can manage users.</p> :
            users.isError ? <ErrorState error={users.error} /> : !users.data ? <Skeleton className="h-24" /> : (
              <Table>
                <THead><tr><TH>Email</TH><TH>Name</TH><TH>Active</TH><TH>Role</TH></tr></THead>
                <TBody>
                  {users.data.map((u) => (
                    <TR key={u.id}>
                      <TD className="text-xs font-medium">{u.email}</TD>
                      <TD className="text-xs">{u.full_name ?? "—"}</TD>
                      <TD className="text-xs text-muted-foreground">{u.is_active ? "yes" : "no"}</TD>
                      <TD>
                        <Select aria-label={`Role for ${u.email}`} value={u.role} disabled={u.id === user?.id || setRole.isPending}
                          onChange={(e) => setRole.mutate({ id: u.id, role: e.target.value })}>
                          {["admin", "reviewer", "viewer"].map((r) => <option key={r} value={r}>{r}</option>)}
                        </Select>
                      </TD>
                    </TR>
                  ))}
                </TBody>
              </Table>
            )}
          {setRole.error ? <p className="mt-2 text-xs text-danger-600">{(setRole.error as ApiError).message}</p> : null}
        </CardContent>
      </Card>
    </div>
  );
}
