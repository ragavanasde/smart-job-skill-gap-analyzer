import api, { getSessionCsrfToken } from "./api";

export type SubscriptionAudience = "CANDIDATE" | "EMPLOYER";
export type SubscriptionTier = "FREE" | "PREMIUM";
export type SubscriptionInterval = "MONTH" | "YEAR";
export type SubscriptionState =
    | "FREE_BASELINE"
    | "ACTIVE"
    | "PAST_DUE"
    | "CANCEL_AT_PERIOD_END"
    | "EXPIRED"
    | "REVOKED"
    | "RECONCILIATION_REQUIRED";
export type SubscriptionCommandState =
    | "CREATED"
    | "PROVIDER_REQUESTED"
    | "SUCCEEDED"
    | "FAILED"
    | "UNKNOWN";

export type SubscriptionPlan = {
    public_id: string;
    audience: SubscriptionAudience;
    tier: SubscriptionTier;
    interval: SubscriptionInterval;
    currency: "INR";
    amount_minor: number;
    version: number;
    feature_keys: string[];
    active: boolean;
};

export type SubscriptionEntitlement = {
    audience: SubscriptionAudience;
    tier: SubscriptionTier;
    state: SubscriptionState;
    features: string[];
    period_start: string | null;
    period_end: string | null;
    cancel_at_period_end: boolean;
    subscription_public_id: string | null;
    state_version: number | null;
    organization_public_id?: string;
};

export type SubscriptionCheckoutPayload = {
    plan_public_id: string;
    idempotency_key: string;
    expected_version?: number | null;
};

export type SubscriptionCancellationPayload = {
    expected_state_version: number;
    idempotency_key: string;
};

export type SubscriptionReconciliationPayload = { idempotency_key: string };

export type RazorpayCheckoutVerificationPayload = {
    razorpay_payment_id: string;
    razorpay_subscription_id: string;
    razorpay_signature: string;
};

export type RazorpayCheckoutVerification = {
    verified: boolean;
    awaiting_capture: boolean;
    message: "Authorization verified; premium remains unavailable until capture webhook";
};

export type SubscriptionCommand = {
    command_public_id: string;
    operation: "CHECKOUT" | "CANCEL";
    command_state: SubscriptionCommandState;
    subscription_public_id: string;
    subscription_state: Exclude<SubscriptionState, "FREE_BASELINE"> | "PENDING";
    subscription_state_version: number;
    provider_reference: string | null;
    replayed: boolean;
};

async function mutationConfig(signal?: AbortSignal) {
    return {
        signal,
        headers: { "X-CSRF-Token": await getSessionCsrfToken() },
    };
}

export function listSubscriptionPlans(audience?: SubscriptionAudience, signal?: AbortSignal) {
    const params = audience ? { audience } : undefined;
    return api.get<SubscriptionPlan[]>("/subscriptions/plans", { params, signal }).then(({ data }) => data);
}

export function getCandidateEntitlement(signal?: AbortSignal) {
    return api.get<SubscriptionEntitlement>("/subscriptions/me", { signal }).then(({ data }) => data);
}

export function getOrganizationEntitlement(organizationId: string, signal?: AbortSignal) {
    return api.get<SubscriptionEntitlement>(`/organizations/${encodeURIComponent(organizationId)}/subscription`, { signal }).then(({ data }) => data);
}

export async function checkoutCandidate(payload: SubscriptionCheckoutPayload, signal?: AbortSignal) {
    const { data } = await api.post<SubscriptionCommand>("/subscriptions/checkout", payload, await mutationConfig(signal));
    return data;
}

export async function checkoutEmployer(organizationId: string, payload: SubscriptionCheckoutPayload, signal?: AbortSignal) {
    const { data } = await api.post<SubscriptionCommand>(`/organizations/${encodeURIComponent(organizationId)}/subscription/checkout`, payload, await mutationConfig(signal));
    return data;
}

export async function verifyCandidateRazorpayCheckout(subscriptionId: string, payload: RazorpayCheckoutVerificationPayload, signal?: AbortSignal) {
    const { data } = await api.post<RazorpayCheckoutVerification>(`/subscriptions/${encodeURIComponent(subscriptionId)}/razorpay/verify`, payload, await mutationConfig(signal));
    return data;
}

export async function verifyEmployerRazorpayCheckout(organizationId: string, subscriptionId: string, payload: RazorpayCheckoutVerificationPayload, signal?: AbortSignal) {
    const { data } = await api.post<RazorpayCheckoutVerification>(`/organizations/${encodeURIComponent(organizationId)}/subscription/${encodeURIComponent(subscriptionId)}/razorpay/verify`, payload, await mutationConfig(signal));
    return data;
}

export async function cancelCandidate(subscriptionId: string, payload: SubscriptionCancellationPayload, signal?: AbortSignal) {
    const { data } = await api.post<SubscriptionCommand>(`/subscriptions/${encodeURIComponent(subscriptionId)}/cancel`, payload, await mutationConfig(signal));
    return data;
}

export async function cancelEmployer(organizationId: string, subscriptionId: string, payload: SubscriptionCancellationPayload, signal?: AbortSignal) {
    const { data } = await api.post<SubscriptionCommand>(`/organizations/${encodeURIComponent(organizationId)}/subscription/${encodeURIComponent(subscriptionId)}/cancel`, payload, await mutationConfig(signal));
    return data;
}

export async function reconcileCandidate(subscriptionId: string, payload: SubscriptionReconciliationPayload, signal?: AbortSignal) {
    const { data } = await api.post<SubscriptionCommand>(`/subscriptions/${encodeURIComponent(subscriptionId)}/reconcile`, payload, await mutationConfig(signal));
    return data;
}

export async function reconcileEmployer(organizationId: string, subscriptionId: string, payload: SubscriptionReconciliationPayload, signal?: AbortSignal) {
    const { data } = await api.post<SubscriptionCommand>(`/organizations/${encodeURIComponent(organizationId)}/subscription/${encodeURIComponent(subscriptionId)}/reconcile`, payload, await mutationConfig(signal));
    return data;
}

export function newSubscriptionCommandKey(operation: string): string {
    return `r124-${operation.toLowerCase()}-${crypto.randomUUID()}`;
}

export function subscriptionErrorMessage(error: unknown, fallback: string): string {
    const status = (error as { response?: { status?: number } })?.response?.status;
    if (status === 401 || status === 403) return "Billing authorization is unavailable. Sign in again and complete the required recent TOTP step-up.";
    if (status === 409) return "Billing state changed. Reload before trying again; no automatic retry was made.";
    if (status === 422) return "The selected plan or billing command is not valid.";
    return fallback;
}
