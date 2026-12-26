import { useState } from "react";
import {
    Alert,
    Button,
    Card,
    CardContent,
    FormControl,
    InputLabel,
    MenuItem,
    Select,
    Stack,
    TextField,
    Typography,
} from "@mui/material";
import axios from "axios";

import {
    newCredentialCommandKey,
    reviewCredential,
    transitionCredentialLifecycle,
    type CredentialLifecycleDecisionPayload,
    type CredentialReviewDecisionPayload,
} from "../api/credentialApi";
import MfaStepUpDialog from "./MfaStepUpDialog";
import useSensitiveRequestScope from "../hooks/useSensitiveRequestScope";

type ReviewOperation = "review" | "lifecycle";

function errorMessage(error: unknown) {
    if (axios.isAxiosError(error)) {
        const detail = error.response?.data?.detail;
        if (typeof detail === "string" && detail) return detail;
    }
    return "The credential action failed. Recheck the current version and authorization before retrying.";
}

export default function CredentialReviewPanel() {
    const [publicId, setPublicId] = useState("");
    const [expectedVersion, setExpectedVersion] = useState("1");
    const [decision, setDecision] = useState<"VERIFIED_MANUAL" | "REJECTED">("VERIFIED_MANUAL");
    const [lifecycleDecision, setLifecycleDecision] = useState<"EXPIRED" | "REVOKED">("REVOKED");
    const [reasonCode, setReasonCode] = useState("MATCHED_EVIDENCE");
    const [pending, setPending] = useState<ReviewOperation | null>(null);
    const [commandKey, setCommandKey] = useState("");
    const [message, setMessage] = useState<string | null>(null);
    const [error, setError] = useState<string | null>(null);
    const { begin } = useSensitiveRequestScope("admin-credential-review");

    const open = (operation: ReviewOperation) => {
        setError(null);
        setMessage(null);
        setCommandKey(newCredentialCommandKey(operation));
        setPending(operation);
    };

    const execute = async (signal: AbortSignal) => {
        if (!publicId.trim() || !Number.isInteger(Number(expectedVersion)) || Number(expectedVersion) < 1 || !commandKey) return;
        if (pending === "review") {
            const payload: CredentialReviewDecisionPayload = {
                expected_version: Number(expectedVersion),
                idempotency_key: commandKey,
                decision,
                reason_code: reasonCode.trim().toUpperCase(),
            };
            await reviewCredential(publicId.trim(), payload, signal);
        } else if (pending === "lifecycle") {
            const payload: CredentialLifecycleDecisionPayload = {
                expected_version: Number(expectedVersion),
                idempotency_key: commandKey,
                decision: lifecycleDecision,
                reason_code: reasonCode.trim().toUpperCase(),
            };
            await transitionCredentialLifecycle(publicId.trim(), payload, signal);
        }
    };

    const verifyAndExecute = async () => {
        const request = begin();
        try {
            await execute(request.signal);
            if (!request.isCurrent()) return;
            setMessage("Credential decision recorded. The immutable evidence ledger was updated.");
            setPending(null);
        } catch (caught) {
            if (request.isCurrent() && !axios.isCancel(caught)) setError(errorMessage(caught));
        } finally {
            request.release();
        }
    };

    const disabled = !publicId.trim() || !Number.isInteger(Number(expectedVersion)) || Number(expectedVersion) < 1 || reasonCode.trim().length < 2;
    return (
        <>
            <Card component="section" aria-labelledby="credential-review-title">
                <CardContent>
                    <Stack spacing={2}>
                        <BoxTitle />
                        <Alert severity="info">Only an active administrator with recent TOTP may submit a decision. This panel never exposes evidence URLs or employer-facing credential data.</Alert>
                        {message && <Alert severity="success" role="status">{message}</Alert>}
                        {error && <Alert severity="error" role="alert">{error}</Alert>}
                        <TextField label="Credential public ID" value={publicId} onChange={(event) => setPublicId(event.target.value)} required inputProps={{ maxLength: 36 }} />
                        <TextField label="Expected state version" type="number" value={expectedVersion} onChange={(event) => setExpectedVersion(event.target.value)} required inputProps={{ min: 1, max: 100000 }} />
                        <Stack direction={{ xs: "column", sm: "row" }} spacing={2}>
                            <FormControl fullWidth>
                                <InputLabel id="credential-review-decision-label">Review decision</InputLabel>
                                <Select labelId="credential-review-decision-label" label="Review decision" value={decision} onChange={(event) => setDecision(event.target.value as typeof decision)}>
                                    <MenuItem value="VERIFIED_MANUAL">Verified by manual evidence review</MenuItem>
                                    <MenuItem value="REJECTED">Reject claim</MenuItem>
                                </Select>
                            </FormControl>
                            <FormControl fullWidth>
                                <InputLabel id="credential-lifecycle-decision-label">Lifecycle decision</InputLabel>
                                <Select labelId="credential-lifecycle-decision-label" label="Lifecycle decision" value={lifecycleDecision} onChange={(event) => setLifecycleDecision(event.target.value as typeof lifecycleDecision)}>
                                    <MenuItem value="REVOKED">Revoke</MenuItem>
                                    <MenuItem value="EXPIRED">Expire</MenuItem>
                                </Select>
                            </FormControl>
                        </Stack>
                        <TextField label="Allowlisted reason code" value={reasonCode} onChange={(event) => setReasonCode(event.target.value.toUpperCase())} required inputProps={{ maxLength: 40, pattern: "[A-Z][A-Z0-9_:-]*" }} />
                        <Stack direction={{ xs: "column", sm: "row" }} spacing={1}>
                            <Button variant="contained" onClick={() => open("review")} disabled={disabled}>Review claim</Button>
                            <Button variant="outlined" color="warning" onClick={() => open("lifecycle")} disabled={disabled}>Expire or revoke</Button>
                        </Stack>
                        <Typography variant="body2" color="text.secondary">Issuer-confirmed verification and automatic credential creation remain disabled.</Typography>
                    </Stack>
                </CardContent>
            </Card>
            <MfaStepUpDialog open={pending !== null} operationLabel="apply this credential decision" onCancel={() => setPending(null)} onVerified={() => void verifyAndExecute()} />
        </>
    );
}

function BoxTitle() {
    return (
        <div>
            <Typography id="credential-review-title" variant="h6">Credential manual review</Typography>
            <Typography color="text.secondary">Use a server-issued public ID and current state version. Stale or unauthorized decisions fail closed.</Typography>
        </div>
    );
}
