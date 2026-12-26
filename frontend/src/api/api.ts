import axios, {
    AxiosError,
    type InternalAxiosRequestConfig,
} from "axios";

export type SessionUser = {
    id: number;
    full_name: string;
    email: string;
    role: "admin" | "user";
    is_active: boolean;
    created_at: string;
    updated_at: string;
    last_login: string | null;
    email_verified: boolean;
};

export type SessionResponse = {
    access_token: string;
    token_type: "bearer";
    expires_in: number;
    user: SessionUser;
};

export type MfaLoginChallengeResponse = {
    mfa_required: true;
    expires_in: number;
    csrf_token: string;
};

export type LoginStartResponse = SessionResponse | MfaLoginChallengeResponse;

type RetryableRequest = InternalAxiosRequestConfig & {
    _sessionRetry?: boolean;
};

type SessionBroadcast = {
    type: "available" | "expired" | "logout";
    source: string;
};

export const API_BASE_URL = import.meta.env.VITE_API_URL || "http://127.0.0.1:8000";
const clientOptions = {
    baseURL: API_BASE_URL,
    withCredentials: true,
    headers: { "Content-Type": "application/json" },
};

const sessionClient = axios.create(clientOptions);
const api = axios.create(clientOptions);

const sourceId = crypto.randomUUID();
const channel = typeof BroadcastChannel === "undefined"
    ? null
    : new BroadcastChannel("sjsg-session-v1");

const legacyCredentialKeys = ["auth", "access_token", "refresh_token"] as const;
let accessToken: string | null = null;
let sessionEpoch = 0;
let refreshInFlight: Promise<SessionResponse> | null = null;

class StaleSessionResponseError extends Error {}
class RefreshConflictError extends Error {}

function dispatchSessionEvent(name: "auth:available" | "auth:expired") {
    window.dispatchEvent(new Event(name));
}

function broadcast(type: SessionBroadcast["type"]) {
    channel?.postMessage({ type, source: sourceId } satisfies SessionBroadcast);
}

function invalidateMemorySession(
    type: "expired" | "logout",
    notifyOtherTabs: boolean,
) {
    sessionEpoch += 1;
    accessToken = null;
    if (notifyOtherTabs) broadcast(type);
}

channel?.addEventListener("message", (event: MessageEvent<SessionBroadcast>) => {
    const message = event.data;
    if (!message || message.source === sourceId) return;
    if (message.type === "available") {
        dispatchSessionEvent("auth:available");
        return;
    }
    invalidateMemorySession(message.type, false);
    dispatchSessionEvent("auth:expired");
});

export function purgeLegacyAuthenticationStorage() {
    for (const key of legacyCredentialKeys) {
        localStorage.removeItem(key);
        sessionStorage.removeItem(key);
    }
}

export function acceptLoginSession(session: SessionResponse): SessionUser {
    sessionEpoch += 1;
    accessToken = session.access_token;
    broadcast("available");
    return session.user;
}

export function expireMemorySession(): void {
    invalidateMemorySession("expired", true);
    dispatchSessionEvent("auth:expired");
}

export async function getSessionCsrfToken(): Promise<string> {
    const response = await sessionClient.get<{ csrf_token: string }>("/auth/csrf");
    return response.data.csrf_token;
}

function ensureCurrentEpoch(expectedEpoch: number) {
    if (sessionEpoch !== expectedEpoch) throw new StaleSessionResponseError();
}

function boundedRetryDelay(error: AxiosError): number {
    const raw = Number(error.response?.headers["retry-after"] ?? 0);
    return Number.isFinite(raw) && raw > 0 ? Math.min(raw * 1000, 1000) : 250;
}

async function refreshWithCsrf(
    expectedEpoch: number,
    conflictRetries: number,
): Promise<SessionResponse> {
    ensureCurrentEpoch(expectedEpoch);
    const csrfResponse = await sessionClient.get<{ csrf_token: string }>("/auth/csrf");
    ensureCurrentEpoch(expectedEpoch);
    try {
        const response = await sessionClient.post<SessionResponse>(
            "/auth/refresh",
            null,
            { headers: { "X-CSRF-Token": csrfResponse.data.csrf_token } },
        );
        ensureCurrentEpoch(expectedEpoch);
        accessToken = response.data.access_token;
        return response.data;
    } catch (error) {
        if (
            axios.isAxiosError(error)
            && error.response?.status === 409
            && conflictRetries > 0
        ) {
            await new Promise((resolve) => setTimeout(resolve, boundedRetryDelay(error)));
            return refreshWithCsrf(expectedEpoch, conflictRetries - 1);
        }
        if (axios.isAxiosError(error) && error.response?.status === 409) {
            throw new RefreshConflictError();
        }
        throw error;
    }
}

async function withCrossTabRefreshLock<T>(operation: () => Promise<T>): Promise<T> {
    if (navigator.locks) {
        return navigator.locks.request("sjsg-session-refresh-v1", operation);
    }
    return operation();
}

export function refreshSession(): Promise<SessionResponse> {
    if (refreshInFlight) return refreshInFlight;
    const expectedEpoch = sessionEpoch;
    const operation = withCrossTabRefreshLock(() => refreshWithCsrf(expectedEpoch, 1));
    const trackedOperation = operation.finally(() => {
        if (refreshInFlight === trackedOperation) refreshInFlight = null;
    });
    refreshInFlight = trackedOperation;
    return trackedOperation;
}

export async function logoutSession(allSessions = false): Promise<void> {
    let bearer = accessToken;
    if (allSessions) {
        const refreshed = await refreshSession();
        bearer = refreshed.access_token;
    }
    invalidateMemorySession("logout", true);
    try {
        const csrfResponse = await sessionClient.get<{ csrf_token: string }>("/auth/csrf");
        await sessionClient.post(
            allSessions ? "/auth/logout-all" : "/auth/logout",
            null,
            {
                headers: {
                    "X-CSRF-Token": csrfResponse.data.csrf_token,
                    ...(allSessions && bearer
                        ? { Authorization: `Bearer ${bearer}` }
                        : {}),
                },
            },
        );
    } catch (error) {
        if (!axios.isAxiosError(error) || error.response?.status !== 401) throw error;
    }
}

function shouldAttemptRefresh(request: RetryableRequest): boolean {
    const url = request.url ?? "";
    const nonRefreshable = [
        "/auth/login",
        "/auth/register",
        "/auth/refresh",
        "/auth/csrf",
        "/auth/logout",
        "/auth/logout-all",
        "/auth/forgot-password",
        "/auth/reset-password",
        "/auth/verify-email",
        "/auth/mfa/verify",
        "/auth/mfa/recovery",
        "/auth/mfa/recovery/confirm",
        "/auth/mfa/bootstrap",
        "/auth/mfa/bootstrap/confirm",
    ];
    return !nonRefreshable.some((path) => url.endsWith(path));
}

api.interceptors.request.use((request) => {
    if (accessToken) request.headers.set("Authorization", `Bearer ${accessToken}`);
    return request;
});

api.interceptors.response.use(
    (response) => response,
    async (error: AxiosError) => {
        const request = error.config as RetryableRequest | undefined;
        if (
            error.response?.status !== 401
            || !request
            || request._sessionRetry
            || !shouldAttemptRefresh(request)
        ) {
            return Promise.reject(error);
        }
        request._sessionRetry = true;
        try {
            const session = await refreshSession();
            request.headers.set("Authorization", `Bearer ${session.access_token}`);
            return api(request);
        } catch (refreshError) {
            if (!(refreshError instanceof RefreshConflictError)) {
                invalidateMemorySession("expired", true);
                dispatchSessionEvent("auth:expired");
            }
            return Promise.reject(refreshError);
        }
    },
);

export default api;
