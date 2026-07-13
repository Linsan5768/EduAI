import { requestJson } from "./client";
import type { UnitDetailResponse, UnitsResponse, UnitWorkspaceResponse } from "../types";

export function listUnits() {
  return requestJson<UnitsResponse>("/api/units");
}

export function getUnit(unitId: string) {
  return requestJson<UnitDetailResponse>(`/api/units/${encodeURIComponent(unitId)}`);
}

export function getUnitWorkspace(unitId: string) {
  return requestJson<UnitWorkspaceResponse>(`/api/units/${encodeURIComponent(unitId)}/workspace`);
}
