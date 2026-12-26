import {
    Alert,
    Box,
    Button,
    Card,
    CardContent,
    Chip,
    Divider,
    FormControl,
    InputLabel,
    MenuItem,
    Select,
    Stack,
    Typography,
} from "@mui/material";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import {
    cancelCandidate,
    cancelEmployer,
    checkoutCandidate,
    checkoutEmployer,
    getCandidateEntitlement,
    getOrganizationEntitlement,
    listSubscriptionPlans,
    newSubscriptionCommandKey,
    reconcileCandidate,
    reconcileEmployer,
    subscriptionErrorMessage,
    type SubscriptionCommand,
    type SubscriptionEntitlement,
    type SubscriptionPlan,
} from "../api/subscriptionApi";
import { listOrganizations, type OrganizationSummary } from "../api/organizationApi";
import { EmptyState, ErrorState, LoadingState } from "../components/PageState";
import { useAuth } from "../contexts/AuthContext";
import useSensitiveRequestScope from "../hooks/useSensitiveRequestScope";

type Audience = "CANDIDATE" | "EMPLOYER";

const OFFLINE_DISCLOSURE = "Offline demonstration only: no real charge is made, no payment instrument is accepted, and production payment providers and monetization are disabled.";

function formatAmount(plan: SubscriptionPlan) {
    if (plan.amount_minor === 0) return "Free";
    return `${plan.currency} ${(plan.amount_minor / 100).toLocaleString("en-IN")} / ${plan.interval === "YEAR" ? "year" : "month"}`;
}

function stateLabel(entitlement: SubscriptionEntitlement | null) {
    if (!entitlement) return "Not loaded";
    switch (entitlement.state) {
        case "FREE_BASELINE": return "Free baseline";
        case "ACTIVE": return "Premium active";
        case "CANCEL_AT_PERIOD_END": return "Cancels at period end";
        case "PAST_DUE": return "Past due — premium is unavailable";
        case "EXPIRED": return "Expired — free baseline restored";
        case "REVOKED": return "Revoked — free baseline restored";
        case "RECONCILIATION_REQUIRED": return "Reconciliation required — premium is unavailable";
        default: return entitlement.state;
    }
}

function stateSeverity(entitlement: SubscriptionEntitlement | null): "success" | "info" | "warning" | "error" {
    if (!entitlement || entitlement.state === "FREE_BASELINE") return "info";
    if (entitlement.state === "ACTIVE" || entitlement.state === "CANCEL_AT_PERIOD_END") return "success";
    if (entitlement.state === "RECONCILIATION_REQUIRED" || entitlement.state === "REVOKED") return "error";
    return "warning";
}

function errorText(error: unknown) {
    return subscriptionErrorMessage(error, "Billing data could not be loaded. No premium access was assumed.");
}

export default function Subscription() {
    const { user } = useAuth();
    const scopeKey = String(user?.id ?? "signed-out");
    const { begin, clear } = useSensitiveRequestScope(`subscription:${scopeKey}`);
    const [plans, setPlans] = useState<SubscriptionPlan[]>([]);
    const [organizations, setOrganizations] = useState<OrganizationSummary[]>([]);
    const [organizationId, setOrganizationId] = useState("");
    const [candidateEntitlement, setCandidateEntitlement] = useState<SubscriptionEntitlement | null>(null);
    const [organizationEntitlement, setOrganizationEntitlement] = useState<SubscriptionEntitlement | null>(null);
    const [audience, setAudience] = useState<Audience>("CANDIDATE");
    const [loading, setLoading] = useState(true);
    const [busy, setBusy] = useState(false);
    const [error, setError] = useState("");
    const [message, setMessage] = useState("");
    const [lastCommand, setLastCommand] = useState<SubscriptionCommand | null>(null);
    const commandKey = useRef<string | null>(null);
    const previousAudience = useRef<Audience>(audience);
    const previousScopeKey = useRef(scopeKey);

    const selectedOrganization = useMemo(
        () => organizations.find((item) => item.public_id === organizationId) ?? null,
        [organizationId, organizations],
    );
    const entitlement = audience === "CANDIDATE" ? candidateEntitlement : organizationEntitlement;
    const audiencePlans = plans.filter((plan) => plan.audience === audience && plan.active);
    const hasPremium = entitlement?.tier === "PREMIUM";
    const mutationPending = lastCommand !== null && ["CREATED", "PROVIDER_REQUESTED", "UNKNOWN"].includes(lastCommand.command_state);
    const canEmployerMutate = selectedOrganization?.role === "OWNER" && selectedOrganization.lifecycle_status === "ACTIVE" && selectedOrganization.verification_status === "VERIFIED";
    const canMutate = audience === "CANDIDATE" || canEmployerMutate;

    const load = useCallback(async () => {
        const request = begin();
        setLoading(true);
        setError("");
        setMessage("");
        setLastCommand(null);
        try {
            const [nextPlans, nextCandidate, nextOrganizations] = await Promise.all([
                listSubscriptionPlans(undefined, request.signal),
                getCandidateEntitlement(request.signal),
                listOrganizations(request.signal).catch(() => [] as OrganizationSummary[]),
            ]);
            if (!request.isCurrent()) return;
            setPlans(nextPlans);
            setCandidateEntitlement(nextCandidate);
            setOrganizations(nextOrganizations);
            const nextOrganization = nextOrganizations.find((item) => item.role === "OWNER") ?? nextOrganizations[0];
            setOrganizationId((current) => current || nextOrganization?.public_id || "");
        } catch (loadError) {
            if (request.isCurrent()) setError(errorText(loadError));
        } finally {
            request.release();
            if (request.isCurrent()) setLoading(false);
        }
    }, [begin]);

    useEffect(() => { void load(); }, [load]);

    useEffect(() => {
        if (previousScopeKey.current === scopeKey) return;
        previousScopeKey.current = scopeKey;
        clear();
        commandKey.current = null;
        setPlans([]);
        setOrganizations([]);
        setOrganizationId("");
        setCandidateEntitlement(null);
        setOrganizationEntitlement(null);
        setLastCommand(null);
        setError("");
        setMessage("");
        setLoading(true);
        void load();
    }, [clear, load, scopeKey]);

    useEffect(() => {
        // Changing billing context invalidates any in-flight request from the
        // previous context. The initial candidate context must not clear the
        // page-load request before it can render the billing surface.
        if (previousAudience.current !== audience) clear();
        previousAudience.current = audience;
    }, [audience, clear]);

    useEffect(() => {
        commandKey.current = null;
        setLastCommand(null);
        if (audience !== "EMPLOYER" || !organizationId) {
            setOrganizationEntitlement(null);
            return;
        }
        const request = begin();
        setOrganizationEntitlement(null);
        setError("");
        getOrganizationEntitlement(organizationId, request.signal)
            .then((result) => { if (request.isCurrent()) setOrganizationEntitlement(result); })
            .catch((loadError) => { if (request.isCurrent()) setError(errorText(loadError)); })
            .finally(() => request.release());
        return () => {
            request.cancel();
            request.release();
        };
    }, [audience, begin, clear, organizationId]);

    const runMutation = useCallback(async (operation: "checkout" | "cancel" | "reconcile", plan?: SubscriptionPlan) => {
        if (busy || !canMutate || (audience === "EMPLOYER" && !organizationId)) return;
        const current = audience === "CANDIDATE" ? candidateEntitlement : organizationEntitlement;
        if (operation === "checkout" && !plan) return;
        if (operation !== "checkout" && (!current?.subscription_public_id || !current.state_version)) return;
        const key = commandKey.current ?? newSubscriptionCommandKey(operation);
        commandKey.current = key;
        const request = begin();
        setBusy(true);
        setError("");
        setMessage("");
        try {
            let result: SubscriptionCommand;
            if (operation === "checkout") {
                const payload = { plan_public_id: plan!.public_id, idempotency_key: key, expected_version: current?.state_version ?? null };
                result = audience === "CANDIDATE" ? await checkoutCandidate(payload, request.signal) : await checkoutEmployer(organizationId, payload, request.signal);
            } else if (operation === "cancel") {
                const payload = { expected_state_version: current!.state_version!, idempotency_key: key };
                result = audience === "CANDIDATE" ? await cancelCandidate(current!.subscription_public_id!, payload, request.signal) : await cancelEmployer(organizationId, current!.subscription_public_id!, payload, request.signal);
            } else {
                const payload = { idempotency_key: key };
                result = audience === "CANDIDATE" ? await reconcileCandidate(current!.subscription_public_id!, payload, request.signal) : await reconcileEmployer(organizationId, current!.subscription_public_id!, payload, request.signal);
            }
            if (!request.isCurrent()) return;
            setLastCommand(result);
            commandKey.current = null;
            setMessage(result.command_state === "UNKNOWN" ? "The payment operation has an ambiguous result. Premium remains unavailable until authorized reconciliation succeeds." : result.subscription_state === "RECONCILIATION_REQUIRED" ? "Reconciliation is required. Premium remains unavailable." : result.command_state === "FAILED" ? "The offline payment command failed. Premium remains unavailable." : result.command_state === "SUCCEEDED" ? "The command was accepted; entitlement is refreshed from the server." : "The command is pending provider confirmation; no premium access was granted.");
            await load();
        } catch (mutationError) {
            if (request.isCurrent()) setError(errorText(mutationError));
        } finally {
            request.release();
            if (request.isCurrent()) setBusy(false);
        }
    }, [audience, begin, busy, canMutate, candidateEntitlement, load, organizationEntitlement, organizationId]);

    if (loading && plans.length === 0) return <LoadingState label="Loading subscription and entitlement" />;

    return (
        <Stack component="section" aria-labelledby="subscription-heading" spacing={2.5} sx={{ width: "100%" }}>
            <Box>
                <Typography id="subscription-heading" variant="h4" component="h1">Subscription and billing</Typography>
                <Typography color="text.secondary">Server-controlled plans and entitlement status. Free core workflows remain available.</Typography>
            </Box>
            <Alert severity="info" role="status">{OFFLINE_DISCLOSURE}</Alert>
            {error && <ErrorState message={error} onRetry={() => void load()} />}
            {message && <Alert severity="info" role="status">{message}</Alert>}
            <FormControl sx={{ maxWidth: 420 }}>
                <InputLabel id="billing-audience-label">Billing context</InputLabel>
                <Select labelId="billing-audience-label" label="Billing context" value={audience} onChange={(event) => { setAudience(event.target.value as Audience); setMessage(""); setLastCommand(null); }}>
                    <MenuItem value="CANDIDATE">Candidate account</MenuItem>
                    {organizations.length > 0 && <MenuItem value="EMPLOYER">Employer organization</MenuItem>}
                </Select>
            </FormControl>
            {audience === "EMPLOYER" && organizations.length > 0 && (
                <FormControl sx={{ maxWidth: 520 }}>
                    <InputLabel id="billing-organization-label">Organization</InputLabel>
                    <Select labelId="billing-organization-label" label="Organization" value={organizationId} onChange={(event) => setOrganizationId(event.target.value)}>
                        {organizations.map((organization) => <MenuItem key={organization.public_id} value={organization.public_id}>{organization.display_name} ({organization.role})</MenuItem>)}
                    </Select>
                </FormControl>
            )}
            {audience === "EMPLOYER" && organizations.length === 0 && <EmptyState title="No employer billing context" description="An active organization membership is required. Billing authorization remains server-side and requires an OWNER with recent TOTP." />}
            <Alert severity={stateSeverity(entitlement)} role="status">
                <strong>{stateLabel(entitlement)}</strong>
                {entitlement?.period_end && ` — current period ends ${new Date(entitlement.period_end).toLocaleDateString("en-IN")}.`}
            </Alert>
            {entitlement?.state === "RECONCILIATION_REQUIRED" && entitlement.subscription_public_id && (
                <Button variant="outlined" onClick={() => void runMutation("reconcile")} disabled={busy || !canMutate}>Reconcile billing state</Button>
            )}
            {audiencePlans.length === 0 ? (
                <EmptyState title="No active plans" description="The server catalog has no active plans for this audience. Premium access is not assumed." />
            ) : (
                <Box component="div" role="list" aria-label={`${audience.toLowerCase()} subscription plans`} sx={{ display: "grid", gridTemplateColumns: { xs: "1fr", sm: "repeat(2, minmax(0, 1fr))" }, gap: 2 }}>
                    {audiencePlans.map((plan) => {
                        const selected = plan.tier === "FREE" && entitlement?.tier === "FREE" && entitlement.state === "FREE_BASELINE";
                        return (
                            <Card key={plan.public_id} role="listitem" variant="outlined" sx={{ height: "100%" }}>
                                <CardContent sx={{ display: "flex", flexDirection: "column", gap: 1.5, height: "100%", boxSizing: "border-box" }}>
                                    <Stack direction="row" spacing={1} alignItems="center" justifyContent="space-between">
                                        <Typography variant="h6" component="h2">{plan.tier === "PREMIUM" ? "Premium" : "Free"}</Typography>
                                        <Chip label={plan.interval} size="small" color={plan.tier === "PREMIUM" ? "primary" : "default"} />
                                    </Stack>
                                    {/* A price is card metadata, not a document heading. Keeping the visual h5
                                        variant while rendering a paragraph prevents a Free plan title and
                                        its Free price from becoming duplicate accessible headings. */}
                                    <Typography variant="h5" component="p">{formatAmount(plan)}</Typography>
                                    <Divider />
                                    <Stack component="ul" spacing={0.5} sx={{ pl: 2, flexGrow: 1 }}>
                                        {plan.feature_keys.map((feature) => <Typography component="li" key={feature} variant="body2">{feature.replaceAll("_", " ")}</Typography>)}
                                    </Stack>
                                    {selected && <Chip label="Current server entitlement" color="success" variant="outlined" />}
                                    {plan.tier === "PREMIUM" && !selected && !hasPremium && (
                                        <Button variant="contained" onClick={() => void runMutation("checkout", plan)} disabled={busy || mutationPending || !canMutate} aria-label={`Start offline checkout for ${plan.interval.toLowerCase()} premium plan`}>Start offline checkout</Button>
                                    )}
                                </CardContent>
                            </Card>
                        );
                    })}
                </Box>
            )}
            {hasPremium && entitlement?.subscription_public_id && (entitlement.state === "ACTIVE" || entitlement.state === "CANCEL_AT_PERIOD_END") && (
                <Button variant="outlined" color="warning" onClick={() => void runMutation("cancel")} disabled={busy || mutationPending || !canMutate}>Cancel at period end</Button>
            )}
            {audience === "EMPLOYER" && !canEmployerMutate && organizations.length > 0 && <Alert severity="warning">Only an active, verified organization OWNER with a recent TOTP-authenticated session can change employer billing. The backend remains authoritative.</Alert>}
            {lastCommand && <Typography component="p" variant="body2" color="text.secondary">Command state: {lastCommand.command_state}. Premium is granted only after a confirmed entitlement read.</Typography>}
        </Stack>
    );
}
