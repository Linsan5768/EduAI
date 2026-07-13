import { requestJson } from "./client";
import type { MaterialResponse, ParseMaterialResponse } from "../types";

export function getMaterial(materialId: string) {
  return requestJson<MaterialResponse>(`/api/materials/${encodeURIComponent(materialId)}`);
}

export function parseMaterial(materialId: string) {
  return requestJson<ParseMaterialResponse>(
    `/api/materials/${encodeURIComponent(materialId)}/parse`,
    { method: "POST" },
  );
}
