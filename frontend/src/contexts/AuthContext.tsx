import {
    createContext,
    useCallback,
    useContext,
    useEffect,
    useMemo,
    useState,
    type ReactNode,
} from "react";

import api, {
    acceptLoginSession,
    expireMemorySession,
    logoutSession,
    purgeLegacyAuthenticationStorage,
    refreshSession,
    type LoginStartResponse,
    type SessionUser,
} from "../api/api";
import { verifyMfaLogin, type MfaLoginProof } from "../api/mfaApi";

export type AuthUser = SessionUser;

export type LoginResult =
    | { mfaRequired: false; user: AuthUser }
    | { mfaRequired: true; expiresIn: number; csrfToken: string };

type AuthContextValue = {
    user: AuthUser | null;
    ready: boolean;
    login: (email: string, password: string) => Promise<LoginResult>;
    completeMfaLogin: (proof: MfaLoginProof, csrfToken: string) => Promise<AuthUser>;
    register: (
        fullName: string,
        email: string,
        password: string,
        confirmPassword: string,
    ) => Promise<string>;
    refreshUser: () => Promise<void>;
    logout: () => Promise<void>;
    logoutAll: () => Promise<void>;
    expireSession: () => void;
};

const AuthContext = createContext<AuthContextValue | undefined>(undefined);

export function AuthProvider({ children }: { children: ReactNode }) {
    const [user, setUser] = useState<AuthUser | null>(null);
    const [ready, setReady] = useState(false);

    const restore = useCallback(async () => {
        const session = await refreshSession();
        setUser(session.user);
    }, []);

    const refreshUser = useCallback(async () => {
        try {
            const { data } = await api.get<AuthUser>("/auth/me");
            setUser(data);
        } catch {
            await restore();
        }
    }, [restore]);

    useEffect(() => {
        purgeLegacyAuthenticationStorage();
        void restore()
            .catch(() => setUser(null))
            .finally(() => setReady(true));
    }, [restore]);

    useEffect(() => {
        const onExpired = () => setUser(null);
        const onAvailable = () => {
            void restore().catch(() => setUser(null));
        };
        window.addEventListener("auth:expired", onExpired);
        window.addEventListener("auth:available", onAvailable);
        return () => {
            window.removeEventListener("auth:expired", onExpired);
            window.removeEventListener("auth:available", onAvailable);
        };
    }, [restore]);

    const login = async (email: string, password: string) => {
        expireMemorySession();
        setUser(null);
        const { data } = await api.post<LoginStartResponse>("/auth/login", { email, password });
        if ("mfa_required" in data) {
            return {
                mfaRequired: true,
                expiresIn: data.expires_in,
                csrfToken: data.csrf_token,
            } satisfies LoginResult;
        }
        const authenticatedUser = acceptLoginSession(data);
        setUser(authenticatedUser);
        return { mfaRequired: false, user: authenticatedUser } satisfies LoginResult;
    };

    const completeMfaLogin = async (proof: MfaLoginProof, csrfToken: string) => {
        const session = await verifyMfaLogin(proof, csrfToken);
        const authenticatedUser = acceptLoginSession(session);
        setUser(authenticatedUser);
        return authenticatedUser;
    };

    const register = async (
        full_name: string,
        email: string,
        password: string,
        confirm_password: string,
    ) => {
        const { data } = await api.post<{ message: string }>("/auth/register", {
            full_name,
            email,
            password,
            confirm_password,
        });
        return data.message;
    };

    const logout = async () => {
        try {
            await logoutSession(false);
        } finally {
            setUser(null);
        }
    };

    const logoutAll = async () => {
        try {
            await logoutSession(true);
        } finally {
            setUser(null);
        }
    };

    const expireSession = () => {
        expireMemorySession();
        setUser(null);
    };

    const value = useMemo(
        () => ({
            user,
            ready,
            login,
            completeMfaLogin,
            register,
            refreshUser,
            logout,
            logoutAll,
            expireSession,
        }),
        [user, ready, refreshUser],
    );
    return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export const useAuth = () => {
    const value = useContext(AuthContext);
    if (!value) throw new Error("useAuth must be used inside AuthProvider");
    return value;
};
