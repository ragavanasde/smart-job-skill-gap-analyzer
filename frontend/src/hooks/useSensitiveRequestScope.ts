import { useCallback, useEffect, useRef } from "react";
import axios from "axios";

import { useAuth } from "../contexts/AuthContext";

type SensitiveRequest = {
    signal: AbortSignal;
    isCurrent: () => boolean;
    cancel: () => void;
    release: () => void;
};

export function emitSensitiveRequestDiagnostic(scope: "recruitment_list" | "recruitment_detail", outcome: "intentional_abort" | "unexpected_cancellation" | "stale_generation_rejection"): void {
    const runtime = globalThis as typeof globalThis & { __SJSG_E2E_DIAGNOSTIC__?: boolean };
    if (runtime.__SJSG_E2E_DIAGNOSTIC__ !== true || typeof window === "undefined") return;
    window.dispatchEvent(new CustomEvent("sjsg-sensitive-request-diagnostic", {
        detail: { scope, outcome },
    }));
}

export function isAuthorizationLoss(error: unknown): boolean {
    return axios.isAxiosError(error) && [401, 403, 404].includes(error.response?.status ?? 0);
}

export default function useSensitiveRequestScope(scopeKey: string) {
    const { user } = useAuth();
    const generation = useRef(0);
    const controllers = useRef(new Set<AbortController>());
    const objectUrls = useRef(new Set<string>());

    const clear = useCallback(() => {
        generation.current += 1;
        for (const controller of controllers.current) controller.abort();
        controllers.current.clear();
        for (const url of objectUrls.current) URL.revokeObjectURL(url);
        objectUrls.current.clear();
    }, []);

    useEffect(() => {
        clear();
        return clear;
    }, [clear, scopeKey, user?.id]);

    const begin = useCallback((): SensitiveRequest => {
        const controller = new AbortController();
        const requestGeneration = generation.current;
        controllers.current.add(controller);
        return {
            signal: controller.signal,
            isCurrent: () => !controller.signal.aborted && requestGeneration === generation.current,
            cancel: () => controller.abort(),
            release: () => controllers.current.delete(controller),
        };
    }, []);

    const createObjectUrl = useCallback((blob: Blob) => {
        const url = URL.createObjectURL(blob);
        objectUrls.current.add(url);
        return url;
    }, []);

    const revokeObjectUrl = useCallback((url: string) => {
        if (!objectUrls.current.delete(url)) return;
        URL.revokeObjectURL(url);
    }, []);

    return { begin, clear, createObjectUrl, revokeObjectUrl };
}
