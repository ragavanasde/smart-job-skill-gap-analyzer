import { Alert, Button, Card, CardContent, Divider, Stack, Typography } from "@mui/material";
import { useCallback, useEffect, useState } from "react";

import { createPrivacyRequest, downloadPrivacyArtifact, listPrivacyRequests, newPrivacyIdempotencyKey, type PrivacyRequest } from "../api/privacyApi";
import { EmptyState, ErrorState, LoadingState } from "../components/PageState";
import { useAuth } from "../contexts/AuthContext";
import useSensitiveRequestScope from "../hooks/useSensitiveRequestScope";

function stateLabel(row: PrivacyRequest) {
    if (row.request_kind === "DELETE_ACCOUNT" && row.state === "COMPLETED") return "Account access revoked; retained evidence is restricted by policy.";
    if (row.request_kind === "EXPORT" && row.artifact_state === "READY") return "Export is ready for its bounded private download window.";
    if (row.state === "FAILED_REVIEW") return "This request needs privacy review before it can continue.";
    return row.state.replaceAll("_", " ");
}

export default function Privacy() {
    const { user, expireSession } = useAuth();
    const { begin, clear, createObjectUrl, revokeObjectUrl } = useSensitiveRequestScope(`privacy:${user?.id ?? "signed-out"}`);
    const [requests, setRequests] = useState<PrivacyRequest[]>([]);
    const [loading, setLoading] = useState(true);
    const [busy, setBusy] = useState(false);
    const [error, setError] = useState("");
    const [message, setMessage] = useState("");

    const load = useCallback(async () => {
        const request = begin();
        setLoading(true);
        setError("");
        try {
            const rows = await listPrivacyRequests(request.signal);
            if (request.isCurrent()) setRequests(rows);
        } catch {
            if (request.isCurrent()) setError("Privacy requests could not be loaded. No data was assumed.");
        } finally {
            request.release();
            if (request.isCurrent()) setLoading(false);
        }
    }, [begin]);

    useEffect(() => {
        void load();
        return clear;
    }, [clear, load]);

    const requestExport = async () => {
        if (busy) return;
        const request = begin();
        setBusy(true);
        setError("");
        setMessage("");
        try {
            const created = await createPrivacyRequest("EXPORT", newPrivacyIdempotencyKey("EXPORT"), undefined, request.signal);
            if (request.isCurrent()) {
                setMessage(`Export request ${created.state.toLowerCase()}. It will be available only after verified private storage completes.`);
                await load();
            }
        } catch {
            if (request.isCurrent()) setError("Export request was not accepted. Complete recent authentication and try again.");
        } finally {
            request.release();
            if (request.isCurrent()) setBusy(false);
        }
    };

    const requestDeletion = async () => {
        if (busy || !window.confirm("Request account deletion? Access will be revoked immediately and financial/security evidence will be retained where required.")) return;
        const request = begin();
        setBusy(true);
        setError("");
        setMessage("");
        try {
            const created = await createPrivacyRequest("DELETE_ACCOUNT", newPrivacyIdempotencyKey("DELETE_ACCOUNT"), undefined, request.signal);
            if (request.isCurrent()) setMessage(`Deletion request ${created.state.toLowerCase()}. This session will be closed.`);
            expireSession();
        } catch {
            if (request.isCurrent()) setError("Deletion request was not accepted. Account access remains unchanged.");
        } finally {
            request.release();
            setBusy(false);
        }
    };

    const download = async (row: PrivacyRequest) => {
        if (!row.artifact_public_id || row.artifact_state !== "READY") return;
        const request = begin();
        setError("");
        try {
            const blob = await downloadPrivacyArtifact(row.artifact_public_id, request.signal);
            if (!request.isCurrent()) return;
            const url = createObjectUrl(blob);
            const anchor = document.createElement("a");
            anchor.href = url;
            anchor.download = "privacy-export.json";
            anchor.rel = "noopener noreferrer";
            anchor.click();
            window.setTimeout(() => revokeObjectUrl(url), 0);
        } catch {
            if (request.isCurrent()) setError("The private export could not be downloaded or failed its integrity check.");
        } finally {
            request.release();
        }
    };

    if (loading && requests.length === 0) return <LoadingState label="Loading privacy requests" />;

    return (
        <Stack component="section" aria-labelledby="privacy-heading" spacing={2.5} sx={{ width: "100%" }}>
            <div>
                <Typography id="privacy-heading" variant="h4" component="h1">Privacy and data</Typography>
                <Typography color="text.secondary">Export and account-deletion requests are owner-scoped, bounded and processed without external delivery.</Typography>
            </div>
            <Alert severity="info" role="status">Downloads use private storage, expire after the approved window and never include credentials, payment instruments or raw provider secrets.</Alert>
            {error && <ErrorState message={error} onRetry={() => void load()} />}
            {message && <Alert severity="success" role="status">{message}</Alert>}
            <Stack direction={{ xs: "column", sm: "row" }} spacing={1.5}>
                <Button variant="contained" onClick={() => void requestExport()} disabled={busy}>Request private export</Button>
                <Button variant="outlined" color="error" onClick={() => void requestDeletion()} disabled={busy}>Request account deletion</Button>
            </Stack>
            {requests.length === 0 ? (
                <EmptyState title="No privacy requests" description="Your account has no active or completed privacy requests." />
            ) : (
                <Stack component="ul" aria-label="Privacy request history" spacing={1.5} sx={{ listStyle: "none", p: 0, m: 0 }}>
                    {requests.map((row) => (
                        <Card component="li" key={row.public_id} variant="outlined">
                            <CardContent>
                                <Typography variant="h6" component="h2">{row.request_kind === "EXPORT" ? "Private data export" : "Account deletion"}</Typography>
                                <Typography>{stateLabel(row)}</Typography>
                                {row.artifact_state === "READY" && row.artifact_public_id && (
                                    <Button size="small" onClick={() => void download(row)} aria-label="Download private export">
                                        Download private export
                                    </Button>
                                )}
                                <Divider sx={{ my: 1 }} />
                                <Typography variant="body2" color="text.secondary">Request version {row.state_version}. Evidence remains server-authoritative.</Typography>
                            </CardContent>
                        </Card>
                    ))}
                </Stack>
            )}
        </Stack>
    );
}
