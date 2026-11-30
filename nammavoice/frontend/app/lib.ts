export type HistoryItem = { role: string; text: string };
export type Draft = {
  category?: string; locality?: string; street?: string; landmark?: string;
  duration?: string; urgency?: string;
};
export type Conversation = {
  state: { stage: string; draft: Draft; reference?: string };
  history: HistoryItem[];
};
export type ChatResponse = Conversation & {
  reply: string;
  registration: { reference: string; access_code: string } | null;
  duplicates: { category: string; status: string }[];
};
export type Config = {
  categories: Record<string, string>; localities: Record<string, string>;
  statuses: Record<string, string>;
};
export type Complaint = {
  reference: string; details: Draft; department: string; status: string;
  status_tamil: string; assignee: string; created_at: string;
  audit: { at: string; status: string; note: string; assignee?: string }[];
};

async function request(path: string, options: RequestInit = {}): Promise<Response> {
  const response = await fetch(`/api${path}`, {
    signal: AbortSignal.timeout(20000),
    ...options,
    headers: { "Content-Type": "application/json", ...options.headers },
    cache: "no-store",
  });
  if (!response.ok) {
    let detail = `Request failed (${response.status}). Check that the backend is running.`;
    const body: unknown = await response.json().catch(() => null);
    if (body && typeof body === "object" && "detail" in body && typeof body.detail === "string") {
      detail = body.detail;
    }
    throw new Error(detail);
  }
  return response;
}

export async function api<T>(path: string, options: RequestInit = {}): Promise<T> {
  return (await request(path, options)).json() as Promise<T>;
}

export async function speechAudio(text: string, token: string, signal: AbortSignal): Promise<ArrayBuffer> {
  const response = await request("/speech", {
    method: "POST",
    headers: { Authorization: `Bearer ${token}` },
    body: JSON.stringify({ text }),
    signal: AbortSignal.any([signal, AbortSignal.timeout(120000)]),
  });
  if (!response.headers.get("content-type")?.startsWith("audio/wav")) {
    throw new Error("The speech server did not return WAV audio. Restart the backend and try again.");
  }
  return response.arrayBuffer();
}

export function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : "Unexpected error. Please try again.";
}
