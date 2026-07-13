export type DuplicateStatus =
  | "new"
  | "exact_duplicate_in_batch"
  | "exact_duplicate_existing"
  | "possible_duplicate_existing"
  | "possible_duplicate_same_title_in_batch"
  | "possible_duplicate_same_slot_in_batch"
  | "same_content_existing_elsewhere";

export type ImportAction = "import" | "skip_new" | "replace_existing" | "keep_both";

export type Asset = {
  asset_id: string;
  session_id?: string;
  filename: string;
  relative_path: string;
  logical_path?: string | null;
  extension: string;
  supported: boolean;
  detected_course: string | null;
  detected_week: number | null;
  detected_type: string;
  confidence: number;
  selected_by_default: boolean;
  status: string;
  size_bytes: number;
  file_hash?: string;
  blob_path?: string;
  stored_path?: string;
  is_new_blob?: boolean;
  slot_key?: string;
  material_key?: string;
  duplicate_status?: DuplicateStatus;
  duplicate_reason?: string | null;
  duplicate_of_asset_id?: string | null;
  available_actions?: ImportAction[];
  default_action?: ImportAction;
  chosen_action?: ImportAction;
};

export type SkippedAsset = {
  filename: string;
  relative_path: string;
  status: "skipped";
  reason: string;
};

export type PreviewResponse = {
  ok: boolean;
  session_id: string;
  asset_count: number;
  skipped_count?: number;
  assets: Asset[];
  skipped_assets?: SkippedAsset[];
};

export type ConfirmResponse = {
  ok: boolean;
  session_id: string;
  unit_id: string;
  summary: {
    imported: number;
    skipped: number;
    replaced: number;
    kept_both: number;
  };
  results: Array<unknown>;
};

export type Unit = {
  unit_id: string;
  title: string;
  course_code: string | null;
  status: string;
  created_at?: string | null;
};

export type CourseMaterial = {
  material_id: string;
  week_number: number | null;
  material_type: string;
  original_filename: string;
  logical_path: string;
  file_hash: string;
  blob_path: string;
  status: string;
  version: number;
  created_at?: string | null;
  parse_status?: string | null;
  parse_error?: string | null;
  parsed_at?: string | null;
  latest_quality_score?: number | null;
  latest_quality_decision?: string | null;
  latest_quality_risk_level?: string | null;
  latest_parse_run_id?: string | null;
  latest_successful_parse_run_id?: string | null;
  latest_quality_report_id?: string | null;
  latest_quality_risk_pages?: RiskPage[] | null;
  flagged_page_count?: number | null;
  needs_review?: boolean | null;
  is_parsed?: boolean | null;
  is_processing?: boolean | null;
};

export type UnitsResponse = {
  ok: boolean;
  units: Unit[];
};

export type UnitDetailResponse = {
  ok: boolean;
  unit: Unit;
  materials: CourseMaterial[];
};

export type UnitWorkspaceResponse = {
  ok: boolean;
  unit: Unit;
  summary: {
    materials: number;
    parsed: number;
    not_parsed: number;
    needs_review: number;
  };
  materials: CourseMaterial[];
};

export type ParsePreviewBlock = {
  block_type?: string | null;
  text?: string | null;
};

export type ParseMaterialResponse = {
  ok: boolean;
  material_id: string;
  parse_run_id: string;
  parse_status: string;
  extractor: string;
  schema_version?: number | null;
  normalizer_version?: string | null;
  page_count?: number | null;
  block_count?: number | null;
  raw_artifact_path?: string | null;
  raw_artifact_sha256?: string | null;
  preview?: ParsePreviewBlock[];
};

export type ParseRun = {
  parse_run_id: string;
  material_id?: string;
  source_parse_run_id?: string | null;
  extractor: string;
  extractor_version?: string | null;
  status: string;
  schema_version?: number | null;
  normalizer_version?: string | null;
  page_count?: number | null;
  block_count?: number | null;
  raw_artifact_available?: boolean;
  raw_artifact_sha256?: string | null;
  raw_artifact_size_bytes?: number | null;
  markdown_artifact_available?: boolean;
  raw_artifact_path?: string | null;
  markdown_artifact_path?: string | null;
  normalized_json?: ParsedDocument | null;
  error?: string | null;
  created_at?: string | null;
};

export type ParseRunsResponse = {
  ok: boolean;
  material_id: string;
  parse_runs: ParseRun[];
};

export type ParseRunDetailResponse = {
  ok: boolean;
  parse_run: ParseRun;
};

export type MaterialResponse = {
  ok: boolean;
  material: CourseMaterial & {
    unit_id?: string;
    course_code?: string | null;
  };
};

export type RiskPage = {
  page?: number | null;
  page_number?: number | null;
  risk_type?: string | null;
  severity?: string | null;
  reason?: string | null;
};

export type QualityReport = {
  ok?: boolean;
  quality_report_id: string;
  parse_run_id: string;
  material_id: string;
  overall_score?: number | null;
  decision?: string | null;
  risk_level?: string | null;
  scores?: Record<string, unknown> | null;
  risk_reasons?: unknown[] | null;
  risk_pages?: RiskPage[] | null;
  metrics?: Record<string, unknown> | null;
  created_at?: string | null;
};

export type QualityReportResponse = {
  ok: boolean;
  quality_report: QualityReport;
};

export type BlockProvenance = {
  page_number?: number | null;
  bbox?: number[] | null;
  coord_origin?: string | null;
  source_ref?: string | null;
};

export type TableCell = {
  text?: string | null;
  bbox?: number[] | null;
  coord_origin?: string | null;
  row_section?: boolean | null;
  fillable?: boolean | null;
  row_start?: number | null;
  row_end?: number | null;
  col_start?: number | null;
  col_end?: number | null;
  row_span?: number | null;
  col_span?: number | null;
  is_row_header?: boolean | null;
  is_column_header?: boolean | null;
  raw?: Record<string, unknown> | null;
};

export type TableContent = {
  num_rows?: number | null;
  num_cols?: number | null;
  cells?: TableCell[];
  grid?: unknown[] | null;
  markdown?: string | null;
};

export type ImageContent = {
  artifact_id?: string | null;
  caption?: string | null;
  caption_refs?: string[];
  annotations?: unknown[];
};

export type DocumentBlock = {
  block_id?: string;
  page_number?: number;
  block_type?: string | null;
  document_order?: number | null;
  page_order?: number | null;
  parent_ref?: string | null;
  hierarchy_depth?: number | null;
  content_layer?: string | null;
  order_source?: string | null;
  text?: string | null;
  table?: TableContent | null;
  image?: ImageContent | null;
  provenance?: BlockProvenance | null;
  bbox?: number[] | null;
  confidence?: number | null;
  raw?: Record<string, unknown> | null;
};

export type DocumentPage = {
  page_number: number;
  text_length?: number | null;
  page_width?: number | null;
  page_height?: number | null;
  blocks?: DocumentBlock[];
  image_count?: number | null;
  table_like_block_count?: number | null;
  table_count?: number | null;
  raw?: Record<string, unknown> | null;
};

export type ParsedDocument = {
  schema_version?: number | null;
  normalizer_version?: string | null;
  material_id?: string;
  extractor?: string;
  page_count?: number | null;
  block_count?: number | null;
  pages?: DocumentPage[];
  raw?: Record<string, unknown> | null;
};

export type FolderFile = File & {
  webkitRelativePath?: string;
};
