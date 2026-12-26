import { useCallback, useEffect, useMemo, useState } from "react";
import {
    Alert,
    Box,
    Button,
    Card,
    CardContent,
    Checkbox,
    Chip,
    Dialog,
    DialogActions,
    DialogContent,
    DialogTitle,
    FormControl,
    FormControlLabel,
    InputLabel,
    MenuItem,
    Select,
    Stack,
    TextField,
    Typography,
} from "@mui/material";
import axios from "axios";

import {
    correctCredential,
    createCredential,
    getCredential,
    listCredentials,
    newCredentialCommandKey,
    requestCredentialReview,
    resubmitCredential,
    withdrawCredential,
    type Credential,
    type CredentialCorrectionPayload,
    type CredentialCreatePayload,
    type CredentialKind,
    type CredentialResubmissionPayload,
    type CredentialReviewRequestPayload,
    type CredentialWithdrawalPayload,
} from "../api/credentialApi";
import { useAuth } from "../contexts/AuthContext";
import useSensitiveRequestScope, { isAuthorizationLoss } from "../hooks/useSensitiveRequestScope";
import { ErrorState, LoadingState } from "../components/PageState";
import { safeExternalUrl } from "../utils/externalUrl";

type EditorMode = "create" | "edit" | "resubmit";
type ActionMode = "review" | "withdraw";

function messageFor(error: unknown, fallback: string) {
    if (axios.isAxiosError(error)) {
        const detail = error.response?.data?.detail;
        if (typeof detail === "string" && detail) return detail;
        if (error.response?.status === 409) return "The credential changed. Reload it and review the current state before retrying.";
        if (error.response?.status === 403) return "This action is not authorized in the current session.";
    }
    return fallback;
}

function statusText(credential: Credential) {
    switch (credential.status) {
        case "VERIFIED_MANUAL": return "Manually reviewed; issuer authenticity is not confirmed.";
        case "PENDING_REVIEW": return "Awaiting manual review. It is not verified yet.";
        case "SELF_REPORTED": return "Self-reported by you.";
        case "EXPIRED": return "Expired; submit a new claim if appropriate.";
        case "REVOKED": return "Revoked by an administrator.";
        case "REJECTED": return "Rejected after manual review; you may resubmit.";
        case "WITHDRAWN": return "Withdrawn; current evidence is no longer disclosed.";
        default: return credential.status;
    }
}

function emptyForm(credential?: Credential) {
    return {
        credential_kind: credential?.credential_kind || "COURSE_CERTIFICATE" as CredentialKind,
        title: credential?.title || "",
        issuer: credential?.issuer || "",
        skill_keys: credential?.skill_keys.join(", ") || "",
        evidence_url: credential?.evidence_url || "",
        earned_at: credential?.earned_at || "",
        expires_at: credential?.expires_at || "",
    };
}

function formError(error: unknown) {
    return messageFor(error, "Credential mutation failed. No changes were saved.");
}

function CredentialEditor({
    open,
    mode,
    credential,
    onClose,
    onSave,
}: {
    open: boolean;
    mode: EditorMode;
    credential: Credential | null;
    onClose: () => void;
    onSave: (payload: CredentialCreatePayload | CredentialCorrectionPayload | CredentialResubmissionPayload) => Promise<void>;
}) {
    const [form, setForm] = useState(emptyForm(credential || undefined));
    const [commandKey, setCommandKey] = useState(() => newCredentialCommandKey(mode));
    const [saving, setSaving] = useState(false);
    const [error, setError] = useState<string | null>(null);

    useEffect(() => {
        if (!open) return;
        setForm(emptyForm(credential || undefined));
        setCommandKey(newCredentialCommandKey(mode));
        setError(null);
    }, [credential, mode, open]);

    const update = (field: keyof ReturnType<typeof emptyForm>, value: string) => setForm((current) => ({ ...current, [field]: value }));
    const submit = async (event: React.FormEvent) => {
        event.preventDefault();
        setSaving(true);
        setError(null);
        const shared = {
            title: form.title.trim(),
            issuer: form.issuer.trim(),
            skill_keys: form.skill_keys.split(",").map((item) => item.trim()).filter(Boolean),
            evidence_url: form.evidence_url.trim() || null,
            earned_at: form.earned_at || null,
            expires_at: form.expires_at || null,
            idempotency_key: commandKey,
        };
        try {
            if (mode === "create" || mode === "resubmit") {
                await onSave({ credential_kind: form.credential_kind, ...shared, idempotency_key: commandKey });
            } else if (credential) {
                await onSave({
                    ...shared,
                    idempotency_key: commandKey,
                    expected_version: credential.state_version,
                });
            }
        } catch (caught) {
            setError(formError(caught));
        } finally {
            setSaving(false);
        }
    };

    const title = mode === "create" ? "Add credential claim" : mode === "resubmit" ? "Resubmit credential claim" : "Correct self-reported credential";
    return (
        <Dialog open={open} onClose={saving ? undefined : onClose} fullWidth maxWidth="sm">
            <DialogTitle>{title}</DialogTitle>
            <Box component="form" onSubmit={submit}>
                <DialogContent>
                    <Stack spacing={2} sx={{ pt: 1 }}>
                        <Alert severity="info">Claims are self-reported until an authorized administrator completes manual review. Manual review does not prove issuer authenticity.</Alert>
                        {error && <Alert severity="error" role="alert">{error}</Alert>}
                        <FormControl fullWidth required>
                            <InputLabel id="credential-kind-label">Credential type</InputLabel>
                            <Select labelId="credential-kind-label" label="Credential type" value={form.credential_kind} onChange={(event) => update("credential_kind", event.target.value)}>
                                <MenuItem value="COURSE_CERTIFICATE">Course certificate</MenuItem>
                                <MenuItem value="PROFESSIONAL_CERTIFICATION">Professional certification</MenuItem>
                                <MenuItem value="PRACTICAL_PROJECT">Practical project</MenuItem>
                                <MenuItem value="ACADEMIC_CREDENTIAL">Academic credential</MenuItem>
                            </Select>
                        </FormControl>
                        <TextField label="Credential title" value={form.title} onChange={(event) => update("title", event.target.value)} required inputProps={{ maxLength: 200 }} />
                        <TextField label="Issuer" value={form.issuer} onChange={(event) => update("issuer", event.target.value)} required inputProps={{ maxLength: 200 }} />
                        <TextField label="Skills (comma separated)" value={form.skill_keys} onChange={(event) => update("skill_keys", event.target.value)} inputProps={{ maxLength: 1200 }} />
                        <TextField label="Evidence URL (approved HTTPS only)" value={form.evidence_url} onChange={(event) => update("evidence_url", event.target.value)} inputProps={{ maxLength: 500 }} helperText="The server validates this destination locally and never fetches it." />
                        <Stack direction={{ xs: "column", sm: "row" }} spacing={2}>
                            <TextField fullWidth type="date" label="Earned date" value={form.earned_at} onChange={(event) => update("earned_at", event.target.value)} InputLabelProps={{ shrink: true }} />
                            <TextField fullWidth type="date" label="Expiry date" value={form.expires_at} onChange={(event) => update("expires_at", event.target.value)} InputLabelProps={{ shrink: true }} />
                        </Stack>
                    </Stack>
                </DialogContent>
                <DialogActions>
                    <Button onClick={onClose} disabled={saving}>Cancel</Button>
                    <Button type="submit" variant="contained" disabled={saving}>{saving ? "Saving…" : "Save"}</Button>
                </DialogActions>
            </Box>
        </Dialog>
    );
}

function CredentialActionDialog({
    open,
    mode,
    credential,
    onClose,
    onSubmit,
}: {
    open: boolean;
    mode: ActionMode;
    credential: Credential | null;
    onClose: () => void;
    onSubmit: (payload: CredentialReviewRequestPayload | CredentialWithdrawalPayload) => Promise<void>;
}) {
    const [scope, setScope] = useState<string[]>(["ISSUER_PAGE"]);
    const [commandKey, setCommandKey] = useState(() => newCredentialCommandKey(mode));
    const [busy, setBusy] = useState(false);
    const [error, setError] = useState<string | null>(null);

    useEffect(() => {
        if (!open) return;
        setScope(["ISSUER_PAGE"]);
        setCommandKey(newCredentialCommandKey(mode));
        setError(null);
    }, [mode, open]);

    const submit = async () => {
        if (!credential) return;
        setBusy(true);
        setError(null);
        try {
            if (mode === "review") {
                await onSubmit({ expected_version: credential.state_version, idempotency_key: commandKey, evidence_scope: scope as CredentialReviewRequestPayload["evidence_scope"] });
            } else {
                await onSubmit({ expected_version: credential.state_version, idempotency_key: commandKey });
            }
        } catch (caught) {
            setError(formError(caught));
        } finally {
            setBusy(false);
        }
    };

    return (
        <Dialog open={open} onClose={busy ? undefined : onClose} fullWidth maxWidth="xs">
            <DialogTitle>{mode === "review" ? "Request manual review" : "Withdraw credential claim"}</DialogTitle>
            <DialogContent>
                <Stack spacing={2} sx={{ pt: 1 }}>
                    {mode === "review" ? (
                        <>
                            <Typography>Choose the bounded evidence areas an administrator may review. This request does not verify the issuer.</Typography>
                            {(["ISSUER_PAGE", "CERTIFICATE_METADATA", "CANDIDATE_ATTESTATION"] as const).map((item) => <FormControlLabel key={item} control={<Checkbox checked={scope.includes(item)} onChange={(event) => setScope((current) => event.target.checked ? [...current, item] : current.filter((value) => value !== item))} />} label={item.replaceAll("_", " ")} />)}
                        </>
                    ) : <Alert severity="warning">Withdrawal immediately removes the current evidence URL from disclosure. Immutable audit evidence retains only a digest.</Alert>}
                    {error && <Alert severity="error" role="alert">{error}</Alert>}
                </Stack>
            </DialogContent>
            <DialogActions>
                <Button onClick={onClose} disabled={busy}>Cancel</Button>
                <Button variant="contained" color={mode === "withdraw" ? "warning" : "primary"} onClick={() => void submit()} disabled={busy || (mode === "review" && scope.length === 0)}>{busy ? "Saving…" : mode === "review" ? "Request review" : "Withdraw"}</Button>
            </DialogActions>
        </Dialog>
    );
}

export default function Credentials() {
    const { user } = useAuth();
    const [credentials, setCredentials] = useState<Credential[]>([]);
    const [selected, setSelected] = useState<Credential | null>(null);
    const [editor, setEditor] = useState<{ mode: EditorMode; credential: Credential | null } | null>(null);
    const [action, setAction] = useState<{ mode: ActionMode; credential: Credential } | null>(null);
    const [loading, setLoading] = useState(true);
    const [error, setError] = useState<string | null>(null);
    const [message, setMessage] = useState<string | null>(null);
    const scopeKey = String(user?.id ?? "signed-out");
    const { begin } = useSensitiveRequestScope(`credentials:${scopeKey}`);

    useEffect(() => {
        setCredentials([]);
        setSelected(null);
        setEditor(null);
        setAction(null);
        setMessage(null);
        setError(null);
        setLoading(true);
    }, [scopeKey]);

    const load = useCallback(async () => {
        const request = begin();
        setLoading(true);
        setError(null);
        try {
            const result = await listCredentials(request.signal);
            if (!request.isCurrent()) return;
            setCredentials(result);
        } catch (caught) {
            if (!request.isCurrent() || axios.isCancel(caught)) return;
            if (isAuthorizationLoss(caught)) {
                setCredentials([]);
                setSelected(null);
                setEditor(null);
                setAction(null);
            }
            setError(messageFor(caught, "Unable to load your credentials."));
        } finally {
            request.release();
            if (request.isCurrent()) setLoading(false);
        }
    }, [begin]);

    useEffect(() => { void load(); }, [load, scopeKey]);

    const save = useCallback(async (operation: (signal: AbortSignal) => Promise<Credential>) => {
        const request = begin();
        try {
            const result = await operation(request.signal);
            if (!request.isCurrent()) return;
            setCredentials((current) => {
                const remaining = current.filter((item) => item.public_id !== result.public_id);
                return [result, ...remaining];
            });
            setSelected(result);
            setEditor(null);
            setAction(null);
            setMessage("Credential state saved.");
        } catch (caught) {
            if (request.isCurrent() && isAuthorizationLoss(caught)) {
                setCredentials([]);
                setSelected(null);
                setEditor(null);
                setAction(null);
            }
            throw caught;
        } finally {
            request.release();
        }
    }, [begin]);

    const editorSave = async (payload: CredentialCreatePayload | CredentialCorrectionPayload | CredentialResubmissionPayload) => {
        if (!editor) return;
        await save((signal) => editor.mode === "create"
            ? createCredential(payload as CredentialCreatePayload, signal)
            : editor.mode === "edit"
                ? correctCredential(editor.credential!.public_id, payload as CredentialCorrectionPayload, signal)
                : resubmitCredential(editor.credential!.public_id, payload as CredentialResubmissionPayload, signal));
    };

    const actionSave = async (payload: CredentialReviewRequestPayload | CredentialWithdrawalPayload) => {
        if (!action) return;
        await save((signal) => action.mode === "review"
            ? requestCredentialReview(action.credential.public_id, payload as CredentialReviewRequestPayload, signal)
            : withdrawCredential(action.credential.public_id, payload as CredentialWithdrawalPayload, signal));
    };

    const sorted = useMemo(() => [...credentials].sort((a, b) => b.updated_at.localeCompare(a.updated_at)), [credentials]);

    if (user?.role !== "user") return <Alert severity="info">Candidate credential tracking is available only to candidate accounts.</Alert>;
    if (loading && !credentials.length) return <LoadingState label="Loading your credential claims" />;
    if (error && !credentials.length) return <ErrorState message={error} onRetry={() => void load()} />;

    return (
        <Stack spacing={3}>
            <Box>
                <Typography variant="h4" fontWeight={700}>My credentials</Typography>
                <Typography color="text.secondary" sx={{ mt: 0.5 }}>Track self-reported claims and bounded manual review without exposing them to employers.</Typography>
            </Box>
            {message && <Alert severity="success" role="status" onClose={() => setMessage(null)}>{message}</Alert>}
            {error && <Alert severity="error" role="alert" onClose={() => setError(null)}>{error}</Alert>}
            <Button variant="contained" sx={{ alignSelf: "flex-start" }} onClick={() => setEditor({ mode: "create", credential: null })}>Add credential claim</Button>
            {!sorted.length && <Card><CardContent><Typography>No credential claims yet. Add a self-reported claim when you have evidence to track.</Typography></CardContent></Card>}
            {sorted.map((credential) => (
                <Card key={credential.public_id} component="article">
                    <CardContent>
                        <Stack spacing={1.5}>
                            <Stack direction={{ xs: "column", sm: "row" }} justifyContent="space-between" gap={1}>
                                <Box>
                                    <Typography variant="h6">{credential.title}</Typography>
                                    <Typography color="text.secondary">{credential.issuer} · {credential.credential_kind.replaceAll("_", " ")}</Typography>
                                </Box>
                                <Chip label={credential.status.replaceAll("_", " ")} color={credential.status === "VERIFIED_MANUAL" ? "success" : credential.status === "REJECTED" || credential.status === "REVOKED" ? "error" : "default"} />
                            </Stack>
                            <Typography>{statusText(credential)}</Typography>
                            <Typography variant="body2" color="text.secondary">Version {credential.state_version}{credential.expires_at ? ` · Expires ${credential.expires_at}` : ""}</Typography>
                            {credential.evidence_url && safeExternalUrl(credential.evidence_url) && <Typography component="a" href={safeExternalUrl(credential.evidence_url) || undefined} target="_blank" rel="noopener noreferrer">Open current evidence link</Typography>}
                            <Stack direction="row" flexWrap="wrap" useFlexGap spacing={1}>
                                <Button size="small" variant="outlined" onClick={() => {
                                    const request = begin();
                                    void getCredential(credential.public_id, request.signal)
                                        .then((result) => { if (request.isCurrent()) setSelected(result); })
                                        .catch((caught) => { if (request.isCurrent() && !axios.isCancel(caught)) setError("Unable to refresh credential details."); })
                                        .finally(() => request.release());
                                }}>View details</Button>
                                {credential.status === "SELF_REPORTED" && <Button size="small" onClick={() => setEditor({ mode: "edit", credential })}>Correct claim</Button>}
                                {(credential.status === "SELF_REPORTED" || credential.status === "VERIFIED_MANUAL" || credential.status === "PENDING_REVIEW") && <Button size="small" color="warning" onClick={() => setAction({ mode: "withdraw", credential })}>Withdraw</Button>}
                                {credential.status === "SELF_REPORTED" && <Button size="small" onClick={() => setAction({ mode: "review", credential })}>Request review</Button>}
                                {credential.status === "REJECTED" || credential.status === "EXPIRED" || credential.status === "REVOKED" || credential.status === "WITHDRAWN" ? <Button size="small" onClick={() => setEditor({ mode: "resubmit", credential })}>Resubmit</Button> : null}
                            </Stack>
                        </Stack>
                    </CardContent>
                </Card>
            ))}
            <Dialog open={selected !== null} onClose={() => setSelected(null)} fullWidth maxWidth="sm">
                <DialogTitle>Credential details</DialogTitle>
                <DialogContent>
                    {selected && <Stack spacing={1} sx={{ pt: 1 }}><Typography><strong>{selected.title}</strong> · {selected.issuer}</Typography><Typography>Status: {statusText(selected)}</Typography><Typography>Verification mode: {selected.verification_mode === "MANUAL_EVIDENCE_REVIEW" ? "Manual evidence review (not issuer-confirmed)" : "Self-reported"}</Typography><Typography>Skills: {selected.skill_keys.join(", ") || "None recorded"}</Typography><Typography>State version: {selected.state_version}</Typography></Stack>}
                </DialogContent>
                <DialogActions><Button onClick={() => setSelected(null)}>Close</Button></DialogActions>
            </Dialog>
            <CredentialEditor open={editor !== null} mode={editor?.mode || "create"} credential={editor?.credential || null} onClose={() => setEditor(null)} onSave={editorSave} />
            <CredentialActionDialog open={action !== null} mode={action?.mode || "withdraw"} credential={action?.credential || null} onClose={() => setAction(null)} onSubmit={actionSave} />
        </Stack>
    );
}
