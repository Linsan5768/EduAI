import { requestJson } from "./client";
import type {
  ParseRun,
  ParseRunDetailResponse,
  ParseRunsResponse,
  QualityReport,
  QualityReportResponse,
} from "../types";

export function listParseRuns(materialId: string) {
  return requestJson<ParseRunsResponse>(
    `/api/materials/${encodeURIComponent(materialId)}/parse-runs`,
  );
}

export async function getParseRun(parseRunId: string) {
  const data = await requestJson<ParseRunDetailResponse | ({ ok: boolean } & ParseRun)>(
    `/api/parse-runs/${encodeURIComponent(parseRunId)}`,
  );

  if ("parse_run" in data) {
    return data.parse_run;
  }

  return data as ParseRun;
}

export function qualityCheck(parseRunId: string) {
  return requestJson<QualityReport>(
    `/api/parse-runs/${encodeURIComponent(parseRunId)}/quality-check`,
    { method: "POST" },
  );
}

export async function getQualityReport(qualityReportId: string) {
  const data = await requestJson<QualityReportResponse>(
    `/api/quality-reports/${encodeURIComponent(qualityReportId)}`,
  );

  return data.quality_report;
}
