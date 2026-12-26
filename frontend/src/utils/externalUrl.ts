/**
 * The backend is authoritative for catalog URL approval. This second local
 * guard prevents an unsafe value from becoming a browser navigation if a
 * legacy response or stale client cache ever contains one.
 */
export function safeExternalUrl(value: string | null | undefined): string | null {
    if (!value) return null;
    try {
        const parsed = new URL(value);
        if (parsed.protocol !== "https:" || parsed.username || parsed.password || parsed.hash) return null;
        if (parsed.port && parsed.port !== "443") return null;
        if (parsed.search) return null;
        return parsed.href;
    } catch {
        return null;
    }
}
