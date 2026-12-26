export type User = { id: string; email: string; role: "requester" | "approver" };

export type Weights = Record<"price" | "delivery" | "warranty" | "payment", string>;

export type DocumentOut = { id: string; filename: string; pages: number };

export type RequestOut = {
  id: string;
  created_by: string;
  status: "draft" | "open" | "closed";
  title: string;
  quantity: number;
  min_ram_gb: number;
  min_storage_gb: number;
  min_warranty_months: number;
  budget_per_unit: string;
  currency: string;
  max_delivery_days: number | null;
  weights: Weights;
  documents: DocumentOut[];
  runs: { id: string; status: RunStatus; created_at: string }[];
};

export type RunStatus =
  | "processing"
  | "needs_review"
  | "awaiting_approval"
  | "approved"
  | "rejected"
  | "failed";

export type FieldOut = {
  path: string;
  raw_text: string | null;
  quote: string | null;
  page: number | null;
  value: string | null;
  status: string;
  boxes: [number, number, number, number][];
  review?: { action: string; by: string; reason: string; original: string | null } | null;
};

export type ReviewItem = { code: string; path: string | null };

export type RunDocument = {
  id: string;
  filename: string;
  status: "pending" | "extracted" | "failed" | "excluded";
  line_index: number | null;
  exclude_reason: string | null;
  fields: FieldOut[];
  review_items: ReviewItem[];
};

export type QuoteResult = {
  document_id: string;
  vendor_name: string;
  model: string | null;
  eligible: boolean;
  failures: string[];
  missing: string[];
  notes: string[];
  landed_total: string;
  effective_unit_cost: string;
  tax: string | null;
  score: string | null;
  rank: number | null;
  ram_gb: number;
  storage_gb: number;
  warranty_months: number;
  delivery_days: number | null;
  payment_days: number | null;
  price_path: string;
};

export type Reason = { text: string; document_id: string; field_names: string[] };

export type RunOut = {
  id: string;
  request_id: string;
  status: RunStatus;
  error: string | null;
  check_values: boolean;
  as_of: string | null;
  documents: RunDocument[];
  results: QuoteResult[];
  explanation: {
    summary: string;
    strengths: Reason[];
    tradeoffs: Reason[];
    risks: Reason[];
  } | null;
  approval: {
    decision: "approve" | "reject";
    document_id: string | null;
    reason: string;
    approver_email: string;
    at: string;
  } | null;
};

export type ReviewAction = {
  type: "confirm" | "correct" | "not_stated" | "acknowledge" | "select_line" | "retry" | "exclude";
  document_id: string;
  path?: string;
  value?: string;
  line_index?: number;
  code?: string;
  reason: string;
};
