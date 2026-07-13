import { requestJson } from "./client";
import type { ConfirmResponse, ImportAction, PreviewResponse } from "../types";

export function previewLocalImport(formData: FormData) {
  return requestJson<PreviewResponse>("/api/local-import/preview", {
    method: "POST",
    body: formData,
  });
}

export function confirmLocalImport(
  sessionId: string,
  decisions: Array<{ asset_id: string; action: ImportAction }>,
) {
  return requestJson<ConfirmResponse>("/api/local-import/confirm", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
    },
    body: JSON.stringify({
      session_id: sessionId,
      decisions,
    }),
  });
}
