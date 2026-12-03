// Phase 3.1 (ported from OpenReviewer reviewstate + ai-code-reviewer sticky).
// Sticky comment marker + hidden base64 state + idempotency. Advisory-only.

export const REVIEW_MARKER = "<!-- openrabbit:review -->";
export const STICKY_TITLE = "🤖 Agent · Code review";
const STATE_OPEN = "<!-- openrabbit-state:";
const STATE_CLOSE = "-->";

export interface FindingState {
    fingerprint: string;
    file: string;
    line: number;
    severity: string;
    message: string;
}

export interface ReviewState {
    sha: string;
    findings: FindingState[];
}

function normalizeMsg(m: string): string {
    return (m || "").trim().toLowerCase().replace(/\s+/g, " ");
}

// SHA-256 hex (first 16). `file` + `category` + normalized message (line-shift tolerant).
export async function fingerprint(file: string, category: string, message: string): Promise<string> {
    const raw = `${file}\x00${category || ""}\x00${normalizeMsg(message)}`;
    const data = new TextEncoder().encode(raw);
    const hash = await crypto.subtle.digest("SHA-256", data);
    return [...new Uint8Array(hash)].map(b => b.toString(16).padStart(2, "0")).join("").slice(0, 16);
}

export function markerLine(sha: string): string {
    return `${REVIEW_MARKER} ${JSON.stringify({ sha })}`;
}

const SHA_RE = /"sha"\s*:\s*"([^"]*)"/;

// SHA read ONLY from the first line (anti-spoofing).
export function extractSha(body: string): string | null {
    if (!body) return null;
    const first = body.split("\n")[0] || "";
    if (!first.includes(REVIEW_MARKER)) return null;
    const m = SHA_RE.exec(first);
    return m ? m[1] : "";
}

export function renderState(state: ReviewState): string {
    const json = JSON.stringify(state);
    const b64 = Buffer.from(json, "utf-8").toString("base64");
    return `${STATE_OPEN} ${b64} ${STATE_CLOSE}`;
}

export function extractState(body: string): ReviewState | null {
    if (!body || !body.includes(REVIEW_MARKER)) return null;
    const re = new RegExp(STATE_OPEN.replace(/[.*+?^${}()|[\]\\]/g, "\\$&") + "\\s+([A-Za-z0-9+/=]+)\\s+" + STATE_CLOSE);
    const m = re.exec(body);
    const sha = extractSha(body) || "";
    if (!m) return { sha, findings: [] };
    try {
        const payload = JSON.parse(Buffer.from(m[1], "base64").toString("utf-8"));
        return { sha: String(payload.sha || sha || ""), findings: Array.isArray(payload.findings) ? payload.findings : [] };
    } catch {
        return { sha, findings: [] }; // corrupt -> full repost
    }
}

export function shouldSkipIdempotent(stickyBody: string | null, headSha: string): boolean {
    const sha = extractSha(stickyBody || "");
    return !!sha && sha === headSha;
}
