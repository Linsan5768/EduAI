import {
  useEffect,
  useMemo,
  useRef,
  useState,
  type CSSProperties,
  type ChangeEvent,
  type ReactNode,
  type RefObject,
} from "react";
import { createPortal } from "react-dom";
import {
  BrowserRouter,
  Link,
  Navigate,
  Route,
  Routes,
  useNavigate,
  useParams,
} from "react-router-dom";
import { confirmLocalImport, previewLocalImport } from "./api/localImport";
import { getMaterial, parseMaterial } from "./api/materials";
import { getParseRun, getQualityReport, listParseRuns, qualityCheck } from "./api/parseRuns";
import { getUnitWorkspace, listUnits } from "./api/units";
import type {
  Asset,
  CourseMaterial,
  DocumentBlock,
  DocumentPage,
  DuplicateStatus,
  FolderFile,
  ImportAction,
  ParseRun,
  ParsedDocument,
  PreviewResponse,
  QualityReport,
  UnitWorkspaceResponse,
  RiskPage,
  TableCell,
  Unit,
} from "./types";

type MaterialWorkflowState = {
  loading?: string;
  error?: string | null;
  parseRunId?: string;
  parseStatus?: string;
  quality?: QualityReport;
};

type ParseRunsState = {
  loading: boolean;
  error?: string | null;
  runs: ParseRun[];
};

type ParseResultState = {
  loading: boolean;
  error?: string | null;
  run?: ParseRun;
  selectedPage: number;
};

type WorkspaceFilter = "all" | "not_parsed" | "needs_review" | "parsed";
type ImportPreviewFilter = "all" | "selected" | "duplicates" | "skipped";
type PresentationTone = "success" | "warning" | "danger" | "neutral" | "working";

type StatusPresentation = {
  label: string;
  tone: PresentationTone;
};

type QualityIssueSummary = {
  flaggedPageCount: number;
  issueGroups: Array<{
    issueType: string;
    label: string;
    count: number;
  }>;
};

function formatDate(value?: string | null) {
  if (!value) return "-";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString();
}

function formatQualityScore(score?: number | null) {
  if (typeof score !== "number" || Number.isNaN(score)) return "Quality —";
  const normalized = score <= 1 ? score * 100 : score;
  return `${normalized.toFixed(1)} Quality`;
}

function truncateText(value?: string | null, length = 260) {
  if (!value) return "";
  if (value.length <= length) return value;
  return `${value.substring(0, length).trim()}...`;
}

function humanizeToken(value?: string | null) {
  if (!value) return "-";
  return value
    .replace(/[_-]+/g, " ")
    .replace(/\s+/g, " ")
    .trim()
    .replace(/\b\w/g, (letter) => letter.toUpperCase());
}

function pluralize(count: number, singular: string, plural = `${singular}s`) {
  return `${count} ${count === 1 ? singular : plural}`;
}

function getParseStatusPresentation(status?: string | null): StatusPresentation {
  const value = (status || "not_parsed").toLowerCase();

  if (value === "not_parsed") return { label: "Not parsed", tone: "neutral" };
  if (value === "parsing" || value === "processing") return { label: "Processing", tone: "working" };
  if (value === "failed" || value.includes("fail") || value.includes("error")) {
    return { label: "Parse failed", tone: "danger" };
  }
  if (value === "parsed") return { label: "Parsed", tone: "success" };
  if (value === "extracted") return { label: "Extracted", tone: "success" };
  if (value.includes("extract") || value.includes("complete")) return { label: "Extracted", tone: "success" };

  return { label: "Not parsed", tone: "neutral" };
}

function getQualityDecisionPresentation(decision?: string | null): StatusPresentation {
  const value = (decision || "").toLowerCase();

  if (value === "usable" || value === "trusted" || value === "ready") {
    return { label: "Ready", tone: "success" };
  }
  if (value === "usable_with_review") {
    return { label: "Review recommended", tone: "warning" };
  }
  if (value === "review_required" || value === "needs_repair") {
    return { label: "Needs review", tone: "warning" };
  }
  if (value === "failed") return { label: "Processing failed", tone: "danger" };

  return { label: "Quality unavailable", tone: "neutral" };
}

function getRiskPresentation(riskLevel?: string | null, flaggedPageCount?: number): StatusPresentation {
  const value = (riskLevel || "").toLowerCase();
  const pageText =
    typeof flaggedPageCount === "number" && flaggedPageCount > 0
      ? ` · ${pluralize(flaggedPageCount, "page")}`
      : "";

  if (value === "low") return { label: `Low risk${pageText}`, tone: "success" };
  if (value === "medium") return { label: `Medium risk${pageText}`, tone: "warning" };
  if (value === "high") return { label: `High risk${pageText}`, tone: "warning" };
  if (value === "critical") return { label: `Critical risk${pageText}`, tone: "danger" };
  return { label: "Risk unknown", tone: "neutral" };
}

function getToneClass(tone: PresentationTone) {
  switch (tone) {
    case "success":
      return "studio-status-success";
    case "warning":
      return "studio-status-review";
    case "danger":
      return "studio-status-error";
    case "working":
      return "studio-status-working";
    default:
      return "studio-status-neutral";
  }
}

function getIssueTypeLabel(issueType?: string | null) {
  switch (issueType) {
    case "image_ocr":
      return "OCR issue";
    case "table_review_candidate":
      return "Table structure issue";
    case "text_density":
      return "Text extraction issue";
    case "heading_quality":
      return "Heading issue";
    case "block_coverage":
      return "Content coverage issue";
    default:
      return humanizeToken(issueType || "issue").toLowerCase().replace(/^\w/, (letter) => letter.toUpperCase());
  }
}

function getRiskPageIssueType(risk: RiskPage) {
  return (
    (risk as RiskPage & { issue_type?: string | null }).issue_type ||
    risk.risk_type ||
    "issue"
  );
}

function getRiskPageNumber(risk: RiskPage) {
  return risk.page ?? risk.page_number ?? null;
}

function aggregateQualityIssues(riskPages?: RiskPage[] | null): QualityIssueSummary {
  const risks = riskPages || [];
  const pageNumbers = new Set<number | string>();
  const groups = new Map<string, number>();

  risks.forEach((risk) => {
    const pageNumber = getRiskPageNumber(risk);
    if (pageNumber !== null && pageNumber !== undefined) pageNumbers.add(pageNumber);

    const issueType = getRiskPageIssueType(risk);
    groups.set(issueType, (groups.get(issueType) || 0) + 1);
  });

  return {
    flaggedPageCount: pageNumbers.size,
    issueGroups: Array.from(groups.entries()).map(([issueType, count]) => ({
      issueType,
      label: getIssueTypeLabel(issueType),
      count,
    })),
  };
}

function getDisplayTitle(filename?: string | null) {
  if (!filename) return "Untitled material";
  return filename.replace(/\.[^.]+$/, "").replace(/[_-]+/g, " ").replace(/\s+/g, " ").trim();
}

function inferUnitIdFromFiles(files: FolderFile[]) {
  const firstPath = files[0]?.webkitRelativePath || files[0]?.name || "";
  const firstFolder = firstPath.split("/")[0];
  return firstFolder || "default_unit";
}

function getDuplicateLabel(status?: DuplicateStatus) {
  switch (status) {
    case "new":
      return "New";
    case "exact_duplicate_existing":
      return "Already exists";
    case "possible_duplicate_existing":
      return "Slot conflict";
    case "possible_duplicate_same_title_in_batch":
      return "Similar title";
    case "possible_duplicate_same_slot_in_batch":
      return "Same week/type";
    case "exact_duplicate_in_batch":
      return "Duplicate in upload";
    case "same_content_existing_elsewhere":
      return "Same content elsewhere";
    default:
      return "-";
  }
}

function getDuplicateStatusClass(status?: DuplicateStatus) {
  switch (status) {
    case "new":
      return "status-pill status-new";
    case "exact_duplicate_existing":
      return "status-pill status-existing";
    case "possible_duplicate_existing":
    case "possible_duplicate_same_slot_in_batch":
    case "possible_duplicate_same_title_in_batch":
      return "status-pill status-conflict";
    case "same_content_existing_elsewhere":
      return "status-pill status-same-content";
    case "exact_duplicate_in_batch":
      return "status-pill status-batch-duplicate";
    default:
      return "status-pill status-muted";
  }
}

function getActionLabel(action: ImportAction) {
  switch (action) {
    case "import":
      return "Import";
    case "skip_new":
      return "Skip";
    case "replace_existing":
      return "Replace old";
    case "keep_both":
      return "Keep both";
    default:
      return action;
  }
}

function getAvailableActions(asset: Asset): ImportAction[] {
  if (asset.available_actions && asset.available_actions.length > 0) return asset.available_actions;

  switch (asset.duplicate_status) {
    case "new":
      return ["import"];
    case "exact_duplicate_existing":
      return ["skip_new", "replace_existing", "keep_both"];
    case "possible_duplicate_existing":
    case "possible_duplicate_same_title_in_batch":
    case "possible_duplicate_same_slot_in_batch":
      return ["skip_new", "replace_existing", "keep_both"];
    case "same_content_existing_elsewhere":
      return ["import", "skip_new", "keep_both"];
    case "exact_duplicate_in_batch":
      return ["skip_new", "keep_both"];
    default:
      return ["skip_new"];
  }
}

function getDefaultAction(asset: Asset): ImportAction {
  if (asset.default_action) return asset.default_action;
  if (asset.duplicate_status === "new") return "import";
  if (asset.duplicate_status === "same_content_existing_elsewhere") return "import";
  return "skip_new";
}

function isActionSelected(action: ImportAction) {
  return action === "import" || action === "replace_existing" || action === "keep_both";
}

function getParseStatusClass(status?: string | null) {
  return `status-pill ${getToneClass(getParseStatusPresentation(status).tone)}`;
}

function getPrimaryMaterialAction(material: CourseMaterial, workflow?: MaterialWorkflowState) {
  if (workflow?.loading) return workflow.loading;
  const parseStatus = (workflow?.parseStatus || material.parse_status || "not_parsed").toLowerCase();
  const decision = (workflow?.quality?.decision || material.latest_quality_decision || "").toLowerCase();

  if (material.is_processing) return "Processing...";
  if (parseStatus.includes("fail")) return "Retry";
  if (parseStatus === "parsing" || parseStatus === "processing") return "Processing...";
  if (decision === "usable" || decision === "trusted" || decision === "ready") return "View";
  if (decision === "usable_with_review" || decision === "review_required" || decision === "needs_repair") return "Review";
  if (decision === "failed") return "Retry";
  if (material.latest_successful_parse_run_id || parseStatus.includes("extract") || parseStatus.includes("parsed")) return "View";
  return "Parse & Check";
}

function isMaterialParsed(material: CourseMaterial, workflow?: MaterialWorkflowState) {
  if (typeof material.is_parsed === "boolean" && !workflow?.parseStatus) return material.is_parsed;
  const status = (workflow?.parseStatus || material.parse_status || "").toLowerCase();
  return status.includes("extract") || status.includes("parsed") || status.includes("complete");
}

function materialNeedsReview(material: CourseMaterial, workflow?: MaterialWorkflowState) {
  if (typeof material.needs_review === "boolean" && !workflow?.quality) return material.needs_review;
  const decision = (workflow?.quality?.decision || material.latest_quality_decision || "").toLowerCase();
  const risk = (workflow?.quality?.risk_level || material.latest_quality_risk_level || "").toLowerCase();
  return (
    decision.includes("review") ||
    decision.includes("repair") ||
    risk.includes("medium") ||
    risk.includes("high") ||
    risk.includes("critical")
  );
}

function getPages(document?: ParsedDocument | null) {
  return Array.isArray(document?.pages) ? document.pages : [];
}

function getPageTextLength(page: DocumentPage) {
  if (typeof page.text_length === "number") return page.text_length;
  return (page.blocks || []).reduce((total, block) => total + (block.text?.length || 0), 0);
}

function shortenId(value?: string | null) {
  if (!value) return "";
  return value.length > 12
    ? `${value.substring(0, 8)}...${value.substring(value.length - 4)}`
    : value;
}

function formatBbox(values?: number[] | null) {
  if (!values || values.length === 0) return null;
  return values.map((value) => value.toFixed(1)).join(", ");
}

function getBlockBbox(block: DocumentBlock) {
  return block.provenance?.bbox || block.bbox || null;
}

function getBlockSearchText(block: DocumentBlock) {
  const tableCellText = block.table?.cells?.map((cell) => cell.text || "").join(" ") || "";
  const imageRefs = block.image?.caption_refs?.join(" ") || "";

  return [
    block.block_type,
    block.text,
    tableCellText,
    block.image?.caption,
    imageRefs,
    block.content_layer,
    block.provenance?.source_ref,
  ]
    .filter(Boolean)
    .join(" ")
    .toLowerCase();
}

function isNonEmptyString(value: string | null | undefined): value is string {
  return typeof value === "string" && value.length > 0;
}

function blockMatchesSearch(block: DocumentBlock, rawQuery: string) {
  const query = rawQuery.trim();
  if (!query) return true;

  if (query.startsWith("#/")) {
    const canonicalRefs = [
      block.provenance?.source_ref,
      block.parent_ref,
      ...(block.image?.caption_refs || []),
    ].filter(isNonEmptyString);

    return canonicalRefs.some((ref) => ref === query);
  }

  return getBlockSearchText(block).includes(query.toLowerCase());
}

function getCanonicalTableDimensions(cells: TableCell[], numRows?: number | null, numCols?: number | null) {
  const inferredRows = cells.reduce((max, cell) => {
    const start = cell.row_start ?? 0;
    const span = cell.row_span ?? Math.max(1, (cell.row_end ?? start) - start + 1);
    return Math.max(max, start + span);
  }, 0);
  const inferredCols = cells.reduce((max, cell) => {
    const start = cell.col_start ?? 0;
    const span = cell.col_span ?? Math.max(1, (cell.col_end ?? start) - start + 1);
    return Math.max(max, start + span);
  }, 0);

  return {
    rows: numRows || inferredRows,
    cols: numCols || inferredCols,
  };
}

function groupTableCellsByRow(cells: TableCell[]) {
  const rows = new Map<number, TableCell[]>();

  cells.forEach((cell) => {
    const row = cell.row_start ?? 0;
    rows.set(row, [...(rows.get(row) || []), cell]);
  });

  return Array.from(rows.entries())
    .sort(([left], [right]) => left - right)
    .map(([, rowCells]) =>
      [...rowCells].sort((left, right) => (left.col_start ?? 0) - (right.col_start ?? 0)),
    );
}

function CanonicalTable({ table }: { table: DocumentBlock["table"] }) {
  const cells = table?.cells || [];
  const dimensions = getCanonicalTableDimensions(cells, table?.num_rows, table?.num_cols);
  const rows = groupTableCellsByRow(cells);

  if (cells.length === 0) {
    return <p className="muted-text">No canonical table cells.</p>;
  }

  return (
    <div className="canonical-table-block">
      <div className="canonical-table-summary">
        <span>{dimensions.rows} rows</span>
        <span>{dimensions.cols} columns</span>
        <span>{cells.length} canonical cells</span>
      </div>
      <div className="canonical-table-scroll">
        <table className="canonical-table">
          <tbody>
            {rows.map((rowCells, rowIndex) => (
              <tr key={`row-${rowIndex}`}>
                {rowCells.map((cell, cellIndex) => {
                  const CellTag =
                    cell.is_column_header || cell.is_row_header || cell.row_section ? "th" : "td";
                  const rowStart = cell.row_start ?? 0;
                  const colStart = cell.col_start ?? 0;
                  const rowSpan =
                    cell.row_span ?? Math.max(1, (cell.row_end ?? rowStart) - rowStart + 1);
                  const colSpan =
                    cell.col_span ?? Math.max(1, (cell.col_end ?? colStart) - colStart + 1);

                  return (
                    <CellTag
                      key={`${rowStart}-${colStart}-${cellIndex}`}
                      rowSpan={rowSpan > 1 ? rowSpan : undefined}
                      colSpan={colSpan > 1 ? colSpan : undefined}
                    >
                      {cell.text ? cell.text : <span className="muted-text">No text</span>}
                    </CellTag>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function CanonicalBlockCard({
  block,
  contextPageBlocks,
  pageNumber,
  index,
}: {
  block: DocumentBlock;
  contextPageBlocks: DocumentBlock[];
  pageNumber: number;
  index: number;
}) {
  const bbox = getBlockBbox(block);
  const bboxText = formatBbox(bbox);
  const coordOrigin = block.provenance?.coord_origin;
  const sourceRef = block.provenance?.source_ref;
  const hierarchyDepth = block.hierarchy_depth ?? 0;
  const visualDepth = Math.max(0, Math.min(hierarchyDepth, 4));
  const isTableBlock = Boolean(block.table?.cells?.length) || /table/i.test(block.block_type || "");
  const isImageBlock = Boolean(block.image) || /image|picture/i.test(block.block_type || "");
  const nestedChildren = sourceRef
    ? contextPageBlocks.filter((candidate) => candidate.parent_ref === sourceRef)
    : [];
  const cardStyle =
    visualDepth > 0
      ? ({ "--block-depth": visualDepth } as CSSProperties)
      : undefined;

  return (
    <article
      className={visualDepth > 0 ? "block-card nested-block-card" : "block-card"}
      style={cardStyle}
    >
      <div className="block-card-header">
        <div className="block-card-pills">
          <span className="status-pill status-muted">{humanizeToken(block.block_type)}</span>
          {block.content_layer && (
            <span className="status-pill neutral-soft">{humanizeToken(block.content_layer)}</span>
          )}
          {hierarchyDepth > 0 && (
            <span className="status-pill neutral-soft">Depth {hierarchyDepth}</span>
          )}
        </div>
        {bboxText && <small>BBox {bboxText}</small>}
      </div>

      {(block.document_order != null ||
        block.page_order != null ||
        coordOrigin ||
        sourceRef) && (
        <div className="block-metadata-row">
          {block.document_order != null && <span>Document order {block.document_order}</span>}
          {block.page_order != null && <span>Page order {block.page_order}</span>}
          {coordOrigin && <span>Origin {coordOrigin}</span>}
          {sourceRef && (
            <span>
              Source <code>{sourceRef}</code>
            </span>
          )}
        </div>
      )}

      <div className="block-content">
        {isTableBlock ? (
          <CanonicalTable table={block.table} />
        ) : isImageBlock ? (
          <div className="canonical-image-block">
            <div className="canonical-image-placeholder">
              <strong>Image semantic block</strong>
              <span>Raster artifact is not persisted in Canonical v2.</span>
            </div>
            {block.image?.caption && <p className="image-caption">{block.image.caption}</p>}
            <div className="block-metadata-row">
              <span>{block.image?.annotations?.length ?? 0} annotations</span>
              <span>{nestedChildren.length} nested children</span>
            </div>
          </div>
        ) : block.text ? (
          <p>{block.text}</p>
        ) : (
          <p className="muted-text">No text</p>
        )}
      </div>

      {nestedChildren.length > 0 && (
        <div className="nested-child-summary">
          Direct nested children:{" "}
          {nestedChildren.map((child, childIndex) => (
            <span key={child.block_id || `${pageNumber}-${index}-child-${childIndex}`}>
              {humanizeToken(child.block_type)}
            </span>
          ))}
        </div>
      )}
    </article>
  );
}

function AppLayout({ children }: { children: ReactNode }) {
  return (
    <main className="app-shell studio-shell">
      <nav className="top-nav">
        <Link to="/units" className="brand-link">
          EduMap Studio
        </Link>
        <div className="nav-links">
          <Link to="/units">Dashboard</Link>
          <Link to="/local-import">Local Import</Link>
        </div>
      </nav>
      {children}
    </main>
  );
}

function PortalMoreMenu({
  open,
  triggerRef,
  onClose,
  children,
}: {
  open: boolean;
  triggerRef: RefObject<HTMLButtonElement | null>;
  onClose: () => void;
  children: ReactNode;
}) {
  const [position, setPosition] = useState({ top: 0, left: 0 });

  useEffect(() => {
    if (!open) return;

    function updatePosition() {
      const trigger = triggerRef.current;
      if (!trigger) return;

      const rect = trigger.getBoundingClientRect();
      const menuWidth = 210;
      const menuHeight = 150;
      const margin = 8;
      const opensAbove = rect.bottom + menuHeight + margin > window.innerHeight;

      setPosition({
        top: opensAbove
          ? Math.max(margin, rect.top - menuHeight - margin)
          : Math.min(window.innerHeight - margin, rect.bottom + margin),
        left: Math.min(
          window.innerWidth - menuWidth - margin,
          Math.max(margin, rect.right - menuWidth),
        ),
      });
    }

    function handlePointerDown(event: MouseEvent) {
      const target = event.target as Node;
      if (triggerRef.current?.contains(target)) return;
      if ((target as HTMLElement).closest(".portal-more-menu")) return;
      onClose();
    }

    function handleKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") onClose();
    }

    updatePosition();
    document.addEventListener("mousedown", handlePointerDown);
    document.addEventListener("keydown", handleKeyDown);
    window.addEventListener("resize", updatePosition);
    window.addEventListener("scroll", updatePosition, true);

    return () => {
      document.removeEventListener("mousedown", handlePointerDown);
      document.removeEventListener("keydown", handleKeyDown);
      window.removeEventListener("resize", updatePosition);
      window.removeEventListener("scroll", updatePosition, true);
    };
  }, [open, triggerRef, onClose]);

  if (!open) return null;

  return createPortal(
    <div
      className="more-menu portal-more-menu"
      style={{ top: position.top, left: position.left }}
      onClick={(event) => event.stopPropagation()}
    >
      {children}
    </div>,
    document.body,
  );
}

function QualityReviewSummary({
  report,
  onReviewFlaggedPages,
}: {
  report: QualityReport;
  onReviewFlaggedPages: () => void;
}) {
  const issueSummary = aggregateQualityIssues(report.risk_pages);
  const decisionPresentation = getQualityDecisionPresentation(report.decision);
  const riskPresentation = getRiskPresentation(report.risk_level, issueSummary.flaggedPageCount);
  const flaggedPageLabel =
    issueSummary.flaggedPageCount === 1
      ? "1 page needs attention"
      : `${issueSummary.flaggedPageCount} pages need attention`;

  return (
    <section className="quality-review-card">
      <div className="quality-review-header">
        <div>
          <p className="eyebrow">Quality review</p>
          <h3>{formatQualityScore(report.overall_score)}</h3>
        </div>
        <span className={`status-pill ${getToneClass(riskPresentation.tone)}`}>
          {riskPresentation.label}
        </span>
      </div>

      <div className="quality-review-body">
        <strong className={getToneClass(decisionPresentation.tone)}>
          {decisionPresentation.label}
        </strong>
        <p>
          {issueSummary.flaggedPageCount > 0
            ? flaggedPageLabel
            : "No page-level risks detected."}
        </p>

        {issueSummary.issueGroups.length > 0 && (
          <div className="issue-summary-list">
            {issueSummary.issueGroups.map((group) => (
              <span key={group.issueType}>
                {pluralize(group.count, group.label)}
              </span>
            ))}
          </div>
        )}
      </div>

      {issueSummary.flaggedPageCount > 0 && (
        <button type="button" className="secondary-button compact-button" onClick={onReviewFlaggedPages}>
          Review {pluralize(issueSummary.flaggedPageCount, "flagged page")}
        </button>
      )}
    </section>
  );
}

function ParseResultPanel({
  state,
  contextRun,
  onSelectPage,
}: {
  state: ParseResultState;
  contextRun?: ParseRun;
  onSelectPage: (pageNumber: number) => void;
}) {
  if (state.loading) return <div className="status compact-status">Loading parse result...</div>;
  if (state.error) return <div className="error compact-status">{state.error}</div>;
  if (!state.run) return null;

  const pages = getPages(state.run.normalized_json);
  const contextPages = getPages(contextRun?.normalized_json ?? state.run.normalized_json);
  const firstPage = pages[0]?.page_number ?? 1;
  const selectedPage =
    pages.find((page) => page.page_number === state.selectedPage) || pages[0] || null;
  const selectedPageNumber = selectedPage?.page_number ?? firstPage;
  const contextSelectedPage =
    contextPages.find((page) => page.page_number === selectedPageNumber) || null;
  const blocks = selectedPage?.blocks || [];
  const contextPageBlocks = contextSelectedPage?.blocks || selectedPage?.blocks || [];
  const schemaVersion = state.run.schema_version ?? state.run.normalized_json?.schema_version;
  const normalizerVersion = state.run.normalizer_version ?? state.run.normalized_json?.normalizer_version;

  return (
    <section className="panel parse-result-panel">
      <div className="panel-header">
        <div>
          <p className="eyebrow">Parse Result</p>
          <h3>{state.run.parse_run_id}</h3>
        </div>
        <span className="status-pill status-same-content">{state.run.status}</span>
      </div>

      <div className="metadata-grid">
        <div>
          <span>Extractor</span>
          <strong>{state.run.extractor || "-"}</strong>
        </div>
        <div>
          <span>Schema</span>
          <strong>{schemaVersion ? `v${schemaVersion}` : "-"}</strong>
        </div>
        <div>
          <span>Normalizer</span>
          <strong>{normalizerVersion || "-"}</strong>
        </div>
        <div>
          <span>Pages</span>
          <strong>{state.run.page_count ?? "-"}</strong>
        </div>
        <div>
          <span>Blocks</span>
          <strong>{state.run.block_count ?? "-"}</strong>
        </div>
        <div>
          <span>Raw Artifact</span>
          <strong>{state.run.raw_artifact_available ? "Available" : "Unavailable"}</strong>
        </div>
        <div>
          <span>Source Run</span>
          <strong>{state.run.source_parse_run_id ? shortenId(state.run.source_parse_run_id) : "Original extraction"}</strong>
        </div>
        <div>
          <span>Created</span>
          <strong>{formatDate(state.run.created_at)}</strong>
        </div>
      </div>

      {pages.length === 0 ? (
        <p className="muted-text">No normalized page data available.</p>
      ) : (
        <div className="parse-grid">
          <div>
            <h4>Pages</h4>
            <div className="page-list">
              {pages.map((page) => (
                <button
                  type="button"
                  className={page.page_number === selectedPageNumber ? "page-chip active" : "page-chip"}
                  key={page.page_number}
                  onClick={() => onSelectPage(page.page_number)}
                >
                  <strong>Page {page.page_number}</strong>
                  <span>{getPageTextLength(page)} chars</span>
                  <span>{page.image_count ?? 0} images</span>
                  <span>{page.table_count ?? page.table_like_block_count ?? 0} tables</span>
                  <span>{page.blocks?.length ?? 0} blocks</span>
                </button>
              ))}
            </div>
          </div>

          <div>
            <h4>Page {selectedPageNumber} Blocks</h4>
            <div className="block-list">
              {blocks.map((block: DocumentBlock, index) => (
                <CanonicalBlockCard
                  block={block}
                  contextPageBlocks={contextPageBlocks}
                  pageNumber={selectedPageNumber}
                  index={index}
                  key={block.block_id || `${selectedPageNumber}-${index}`}
                />
              ))}
              {blocks.length === 0 && <p className="muted-text">No blocks on this page.</p>}
            </div>
          </div>
        </div>
      )}
    </section>
  );
}

function ImportPreviewCard({
  asset,
  action,
  expanded,
  menuOpen,
  onToggleExpanded,
  onToggleMenu,
  onActionChange,
}: {
  asset: Asset;
  action: ImportAction;
  expanded: boolean;
  menuOpen: boolean;
  onToggleExpanded: () => void;
  onToggleMenu: () => void;
  onActionChange: (action: ImportAction) => void;
}) {
  const isDuplicate = Boolean(asset.duplicate_status && asset.duplicate_status !== "new");
  const selected = isActionSelected(action);

  return (
    <article className="material-card import-card">
      <div className="material-card-main" onClick={onToggleExpanded}>
        <div className="material-card-content">
          <div className="material-card-meta">
            <span className="week-badge">{asset.detected_week ? `W${asset.detected_week}` : "Week -"}</span>
            <span className="type-badge">{humanizeToken(asset.detected_type)}</span>
            <span className={getDuplicateStatusClass(asset.duplicate_status)}>
              {getDuplicateLabel(asset.duplicate_status)}
            </span>
          </div>

          <h3>{getDisplayTitle(asset.filename)}</h3>
          <p className="material-filename">{asset.filename}</p>

          <div className="material-status-row">
            <span className={selected ? "studio-pill success-soft" : "studio-pill neutral-soft"}>
              {selected ? getActionLabel(action) : "Skipped"}
            </span>
            <span className={asset.is_new_blob === false ? "studio-pill neutral-soft" : "studio-pill success-soft"}>
              {asset.is_new_blob === false ? "Storage reused" : "New storage"}
            </span>
            <span className="studio-pill neutral-soft">Confidence {asset.confidence.toFixed(2)}</span>
          </div>
        </div>

        <div className="material-card-side" onClick={(event) => event.stopPropagation()}>
          {isDuplicate ? (
            <select value={action} onChange={(event) => onActionChange(event.target.value as ImportAction)}>
              {getAvailableActions(asset).map((availableAction) => (
                <option key={availableAction} value={availableAction}>
                  {getActionLabel(availableAction)}
                </option>
              ))}
            </select>
          ) : (
            <span className="status-pill status-new">Import</span>
          )}

          <div className="more-menu-wrap">
            <button type="button" className="ghost-icon-button" onClick={onToggleMenu} aria-label="More actions">
              ...
            </button>
            {menuOpen && (
              <div className="more-menu">
                <button type="button" onClick={onToggleExpanded}>
                  {expanded ? "Hide details" : "Show details"}
                </button>
              </div>
            )}
          </div>
        </div>
      </div>

      {expanded && (
        <div className="material-details">
          <div>
            <span>Relative path</span>
            <strong>{asset.relative_path}</strong>
          </div>
          <div>
            <span>Extension</span>
            <strong>{asset.extension || "-"}</strong>
          </div>
          <div>
            <span>Storage</span>
            <strong>{asset.blob_path || asset.stored_path || "-"}</strong>
          </div>
          <div>
            <span>Reason</span>
            <strong>{asset.duplicate_reason || "No conflict detected."}</strong>
          </div>
        </div>
      )}
    </article>
  );
}

function LocalImportPage() {
  const navigate = useNavigate();
  const [preview, setPreview] = useState<PreviewResponse | null>(null);
  const [assetActions, setAssetActions] = useState<Record<string, ImportAction>>({});
  const [currentUnitId, setCurrentUnitId] = useState<string>("-");
  const [uploading, setUploading] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [showSkipped, setShowSkipped] = useState(false);
  const [previewFilter, setPreviewFilter] = useState<ImportPreviewFilter>("all");
  const [previewSearch, setPreviewSearch] = useState("");
  const [expandedAssetId, setExpandedAssetId] = useState<string | null>(null);
  const [openAssetMenuId, setOpenAssetMenuId] = useState<string | null>(null);

  const selectedCount = useMemo(() => {
    if (!preview) return 0;
    return preview.assets.filter((asset) => {
      const action = assetActions[asset.asset_id] || getDefaultAction(asset);
      return isActionSelected(action);
    }).length;
  }, [preview, assetActions]);

  const duplicateCount = useMemo(() => {
    return (
      preview?.assets.filter((asset) => asset.duplicate_status && asset.duplicate_status !== "new")
        .length ?? 0
    );
  }, [preview]);

  const filteredAssets = useMemo(() => {
    const assets = preview?.assets || [];
    const search = previewSearch.trim().toLowerCase();

    return assets.filter((asset) => {
      const action = assetActions[asset.asset_id] || getDefaultAction(asset);
      const duplicate = Boolean(asset.duplicate_status && asset.duplicate_status !== "new");
      const matchesSearch =
        !search ||
        asset.filename.toLowerCase().includes(search) ||
        asset.relative_path.toLowerCase().includes(search) ||
        asset.detected_type.toLowerCase().includes(search);

      if (!matchesSearch) return false;
      if (previewFilter === "selected") return isActionSelected(action);
      if (previewFilter === "duplicates") return duplicate;
      if (previewFilter === "skipped") return !isActionSelected(action);
      return true;
    });
  }, [preview, previewFilter, previewSearch, assetActions]);

  async function handleFolderSelect(event: ChangeEvent<HTMLInputElement>) {
    const files = Array.from(event.target.files || []) as FolderFile[];
    if (files.length === 0) return;

    const unitId = inferUnitIdFromFiles(files);
    const formData = new FormData();
    formData.append("unit_id", unitId);

    files.forEach((file) => {
      formData.append("files", file);
      formData.append("relative_paths", file.webkitRelativePath || file.name);
    });

    setUploading(true);
    setError(null);
    setPreview(null);
    setAssetActions({});
    setCurrentUnitId(unitId);
    setShowSkipped(false);
    setExpandedAssetId(null);
    setOpenAssetMenuId(null);

    try {
      setPreview(await previewLocalImport(formData));
    } catch (caughtError) {
      setError(caughtError instanceof Error ? caughtError.message : "Upload failed");
    } finally {
      setUploading(false);
      event.target.value = "";
    }
  }

  async function handleConfirmPreview() {
    if (!preview) return;

    setConfirming(true);
    setError(null);

    try {
      const data = await confirmLocalImport(
        preview.session_id,
        preview.assets.map((asset) => ({
          asset_id: asset.asset_id,
          action: assetActions[asset.asset_id] || getDefaultAction(asset),
        })),
      );
      navigate(`/units/${data.unit_id}`);
    } catch (caughtError) {
      setError(caughtError instanceof Error ? caughtError.message : "Confirm failed");
    } finally {
      setConfirming(false);
    }
  }

  const busy = uploading || confirming;

  return (
    <AppLayout>
      <section className="workspace-header">
        <div>
          <p className="eyebrow">Local Import</p>
          <h1>Import Course Folder</h1>
          <p className="workspace-subtitle">
            Preview materials, resolve conflicts, then stage a clean unit workspace.
          </p>
        </div>
        <label className="folder-picker">
          <input
            type="file"
            multiple
            // @ts-expect-error webkitdirectory is required for folder selection.
            webkitdirectory="true"
            onChange={handleFolderSelect}
            disabled={busy}
          />
          Choose Folder
        </label>
      </section>

      <section className="workspace-summary" aria-live="polite">
        <span>{currentUnitId}</span>
        <span>{preview?.asset_count ?? 0} Files</span>
        <span>{selectedCount} Selected</span>
        <span>{duplicateCount} Duplicates</span>
        <span>{preview?.skipped_count ?? 0} Skipped</span>
      </section>

      {uploading && <div className="status">Uploading folder and checking materials...</div>}
      {confirming && <div className="status">Importing selected files...</div>}
      {error && <div className="error">{error}</div>}

      {preview && (
        <section className="studio-toolbar">
          <div className="segmented-control">
            {[
              ["all", "All"],
              ["selected", "Selected"],
              ["duplicates", "Duplicates"],
              ["skipped", "Skipped"],
            ].map(([value, label]) => (
              <button
                key={value}
                type="button"
                className={previewFilter === value ? "active" : ""}
                onClick={() => setPreviewFilter(value as ImportPreviewFilter)}
              >
                {label}
              </button>
            ))}
          </div>
          <input
            className="studio-search"
            value={previewSearch}
            onChange={(event) => setPreviewSearch(event.target.value)}
            placeholder="Search files, paths, or types"
          />
          <button
            type="button"
            className="primary-action-button"
            onClick={handleConfirmPreview}
            disabled={selectedCount === 0 || busy}
          >
            {selectedCount === 0
              ? "No files selected"
              : `Import ${selectedCount} file${selectedCount === 1 ? "" : "s"}`}
          </button>
        </section>
      )}

      <section className="material-list">
        {filteredAssets.map((asset) => (
          <ImportPreviewCard
            key={asset.asset_id}
            asset={asset}
            action={assetActions[asset.asset_id] || getDefaultAction(asset)}
            expanded={expandedAssetId === asset.asset_id}
            menuOpen={openAssetMenuId === asset.asset_id}
            onToggleExpanded={() =>
              setExpandedAssetId((current) => (current === asset.asset_id ? null : asset.asset_id))
            }
            onToggleMenu={() =>
              setOpenAssetMenuId((current) => (current === asset.asset_id ? null : asset.asset_id))
            }
            onActionChange={(action) =>
              setAssetActions((previous) => ({
                ...previous,
                [asset.asset_id]: action,
              }))
            }
          />
        ))}

        {!preview && !uploading && (
          <section className="empty-panel">
            <p>Choose a course folder to preview detected materials.</p>
          </section>
        )}

        {preview && filteredAssets.length === 0 && (
          <section className="empty-panel">
            <p>No files match this filter.</p>
          </section>
        )}
      </section>

      {preview?.skipped_assets && preview.skipped_assets.length > 0 && (
        <section className="skipped-section">
          <button
            type="button"
            className="secondary-button"
            onClick={() => setShowSkipped((value) => !value)}
          >
            {showSkipped ? "Hide" : "Show"} skipped files ({preview.skipped_assets.length})
          </button>

          {showSkipped && (
            <div className="table-wrap compact-table">
              <table>
                <thead>
                  <tr>
                    <th>File</th>
                    <th>Reason</th>
                  </tr>
                </thead>
                <tbody>
                  {preview.skipped_assets.map((asset) => (
                    <tr key={asset.relative_path}>
                      <td>{asset.filename}</td>
                      <td>{asset.reason}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}
    </AppLayout>
  );
}

function DashboardPage() {
  const [units, setUnits] = useState<Unit[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;

    async function loadUnits() {
      setLoading(true);
      setError(null);

      try {
        const data = await listUnits();
        if (active) setUnits(data.units);
      } catch (caughtError) {
        if (active) setError(caughtError instanceof Error ? caughtError.message : "Failed to load units");
      } finally {
        if (active) setLoading(false);
      }
    }

    loadUnits();
    return () => {
      active = false;
    };
  }, []);

  return (
    <AppLayout>
      <section className="studio-hero">
        <div>
          <p className="eyebrow">Teacher Studio</p>
          <h1>EduMap Studio</h1>
          <p>AI-native course material structuring workspace</p>
        </div>
        <Link className="primary-link" to="/local-import">
          Import Course Folder
        </Link>
      </section>

      {loading && <div className="status">Loading units...</div>}
      {error && <div className="error">{error}</div>}

      {!loading && !error && units.length === 0 && (
        <section className="empty-panel">
          <p>No units yet.</p>
          <Link className="primary-link" to="/local-import">
            Import Course Folder
          </Link>
        </section>
      )}

      <section className="unit-grid">
        {units.map((unit) => (
          <Link className="unit-card studio-card" to={`/units/${unit.unit_id}`} key={unit.unit_id}>
            <h2>{unit.title}</h2>
            <dl>
              <div>
                <dt>Course</dt>
                <dd>{unit.course_code || "-"}</dd>
              </div>
              <div>
                <dt>Unit ID</dt>
                <dd>{unit.unit_id}</dd>
              </div>
              <div>
                <dt>Created</dt>
                <dd>{formatDate(unit.created_at)}</dd>
              </div>
            </dl>
          </Link>
        ))}
      </section>
    </AppLayout>
  );
}

function MaterialStatusPills({
  material,
  workflow,
}: {
  material: CourseMaterial;
  workflow?: MaterialWorkflowState;
}) {
  const report = workflow?.quality;
  const parseStatus = workflow?.parseStatus || material.parse_status || "not_parsed";
  const score = report?.overall_score ?? material.latest_quality_score;
  const decision = report?.decision ?? material.latest_quality_decision;
  const riskLevel = report?.risk_level ?? material.latest_quality_risk_level;
  const parsePresentation = getParseStatusPresentation(parseStatus);
  const decisionPresentation = getQualityDecisionPresentation(decision);
  const riskPresentation = getRiskPresentation(
    riskLevel,
    aggregateQualityIssues(report?.risk_pages || material.latest_quality_risk_pages).flaggedPageCount ||
      material.flagged_page_count ||
      undefined,
  );

  return (
    <div className="material-status-row">
      <span className={getParseStatusClass(parseStatus)}>{parsePresentation.label}</span>
      <span className="studio-pill neutral-soft">{formatQualityScore(score)}</span>
      {decision && (
        <span className={`studio-pill decision-pill ${getToneClass(decisionPresentation.tone)}`}>
          {decisionPresentation.label}
        </span>
      )}
      <span className={`studio-pill risk-pill ${getToneClass(riskPresentation.tone)}`}>
        {riskPresentation.label}
      </span>
    </div>
  );
}

function MaterialCard({
  material,
  workflow,
  expanded,
  menuOpen,
  runsState,
  onPrimaryAction,
  onToggleExpanded,
  onToggleMenu,
  onViewRuns,
  onViewParseResult,
  onViewRunResult,
  onReparse,
  onQualityCheck,
  onReviewFlaggedPages,
  onCloseMenu,
  onCollapseHistory,
}: {
  material: CourseMaterial;
  workflow?: MaterialWorkflowState;
  expanded: boolean;
  menuOpen: boolean;
  runsState?: ParseRunsState;
  onPrimaryAction: () => void;
  onToggleExpanded: () => void;
  onToggleMenu: () => void;
  onViewRuns: () => void;
  onViewParseResult: () => void;
  onViewRunResult: (parseRunId: string) => void;
  onReparse: () => void;
  onQualityCheck: (run: ParseRun) => void;
  onReviewFlaggedPages: () => void;
  onCloseMenu: () => void;
  onCollapseHistory: () => void;
}) {
  const report = workflow?.quality;
  const primaryLabel = getPrimaryMaterialAction(material, workflow);
  const primaryDisabled = Boolean(workflow?.loading) || primaryLabel === "Processing...";
  const menuButtonRef = useRef<HTMLButtonElement | null>(null);
  const latestResultRunId = workflow?.parseRunId || material.latest_successful_parse_run_id;

  return (
    <article className={expanded ? "material-card active-material-card" : "material-card"}>
      <div
        className="material-card-main"
        onClick={onToggleExpanded}
        aria-expanded={expanded}
      >
        <span className="expand-chevron" aria-hidden="true">
          {expanded ? "⌄" : "›"}
        </span>
        <div className="material-card-content">
          <div className="material-card-meta">
            <span className="week-badge">{material.week_number ? `W${material.week_number}` : "Week -"}</span>
            <span className="type-badge">{humanizeToken(material.material_type)}</span>
            <span className="version-chip">Version {material.version}</span>
          </div>

          <h3>{getDisplayTitle(material.original_filename)}</h3>
          <p className="material-filename">{material.original_filename}</p>
          <MaterialStatusPills material={material} workflow={workflow} />
        </div>

        <div className="material-card-side" onClick={(event) => event.stopPropagation()}>
          <button
            type="button"
            className="card-primary-button"
            onClick={onPrimaryAction}
            disabled={primaryDisabled}
          >
            {primaryLabel}
          </button>
          <div className="more-menu-wrap">
            <button
              type="button"
              ref={menuButtonRef}
              className="ghost-icon-button"
              onClick={(event) => {
                event.stopPropagation();
                onToggleMenu();
              }}
              aria-label="More actions"
              aria-haspopup="menu"
              aria-expanded={menuOpen}
            >
              ...
            </button>
            <PortalMoreMenu open={menuOpen} triggerRef={menuButtonRef} onClose={onCloseMenu}>
              <button type="button" onClick={onViewRuns}>View history</button>
              <button type="button" onClick={onViewParseResult} disabled={!latestResultRunId}>
                View parse result
              </button>
                <span className="menu-separator" />
              <button type="button" onClick={onReparse}>Re-parse</button>
            </PortalMoreMenu>
          </div>
        </div>
      </div>

      {workflow?.error && <div className="card-error">{workflow.error}</div>}

      {expanded && (
        <div className="teacher-details">
          <section className="source-info">
            <h4>Source information</h4>
            <div className="source-info-grid">
              <div>
                <span>Location</span>
                <strong>
                  {material.logical_path ||
                    `Week ${material.week_number ?? "-"} / ${humanizeToken(material.material_type)}`}
                </strong>
              </div>
              <div>
                <span>Imported</span>
                <strong>{formatDate(material.created_at)}</strong>
              </div>
              <div>
                <span>Last processed</span>
                <strong>{formatDate(material.parsed_at)}</strong>
              </div>
            </div>
          </section>

          <details className="technical-details">
            <summary>Advanced technical details</summary>
            <div className="technical-grid">
              <div>
                <span>Material ID</span>
                <code>{material.material_id}</code>
              </div>
              <div>
                <span>File hash</span>
                <code>{material.file_hash || "-"}</code>
              </div>
              <div>
                <span>Blob path</span>
                <code>{material.blob_path || "-"}</code>
              </div>
              <div>
                <span>Full logical path</span>
                <code>{material.logical_path || "-"}</code>
              </div>
              <div>
                <span>Raw parse status</span>
                <code>{material.parse_status || "not_parsed"}</code>
              </div>
              <div>
                <span>Raw quality decision</span>
                <code>{material.latest_quality_decision || workflow?.quality?.decision || "-"}</code>
              </div>
            </div>
          </details>
        </div>
      )}

      {expanded && report && (
        <div className="card-panel">
          <QualityReviewSummary report={report} onReviewFlaggedPages={onReviewFlaggedPages} />
        </div>
      )}

      {expanded && runsState && (
        <ParseRunsPanel
          state={runsState}
          onViewResult={onViewRunResult}
          onQualityCheck={onQualityCheck}
          currentRunId={material.latest_successful_parse_run_id || workflow?.parseRunId}
          onCollapse={onCollapseHistory}
        />
      )}
    </article>
  );
}

function UnitWorkspacePage() {
  const { unitId } = useParams();
  const navigate = useNavigate();
  const [unit, setUnit] = useState<Unit | null>(null);
  const [materials, setMaterials] = useState<CourseMaterial[]>([]);
  const [backendSummary, setBackendSummary] = useState<UnitWorkspaceResponse["summary"] | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [workflows, setWorkflows] = useState<Record<string, MaterialWorkflowState>>({});
  const [runsByMaterial, setRunsByMaterial] = useState<Record<string, ParseRunsState>>({});
  const [expandedRunsMaterialId, setExpandedRunsMaterialId] = useState<string | null>(null);
  const [workspaceFilter, setWorkspaceFilter] = useState<WorkspaceFilter>("all");
  const [workspaceSearch, setWorkspaceSearch] = useState("");
  const [expandedMaterialId, setExpandedMaterialId] = useState<string | null>(null);
  const [openMaterialMenuId, setOpenMaterialMenuId] = useState<string | null>(null);

  async function loadUnit() {
    if (!unitId) return;

    setLoading(true);
    setError(null);

    try {
      const data = await getUnitWorkspace(unitId);
      setUnit(data.unit);
      setMaterials(data.materials);
      setBackendSummary(data.summary);
    } catch (caughtError) {
      setError(caughtError instanceof Error ? caughtError.message : "Failed to load unit");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadUnit();
  }, [unitId]);

  const sortedMaterials = useMemo(() => {
    return [...materials].sort((left, right) => {
      const leftWeek = left.week_number ?? Number.MAX_SAFE_INTEGER;
      const rightWeek = right.week_number ?? Number.MAX_SAFE_INTEGER;
      if (leftWeek !== rightWeek) return leftWeek - rightWeek;
      return left.original_filename.localeCompare(right.original_filename);
    });
  }, [materials]);

  const workspaceSummary = useMemo(() => {
    return sortedMaterials.reduce(
      (summary, material) => {
        const workflow = workflows[material.material_id];
        if (isMaterialParsed(material, workflow)) summary.parsed += 1;
        else summary.notParsed += 1;
        if (materialNeedsReview(material, workflow)) summary.needsReview += 1;
        return summary;
      },
      { parsed: 0, notParsed: 0, needsReview: 0 },
    );
  }, [sortedMaterials, workflows]);

  const filteredMaterials = useMemo(() => {
    const search = workspaceSearch.trim().toLowerCase();

    return sortedMaterials.filter((material) => {
      const workflow = workflows[material.material_id];
      const matchesSearch =
        !search ||
        material.original_filename.toLowerCase().includes(search) ||
        material.logical_path.toLowerCase().includes(search) ||
        material.material_type.toLowerCase().includes(search) ||
        `week ${material.week_number ?? ""}`.toLowerCase().includes(search) ||
        `w${material.week_number ?? ""}`.toLowerCase().includes(search);

      if (!matchesSearch) return false;
      if (workspaceFilter === "not_parsed") return !isMaterialParsed(material, workflow);
      if (workspaceFilter === "needs_review") return materialNeedsReview(material, workflow);
      if (workspaceFilter === "parsed") return isMaterialParsed(material, workflow);
      return true;
    });
  }, [sortedMaterials, workspaceFilter, workspaceSearch, workflows]);

  async function handleParseAndCheck(material: CourseMaterial) {
    setWorkflows((previous) => ({
      ...previous,
      [material.material_id]: { ...previous[material.material_id], loading: "Parsing...", error: null },
    }));

    try {
      const parseResponse = await parseMaterial(material.material_id);

      setWorkflows((previous) => ({
        ...previous,
        [material.material_id]: {
          ...previous[material.material_id],
          loading: "Running quality gate...",
          parseRunId: parseResponse.parse_run_id,
          parseStatus: parseResponse.parse_status,
          error: null,
        },
      }));

      const report = await qualityCheck(parseResponse.parse_run_id);

      setWorkflows((previous) => ({
        ...previous,
        [material.material_id]: {
          ...previous[material.material_id],
          loading: undefined,
          parseRunId: parseResponse.parse_run_id,
          parseStatus: parseResponse.parse_status,
          quality: report,
          error: null,
        },
      }));

      await loadUnit();
    } catch (caughtError) {
      setWorkflows((previous) => ({
        ...previous,
        [material.material_id]: {
          ...previous[material.material_id],
          loading: undefined,
          error: caughtError instanceof Error ? caughtError.message : "Parse failed",
        },
      }));
    }
  }

  async function handleViewRuns(materialId: string) {
    const willOpen = expandedRunsMaterialId !== materialId;
    setExpandedRunsMaterialId(willOpen ? materialId : null);
    setExpandedMaterialId(materialId);
    if (!willOpen) return;

    setRunsByMaterial((previous) => ({
      ...previous,
      [materialId]: { loading: true, error: null, runs: previous[materialId]?.runs || [] },
    }));

    try {
      const data = await listParseRuns(materialId);
      setRunsByMaterial((previous) => ({
        ...previous,
        [materialId]: { loading: false, error: null, runs: data.parse_runs },
      }));
    } catch (caughtError) {
      setRunsByMaterial((previous) => ({
        ...previous,
        [materialId]: {
          loading: false,
          error: caughtError instanceof Error ? caughtError.message : "Failed to load parse runs",
          runs: [],
        },
      }));
    }
  }

  function handleViewParseResult(materialId: string, parseRunId?: string | null) {
    if (!parseRunId) return;
    navigate(`/materials/${encodeURIComponent(materialId)}/runs/${encodeURIComponent(parseRunId)}/result`);
  }

  async function handleQualityCheckRun(run: ParseRun) {
    setWorkflows((previous) => ({
      ...previous,
      [run.material_id || ""]: { ...previous[run.material_id || ""], loading: "Running quality gate...", error: null },
    }));

    try {
      const report = await qualityCheck(run.parse_run_id);
      setWorkflows((previous) => ({
        ...previous,
        [report.material_id]: {
          ...previous[report.material_id],
          loading: undefined,
          parseRunId: report.parse_run_id,
          quality: report,
          error: null,
        },
      }));
      await loadUnit();
    } catch (caughtError) {
      const materialId = run.material_id || "";
      setWorkflows((previous) => ({
        ...previous,
        [materialId]: {
          ...previous[materialId],
          loading: undefined,
          error: caughtError instanceof Error ? caughtError.message : "Quality check failed",
        },
      }));
    }
  }

  function handlePrimaryMaterialAction(material: CourseMaterial) {
    const workflow = workflows[material.material_id];
    const label = getPrimaryMaterialAction(material, workflow);

    if (label === "Review" || label === "View") {
      setExpandedMaterialId(material.material_id);
      const resultRunId = workflow?.parseRunId || material.latest_successful_parse_run_id;
      if (label === "View" && resultRunId) {
        handleViewParseResult(material.material_id, resultRunId);
      }
      return;
    }

    handleParseAndCheck(material);
  }

  return (
    <AppLayout>
      <section className="workspace-header">
        <div>
          <p className="eyebrow">Unit Workspace</p>
          <h1>{unit?.title || unitId}</h1>
          <p className="workspace-subtitle">
            Structure course materials, run Docling extraction, and review quality risks.
          </p>
        </div>
        <div className="header-actions">
          <Link className="secondary-link" to="/units">
            Dashboard
          </Link>
          <Link className="primary-link" to="/local-import">
            Import Course Folder
          </Link>
        </div>
      </section>

      {loading && <div className="status">Loading unit workspace...</div>}
      {error && <div className="error">{error}</div>}

      {unit && (
        <section className="workspace-summary">
          <span>{backendSummary?.materials ?? materials.length} Materials</span>
          <span>{backendSummary?.parsed ?? workspaceSummary.parsed} Parsed</span>
          <span>{backendSummary?.not_parsed ?? workspaceSummary.notParsed} Not Parsed</span>
          <span>{backendSummary?.needs_review ?? workspaceSummary.needsReview} Need Review</span>
          <span className="summary-muted">Created {formatDate(unit.created_at)}</span>
        </section>
      )}

      {!loading && !error && sortedMaterials.length === 0 && (
        <section className="empty-panel">
          <p>This unit has no materials yet.</p>
          <Link className="primary-link" to="/local-import">
            Import Course Folder
          </Link>
        </section>
      )}

      {sortedMaterials.length > 0 && (
        <section className="studio-toolbar">
          <div className="segmented-control">
            {[
              ["all", "All"],
              ["not_parsed", "Not Parsed"],
              ["needs_review", "Needs Review"],
              ["parsed", "Parsed"],
            ].map(([value, label]) => (
              <button
                key={value}
                type="button"
                className={workspaceFilter === value ? "active" : ""}
                onClick={() => setWorkspaceFilter(value as WorkspaceFilter)}
              >
                {label}
              </button>
            ))}
          </div>
          <input
            className="studio-search"
            value={workspaceSearch}
            onChange={(event) => setWorkspaceSearch(event.target.value)}
            placeholder="Search materials"
          />
        </section>
      )}

      {sortedMaterials.length > 0 && (
        <section className="material-list">
          {filteredMaterials.map((material) => {
            const workflow = workflows[material.material_id] || {};
            const parseRunId = workflow.parseRunId || material.latest_successful_parse_run_id;
            const qualityReportId = workflow.quality?.quality_report_id || material.latest_quality_report_id;

            return (
              <MaterialCard
                key={material.material_id}
                material={material}
                workflow={workflow}
                expanded={expandedMaterialId === material.material_id}
                menuOpen={openMaterialMenuId === material.material_id}
                runsState={
                  expandedRunsMaterialId === material.material_id
                    ? runsByMaterial[material.material_id]
                    : undefined
                }
                onPrimaryAction={() => handlePrimaryMaterialAction(material)}
                onToggleExpanded={() =>
                  setExpandedMaterialId((current) =>
                    current === material.material_id ? null : material.material_id,
                  )
                }
                onToggleMenu={() =>
                  setOpenMaterialMenuId((current) =>
                    current === material.material_id ? null : material.material_id,
                  )
                }
                onViewRuns={() => {
                  setOpenMaterialMenuId(null);
                  handleViewRuns(material.material_id);
                }}
                onViewParseResult={() => {
                  setOpenMaterialMenuId(null);
                  handleViewParseResult(material.material_id, parseRunId);
                }}
                onViewRunResult={(runId) => handleViewParseResult(material.material_id, runId)}
                onReparse={() => {
                  setOpenMaterialMenuId(null);
                  handleParseAndCheck(material);
                }}
                onQualityCheck={handleQualityCheckRun}
                onReviewFlaggedPages={() => {
                  if (!qualityReportId) return;
                  navigate(
                    `/materials/${encodeURIComponent(material.material_id)}/quality/${encodeURIComponent(
                      qualityReportId,
                    )}/review`,
                  );
                }}
                onCloseMenu={() => setOpenMaterialMenuId(null)}
                onCollapseHistory={() => setExpandedRunsMaterialId(null)}
              />
            );
          })}

          {filteredMaterials.length === 0 && (
            <section className="empty-panel">
              <p>No materials match this filter.</p>
            </section>
          )}
        </section>
      )}

    </AppLayout>
  );
}

function ParseRunsPanel({
  state,
  onViewResult,
  onQualityCheck,
  currentRunId,
  onCollapse,
}: {
  state?: ParseRunsState;
  onViewResult: (parseRunId: string) => void;
  onQualityCheck: (run: ParseRun) => void;
  currentRunId?: string | null;
  onCollapse: () => void;
}) {
  if (!state || state.loading) return <div className="status compact-status">Loading parse runs...</div>;
  if (state.error) return <div className="error compact-status">{state.error}</div>;

  if (state.runs.length === 0) {
    return <div className="panel inline-panel muted-text">No parse runs yet.</div>;
  }

  return (
    <div className="panel inline-panel">
      <div className="panel-header">
        <div>
          <p className="eyebrow">Parse history</p>
          <h3>{state.runs.length} run{state.runs.length === 1 ? "" : "s"}</h3>
        </div>
        <button type="button" className="secondary-button compact-button" onClick={onCollapse}>
          Collapse ▲
        </button>
      </div>
      <div className="runs-list">
        {state.runs.map((run, index) => (
          <div className="run-card" key={run.parse_run_id}>
            <div>
              <strong>{run.parse_run_id === currentRunId ? "Current result" : index === 0 ? "Latest" : "Previous"}</strong>
              <span>{run.extractor} · {getParseStatusPresentation(run.status).label}</span>
              <small>
                {run.page_count ?? "-"} pages · {run.block_count ?? "-"} blocks · {formatDate(run.created_at)}
              </small>
              <code className="run-id">Run ID: {run.parse_run_id}</code>
              {run.error && <small className="row-error">{run.error}</small>}
            </div>
            <div className="row-actions">
              <button type="button" className="mini-button" onClick={() => onViewResult(run.parse_run_id)}>
                View Result
              </button>
              <button type="button" className="mini-button" onClick={() => onQualityCheck(run)}>
                Quality Check
              </button>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}

function ParseResultPage() {
  const { materialId, parseRunId } = useParams();
  const [material, setMaterial] = useState<CourseMaterial | null>(null);
  const [parseResult, setParseResult] = useState<ParseResultState>({
    loading: true,
    selectedPage: 1,
  });
  const [search, setSearch] = useState("");

  useEffect(() => {
    let active = true;

    async function loadResult() {
      if (!materialId || !parseRunId) return;

      setParseResult({ loading: true, selectedPage: 1 });

      try {
        const [materialResponse, run] = await Promise.all([
          getMaterial(materialId),
          getParseRun(parseRunId),
        ]);
        const firstPage = getPages(run.normalized_json)[0]?.page_number ?? 1;

        if (active) {
          setMaterial(materialResponse.material);
          setParseResult({ loading: false, run, selectedPage: firstPage });
        }
      } catch (caughtError) {
        if (active) {
          setParseResult({
            loading: false,
            error: caughtError instanceof Error ? caughtError.message : "Unable to load parse result.",
            selectedPage: 1,
          });
        }
      }
    }

    loadResult();
    return () => {
      active = false;
    };
  }, [materialId, parseRunId]);

  const filteredRun = useMemo(() => {
    if (!parseResult.run || !search.trim()) return parseResult.run;

    const pages = getPages(parseResult.run.normalized_json)
      .map((page) => ({
        ...page,
        blocks: (page.blocks || []).filter((block) => blockMatchesSearch(block, search)),
      }))
      .filter((page) => (page.blocks || []).length > 0);

    return {
      ...parseResult.run,
      normalized_json: {
        ...(parseResult.run.normalized_json || {}),
        pages,
      },
    };
  }, [parseResult.run, search]);

  return (
    <AppLayout>
      <section className="workspace-header">
        <div>
          <p className="eyebrow">Parse Result</p>
          <h1>{getDisplayTitle(material?.original_filename)}</h1>
          <p className="workspace-subtitle">
            {material?.original_filename || "Inspect extracted page content"}
          </p>
        </div>
        {material && (
          <Link className="secondary-link" to={`/units/${encodeURIComponent((material as CourseMaterial & { unit_id?: string }).unit_id || "")}`}>
            Back to workspace
          </Link>
        )}
      </section>

      <section className="studio-toolbar">
        <input
          className="studio-search"
          value={search}
          onChange={(event) => setSearch(event.target.value)}
          placeholder="Search extracted content"
        />
      </section>

      <ParseResultPanel
        state={{ ...parseResult, run: filteredRun }}
        contextRun={parseResult.run}
        onSelectPage={(pageNumber) =>
          setParseResult((previous) => ({ ...previous, selectedPage: pageNumber }))
        }
      />
    </AppLayout>
  );
}

function QualityReviewPage() {
  const { materialId, qualityReportId } = useParams();
  const [material, setMaterial] = useState<CourseMaterial | null>(null);
  const [report, setReport] = useState<QualityReport | null>(null);
  const [run, setRun] = useState<ParseRun | null>(null);
  const [selectedPage, setSelectedPage] = useState<number | string | null>(null);
  const [activeIssueType, setActiveIssueType] = useState<string>("all");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;

    async function loadReview() {
      if (!materialId || !qualityReportId) return;

      setLoading(true);
      setError(null);

      try {
        const [materialResponse, qualityReport] = await Promise.all([
          getMaterial(materialId),
          getQualityReport(qualityReportId),
        ]);
        const parseRun = await getParseRun(qualityReport.parse_run_id);
        const firstRiskPage = getRiskPageNumber((qualityReport.risk_pages || [])[0]);

        if (active) {
          setMaterial(materialResponse.material);
          setReport(qualityReport);
          setRun(parseRun);
          setSelectedPage(firstRiskPage ?? getPages(parseRun.normalized_json)[0]?.page_number ?? null);
        }
      } catch (caughtError) {
        if (active) {
          setError(caughtError instanceof Error ? caughtError.message : "Unable to load quality review.");
        }
      } finally {
        if (active) setLoading(false);
      }
    }

    loadReview();
    return () => {
      active = false;
    };
  }, [materialId, qualityReportId]);

  const risks = report?.risk_pages || [];
  const issueSummary = aggregateQualityIssues(risks);
  const filteredRisks = risks.filter((risk) => {
    if (activeIssueType === "all") return true;
    return getRiskPageIssueType(risk) === activeIssueType;
  });
  const selectedParsedPage = getPages(run?.normalized_json).find(
    (page) => String(page.page_number) === String(selectedPage),
  );
  const selectedPageRisks = risks.filter(
    (risk) => String(getRiskPageNumber(risk)) === String(selectedPage),
  );

  return (
    <AppLayout>
      <section className="workspace-header">
        <div>
          <p className="eyebrow">Quality Review</p>
          <h1>{getDisplayTitle(material?.original_filename)}</h1>
          <p className="workspace-subtitle">
            Inspect flagged pages alongside extracted content.
          </p>
        </div>
        {material && (
          <Link className="secondary-link" to={`/units/${encodeURIComponent((material as CourseMaterial & { unit_id?: string }).unit_id || "")}`}>
            Back to workspace
          </Link>
        )}
      </section>

      {loading && <div className="status">Loading quality review...</div>}
      {error && <div className="error">{error}</div>}

      {report && (
        <section className="quality-review-card review-page-summary">
          <div className="quality-review-header">
            <div>
              <p className="eyebrow">Review summary</p>
              <h3>{formatQualityScore(report.overall_score)}</h3>
            </div>
            <span className={`status-pill ${getToneClass(getRiskPresentation(report.risk_level, issueSummary.flaggedPageCount).tone)}`}>
              {getRiskPresentation(report.risk_level, issueSummary.flaggedPageCount).label}
            </span>
          </div>
          <div className="issue-summary-list">
            <button
              type="button"
              className={activeIssueType === "all" ? "issue-filter active" : "issue-filter"}
              onClick={() => setActiveIssueType("all")}
            >
              All {issueSummary.flaggedPageCount}
            </button>
            {issueSummary.issueGroups.map((group) => (
              <button
                type="button"
                key={group.issueType}
                className={activeIssueType === group.issueType ? "issue-filter active" : "issue-filter"}
                onClick={() => setActiveIssueType(group.issueType)}
              >
                {pluralize(group.count, group.label)}
              </button>
            ))}
          </div>
        </section>
      )}

      {report && run && (
        <section className="review-layout">
          <aside className="flagged-pages-list">
            <h2>Flagged pages</h2>
            {filteredRisks.map((risk, index) => {
              const pageNumber = getRiskPageNumber(risk);
              return (
                <button
                  type="button"
                  key={`${pageNumber}-${getRiskPageIssueType(risk)}-${index}`}
                  className={String(pageNumber) === String(selectedPage) ? "flagged-page-card active" : "flagged-page-card"}
                  onClick={() => setSelectedPage(pageNumber)}
                >
                  <strong>Page {pageNumber ?? "-"}</strong>
                  <span>{getIssueTypeLabel(getRiskPageIssueType(risk))} · {humanizeToken(risk.severity)}</span>
                  <p>{risk.reason || "No reason provided."}</p>
                </button>
              );
            })}
            {filteredRisks.length === 0 && <p className="muted-text">No page-level risks detected.</p>}
          </aside>

          <section className="page-inspection-panel">
            <div className="panel-header">
              <div>
                <p className="eyebrow">Extracted content inspection</p>
                <h3>Page {selectedPage ?? "-"}</h3>
              </div>
            </div>

            {selectedPageRisks.length > 0 && (
              <div className="selected-risk-list">
                {selectedPageRisks.map((risk, index) => (
                  <div key={`${getRiskPageIssueType(risk)}-${index}`}>
                    <strong>{getIssueTypeLabel(getRiskPageIssueType(risk))}</strong>
                    <span>{humanizeToken(risk.severity)}</span>
                    <p>{risk.reason || "No reason provided."}</p>
                  </div>
                ))}
              </div>
            )}

            <div className="block-list">
              {(selectedParsedPage?.blocks || []).map((block, index) => (
                <CanonicalBlockCard
                  block={block}
                  contextPageBlocks={selectedParsedPage?.blocks || []}
                  pageNumber={(selectedParsedPage?.page_number ?? Number(selectedPage)) || 0}
                  index={index}
                  key={block.block_id || `${selectedPage}-${index}`}
                />
              ))}
              {!selectedParsedPage && <p className="muted-text">No extracted content found for this page.</p>}
              {selectedParsedPage && (selectedParsedPage.blocks || []).length === 0 && (
                <p className="muted-text">No blocks on this page.</p>
              )}
            </div>
          </section>
        </section>
      )}
    </AppLayout>
  );
}

export default function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/" element={<Navigate to="/units" replace />} />
        <Route path="/units" element={<DashboardPage />} />
        <Route path="/units/:unitId" element={<UnitWorkspacePage />} />
        <Route path="/local-import" element={<LocalImportPage />} />
        <Route path="/materials/:materialId/runs/:parseRunId/result" element={<ParseResultPage />} />
        <Route path="/materials/:materialId/quality/:qualityReportId/review" element={<QualityReviewPage />} />
      </Routes>
    </BrowserRouter>
  );
}
