export type DocumentStatus = "PENDING" | "QUEUED" | "PROCESSING" | "COMPLETED" | "FAILED" | "NEEDS_REVIEW";
export type ValidationStatus = "PASS" | "WARNING" | "FAIL" | "NOT_COMPARABLE" | "NEEDS_REVIEW";
export type ComparisonStatus = "MATCH" | "MISMATCH" | "NOT_COMPARABLE" | "NEEDS_REVIEW";

export interface User {
  id: string;
  email: string;
  full_name: string | null;
  role: "admin" | "reviewer" | "viewer";
  is_active: boolean;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
  user: User;
}

export interface Page<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
}

export interface Job {
  id: string;
  document_id: string;
  job_type: string;
  status: string;
  attempt: number;
  stage: string | null;
  progress: number;
  pages_total: number | null;
  pages_done: number;
  checkpoint: Record<string, unknown> | null;
  error: string | null;
  peak_memory_mb: number | null;
  started_at: string | null;
  finished_at: string | null;
  created_at: string;
}

export interface DocumentSummary {
  id: string;
  filename: string;
  content_type: string;
  file_type: "pdf" | "image" | "xlsx" | "xls" | "csv";
  size_bytes: number;
  sha256: string;
  page_count: number | null;
  is_scanned: boolean | null;
  document_class: string | null;
  status: DocumentStatus;
  review_status: string;
  processing_mode: string | null;
  extraction_version: string | null;
  error_message: string | null;
  batch_id: string | null;
  duplicate_of_id: string | null;
  processing_ms: number | null;
  created_at: string;
  updated_at: string;
  processing_completed_at: string | null;
}

export interface DocumentListItem extends DocumentSummary {
  invoice_number: string | null;
  supplier_name: string | null;
  total: string | null;
  currency: string | null;
  validation_status: ValidationStatus | null;
  issue_count: number;
}

export interface DocumentDetail extends DocumentSummary {
  metadata: Record<string, unknown>;
  jobs: Job[];
}

export interface LineItem {
  id: string;
  position: number;
  description: string | null;
  quantity: string | null;
  unit_price: string | null;
  amount: string | null;
  tax: string | null;
  source_page: number | null;
  evidence: string | null;
}

export interface ValidationIssue {
  id: string;
  rule_id: string;
  severity: "INFO" | "WARNING" | "ERROR";
  status: string;
  field: string | null;
  expected: string | null;
  actual: string | null;
  difference: string | null;
  evidence: string | null;
  explanation: string;
}

export interface FieldEvidence {
  text: string | null;
  page: number | null;
  raw: string | null;
}

export interface Invoice {
  id: string;
  document_id: string;
  record_index: number;
  document_class: string | null;
  invoice_number: string | null;
  invoice_date: string | null;
  supplier_name: string | null;
  customer_name: string | null;
  currency: string | null;
  subtotal: string | null;
  tax: string | null;
  tax_rate: string | null;
  discount: string | null;
  shipping: string | null;
  other_charges: string | null;
  total: string | null;
  extraction_method: string;
  model_name: string | null;
  prompt_version: string | null;
  extraction_version: string | null;
  confidence: number | null;
  field_evidence: Record<string, FieldEvidence>;
  field_confidence: Record<string, number>;
  missing_fields: string[];
  quality: {
    ungrounded_fields?: string[];
    ambiguous_fields?: string[];
    human_verified_fields?: string[];
    warnings?: string[];
    total_composition?: string | null;
    checks_run?: string[];
    conflicts?: Record<string, { rules: string; llm: string; llm_grounded?: boolean }>;
    field_status?: Record<string, FieldStatus>;
  };
  llm_usage: Record<string, number> | null;
  validation_status: ValidationStatus | null;
  requires_review: boolean;
  review_status: string;
  is_corrected: boolean;
  line_items: LineItem[];
  validation_errors: ValidationIssue[];
}

export interface ComparisonResult {
  field: string;
  status: string;
  source_value: string | null;
  target_value: string | null;
  difference: string | null;
  explanation: string | null;
}

export interface Comparison {
  id: string;
  comparison_type: string;
  source_document_id: string;
  target_document_id: string;
  source_invoice_id: string | null;
  target_invoice_id: string | null;
  status: ComparisonStatus;
  relationship_type: string | null;
  match_strategy: string | null;
  similarity_score: number | null;
  requires_review: boolean;
  review_status: string;
  triggered_by: string;
  summary: {
    matched_fields?: string[];
    mismatched_fields?: string[];
    not_comparable_fields?: string[];
    differences?: { field: string; source: string | null; target: string | null; difference: string | null }[];
    requires_review?: boolean;
    notes?: string[];
  };
  created_at: string;
  results: ComparisonResult[];
  source_filename: string | null;
  target_filename: string | null;
}

export interface Correction {
  id: string;
  invoice_id: string;
  user_id: string | null;
  action: string;
  field_path: string | null;
  old_value: string | null;
  new_value: string | null;
  reason: string | null;
  created_at: string;
}

export interface DocumentResult {
  document: DocumentSummary;
  invoices: Invoice[];
  comparisons: Comparison[];
  corrections: Correction[];
}

export interface ExtractedText {
  page_number: number;
  sheet_name: string | null;
  source: string;
  text: string;
  char_count: number;
  ocr_confidence: number | null;
  error: string | null;
}

export interface HistoryEvent {
  id: string;
  document_id: string;
  job_id: string | null;
  user_id: string | null;
  event: string;
  status: string | null;
  message: string | null;
  details: Record<string, unknown> | null;
  created_at: string;
  filename?: string | null;
}

export interface UploadItem {
  filename: string;
  accepted: boolean;
  document_id: string | null;
  job_id: string | null;
  duplicate_of: string | null;
  error: { code: string; message: string } | null;
}

export interface UploadResponse {
  batch_id: string;
  accepted: number;
  rejected: number;
  items: UploadItem[];
}

export interface Overview {
  totals: {
    documents: number;
    completed: number;
    needs_review: number;
    failed: number;
    processing: number;
    pages: number;
    validation_issues: number;
    retried_jobs: number;
  };
  success_rate: number | null;
  processing_time_ms: { avg: number | null; p50: number | null; p95: number | null; samples: number };
  by_status: Record<string, number>;
  by_file_type: Record<string, number>;
  by_class: Record<string, number>;
  validation_status: Record<string, number>;
  top_issues: { rule_id: string; count: number }[];
  comparisons: Record<string, number>;
  extraction_methods: Record<string, number>;
  daily: { date: string; uploaded: number; completed: number; failed: number }[];
  config: Record<string, string | null>;
}

export interface SearchHit {
  document_id: string;
  filename: string;
  score: number;
  snippet: string | null;
  page_number: number | null;
  status: string;
  file_type: string;
  invoice: {
    id: string;
    invoice_number: string | null;
    invoice_date: string | null;
    supplier_name: string | null;
    customer_name: string | null;
    total: string | null;
    currency: string | null;
  } | null;
  match: string[];
}

export interface SearchResponse {
  mode: "keyword" | "semantic";
  total: number;
  results: SearchHit[];
  semantic?: boolean;
  model?: string;
  note?: string | null;
  fallback_reason?: string;
}

export interface ReviewItem {
  invoice_id: string;
  document_id: string;
  filename: string;
  file_type: string;
  document_status: string;
  invoice_number: string | null;
  supplier_name: string | null;
  total: string | null;
  currency: string | null;
  validation_status: string | null;
  review_status: string;
  issues: { rule_id: string; status: string; field: string | null; explanation: string }[];
  confidence: number | null;
  extraction_method: string;
  created_at: string;
}

export interface SystemInfo {
  environment: string;
  llm: { provider: string; model: string | null; configured: boolean; fallback_to_heuristic: boolean; is_real_llm: boolean };
  embeddings: { provider: string; model: string; dim: number; semantic: boolean };
  ocr: { primary: string; fallbacks: string[]; tesseract_available: boolean; paddle_available: boolean; dpi: number };
  queue: { mode: string; concurrency: number };
  storage: { backend: string };
  limits: Record<string, number>;
  validation: Record<string, string>;
}

export type FieldStatusValue = "AUTO_ACCEPTED" | "NEEDS_REVIEW" | "MISSING" | "CONFLICTED";

export interface FieldStatus {
  status: FieldStatusValue;
  reasons: string[];
  alternatives?: { rules: string; llm: string };
}

/** One word on a page: text, confidence (null for digital text), box [x0, y0, x1, y1] in 0..1, line index. */
export interface PageWord {
  t: string;
  c: number | null;
  b: [number, number, number, number];
  l: number;
}

export interface PageWords {
  page_number: number;
  source: string;
  aligned: boolean;
  words: PageWord[];
}
