export type ThemePref = "light" | "dark" | "system";
export type LanguagePref = "auto" | "en" | "bn";

export interface User {
  id: string;
  email: string;
  first_name: string;
  last_name: string;
  avatar_url: string;
  theme_preference: ThemePref;
  language_preference: LanguagePref;
  improve_model_opt_in: boolean;
  is_admin: boolean;
  has_password: boolean;
  created_at: string;
}

export interface AuthResponse {
  user: User;
  csrf_token: string;
}

export interface BrandCard {
  id: number;
  name: string;
  strength: string;
  dosage_form: string;
  medicine_type: string;
  generic_id: number;
  generic_name: string;
  therapeutic_class: string;
  manufacturer_name: string;
  unit_price_bdt: number | null;
  unit_price_raw: string;
  strip_price_bdt: number | null;
  strip_price_raw: string;
  pack_size_info: string;
  pack_image_url: string;
  medex_url: string;
  alternate_count: number;
  average_rating?: number | null;
  review_count?: number;
}

export interface DirectoryFilters {
  types: string[];
  dosage_forms: string[];
  manufacturers: string[];
}

export interface BrandDirectoryResponse {
  page: number;
  page_size: number;
  total: number;
  total_pages: number;
  items: BrandCard[];
}

export interface ReviewAuthor {
  id: string;
  display_name: string;
  initial: string;
}

export interface ReviewItem {
  id: number;
  brand_id: number;
  rating: number;
  comment: string;
  author: ReviewAuthor;
  is_owner: boolean;
  created_at: string;
  updated_at: string;
}

export interface UserReviewItem {
  id: number;
  brand_id: number;
  brand_name: string;
  brand_strength: string;
  dosage_form: string;
  generic_name: string;
  manufacturer_name: string;
  rating: number;
  comment: string;
  created_at: string;
  updated_at: string;
}

export interface RatingSummary {
  average_rating: number | null;
  review_count: number;
  distribution: Record<string, number>;
}

export interface ReviewListResponse {
  brand_id: number;
  summary: RatingSummary;
  my_review: ReviewItem | null;
  page: number;
  page_size: number;
  total: number;
  items: ReviewItem[];
}

export interface BrandDetail {
  id: number;
  name: string;
  strength: string;
  dosage_form: string;
  medicine_type: string;
  generic_id: number;
  generic_name: string;
  generic_slug: string;
  therapeutic_class: string;
  manufacturer_name: string;
  unit_price_bdt: number | null;
  unit_price_raw: string;
  strip_price_bdt: number | null;
  strip_price_raw: string;
  pack_size_info: string;
  pack_image_url: string;
  medex_url: string;
  alternate_count: number;
  description: string;
  indications: string;
  pharmacology: string;
  dosage_administration: string;
  side_effects: string;
  interaction: string;
  contraindications: string;
  pregnancy_lactation: string;
  precautions_warnings: string;
  special_populations: string;
  overdose_effects: string;
  storage_conditions: string;
  chemical_structure: string;
  reconstitution: string;
  common_questions: Array<{ question?: string; answer?: string; [k: string]: unknown }>;
  innovators_monograph: string[];
  rating_summary: RatingSummary;
  my_review: ReviewItem | null;
  alternate_brands: BrandCard[];
}

export interface AlternateBrandsData {
  generic_name: string;
  dosage_form?: string | null;
  strength?: string | null;
  total_found: number;
  items: BrandCard[];
}

export interface InteractionFinding {
  medicine_a: string;
  generic_a: string;
  medicine_b: string;
  generic_b: string;
  severity_hint: "high_caution" | "potential_interaction" | "none_explicit" | string;
  interaction_notes: string;
  medex_url: string;
}

export interface InteractionReport {
  resolved_medicines: Array<{ input: string; generic_name: string; therapeutic_class: string }>;
  findings: InteractionFinding[];
  general_monograph_notes: Array<{ generic_name: string; interaction: string; medex_url: string }>;
}

export interface Citation {
  title: string;
  generic_name: string;
  url: string;
}

export interface ToolCallTrace {
  tool: string;
  args: Record<string, unknown>;
  result_count: number;
  duration_ms: number;
}

export interface ChatMessage {
  id: string;
  session_id: string;
  parent_id: string | null;
  branch_group_id: string | null;
  version_index: number;
  role: "user" | "assistant";
  content: string;
  general_content: string | null;
  dual_response: boolean;
  model_name: string;
  provider_name: string;
  tool_calls: ToolCallTrace[];
  medicine_cards: BrandCard[];
  alternate_brands?: AlternateBrandsData | null;
  interaction_report?: InteractionReport | null;
  citations: Citation[];
  safety_flags: string[];
  followups?: string[];
  latency_ms: number | null;
  user_feedback: "up" | "down" | null;
  created_at: string;
  isStreaming?: boolean;
  statusMessage?: string;
}

export interface ChatSessionSummary {
  id: string;
  title: string;
  is_pinned: boolean;
  share_id: string | null;
  shared_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface ChatSessionDetail extends ChatSessionSummary {
  messages: ChatMessage[];
}

export interface ShareLinkItem {
  session_id: string;
  title: string;
  share_id: string;
  share_url: string;
  shared_at: string | null;
}

export interface ModelOption {
  id: string;
  label: string;
  provider: string;
  description: string;
}

export interface LLMProviderItem {
  id: number;
  name: string;
  is_active: boolean;
  priority: number;
  default_model: string;
  has_api_key: boolean;
}

export interface VisionScanResult {
  image_type: string;
  summary: string;
  detected_medicines: Array<{
    brand_or_generic: string;
    strength: string;
    dosage_form: string;
    manufacturer: string;
  }>;
  matched_cards: BrandCard[];
  suggested_question: string;
}
