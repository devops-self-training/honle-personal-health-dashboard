import { ApiError, api } from "./api";

/** Below Cloudflare's limit of 100 MB for one request. */
const PART_BYTES = 50 * 1024 * 1024;
const TRIES = 3;

async function sendPart(url: string, part: Blob): Promise<void> {
  for (let attempt = 1; ; attempt++) {
    const body = new FormData();
    body.append("part", part);
    try {
      await api(url, { method: "PUT", body });
      return;
    } catch (e) {
      // Sending a part again is safe. 4xx answers do not change on a retry.
      const temporary = e instanceof ApiError && (e.status === 0 || e.status >= 500);
      if (!temporary || attempt === TRIES) throw e;
      await new Promise((resolve) => setTimeout(resolve, 2000 * attempt));
    }
  }
}

/** Upload a Garmin file for import. Large files go in parts; `onProgress` gets a percentage. */
export async function uploadForImport(file: File, onProgress: (percent: number) => void): Promise<void> {
  if (file.size <= PART_BYTES) {
    const body = new FormData();
    body.append("file", file);
    await api("/api/import", { method: "POST", body });
    return;
  }
  // Not crypto.randomUUID(): that needs HTTPS, and the app also runs on plain HTTP in development.
  const id = Array.from(crypto.getRandomValues(new Uint8Array(16)), (b) => b.toString(16).padStart(2, "0")).join("");
  for (let offset = 0; offset < file.size; offset += PART_BYTES) {
    onProgress(Math.round((offset / file.size) * 100));
    await sendPart(`/api/import/${id}?offset=${offset}`, file.slice(offset, offset + PART_BYTES));
  }
  await api(`/api/import/${id}/finish`, { method: "POST", body: JSON.stringify({ name: file.name, size: file.size }) });
}
