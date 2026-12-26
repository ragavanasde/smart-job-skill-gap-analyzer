import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import axios from "axios";
import {
    Alert, Button, Card, CardActionArea, CardContent, Chip, Container, Dialog,
    DialogActions, DialogContent, DialogTitle, FormControl, InputLabel, MenuItem,
    Select, Stack, TextField, Typography,
} from "@mui/material";

import {
    getEmployerApplicant, getEmployerApplicantResume, listEmployerApplicants,
    recruitmentError, transitionEmployerApplicant, type EmployerApplicant,
} from "../api/employerRecruitmentApi";
import { isRecentMfaRequired } from "../api/mfaApi";
import { listOrganizations, type OrganizationSummary } from "../api/organizationApi";
import MfaStepUpDialog from "../components/MfaStepUpDialog";
import { EmptyState, LoadingState } from "../components/PageState";
import useSensitiveRequestScope, { emitSensitiveRequestDiagnostic } from "../hooks/useSensitiveRequestScope";

const allowedTargets: Record<string, string[]> = {
    SUBMITTED: ["UNDER_REVIEW", "SHORTLISTED", "REJECTED"],
    UNDER_REVIEW: ["SHORTLISTED", "INTERVIEW", "REJECTED"],
    SHORTLISTED: ["INTERVIEW", "OFFER", "REJECTED"],
    INTERVIEW: ["INTERVIEW", "SHORTLISTED", "OFFER", "REJECTED"],
    OFFER: ["HIRED", "REJECTED"],
    HIRED: [],
    REJECTED: [],
};
type PendingOperation = { label: string; execute: () => Promise<void> };

export default function EmployerRecruitment() {
    const [organizations, setOrganizations] = useState<OrganizationSummary[]>([]);
    const [selectedId, setSelectedId] = useState("");
    const selectedOrganization = useMemo(() => organizations.find((item) => item.public_id === selectedId) ?? null, [organizations, selectedId]);
    const { begin, clear, createObjectUrl, revokeObjectUrl } = useSensitiveRequestScope(`employer-recruitment:${selectedId}`);
    const [applicants, setApplicants] = useState<EmployerApplicant[]>([]);
    const [selectedApplicant, setSelectedApplicant] = useState<EmployerApplicant | null>(null);
    const [nextCursor, setNextCursor] = useState<number | null>(null);
    const [loading, setLoading] = useState(true);
    const [error, setError] = useState("");
    const [notice, setNotice] = useState("");
    const [transitionOpen, setTransitionOpen] = useState(false);
    const [targetStage, setTargetStage] = useState("UNDER_REVIEW");
    const [interviewAt, setInterviewAt] = useState("");
    const [interviewUrl, setInterviewUrl] = useState("");
    const [pendingOperation, setPendingOperation] = useState<PendingOperation | null>(null);
    const command = useRef<{ signature: string; key: string } | null>(null);
    const listRequestSequence = useRef(0);
    const detailRequestSequence = useRef(0);

    const denyAndClear = (message: string) => {
        // clear() invalidates the active request generation. Finalize the
        // visible loading branch first so authorization loss renders the
        // generic denial instead of an indefinite spinner.
        setLoading(false);
        setApplicants([]);
        setSelectedApplicant(null);
        setNextCursor(null);
        setError(message);
        clear();
    };

    useEffect(() => {
        const request = begin();
        void listOrganizations()
            .then((items) => {
                if (!request.isCurrent()) return;
                setOrganizations(items);
                const first = items.find((item) => item.role !== "VIEWER");
                setSelectedId(first?.public_id ?? items[0]?.public_id ?? "");
            })
            .catch((caught) => { if (request.isCurrent()) denyAndClear(recruitmentError(caught, "Unable to load employer organizations.")); })
            .finally(request.release);
        return request.release;
    }, [begin]);

    const loadApplicants = useCallback(async (cursor: number | null = null, append = false) => {
        // List refreshes must not cancel an in-flight detail request. Tenant
        // and authenticated-user changes still clear the shared sensitive
        // scope; this sequence only rejects stale list responses.
        const sequence = ++listRequestSequence.current;
        detailRequestSequence.current += 1;
        setSelectedApplicant(null);
        setNotice("");
        // Never leave the previous tenant's sensitive applicant cards visible
        // while a newly selected tenant is being authorized and loaded.
        if (!append) {
            setApplicants([]);
            setNextCursor(null);
        }
        if (!selectedId) { setLoading(false); return; }
        const request = begin();
        setLoading(true);
        setError("");
        try {
            const page = await listEmployerApplicants(selectedId, cursor, request.signal);
            if (!request.isCurrent() || sequence !== listRequestSequence.current) {
                emitSensitiveRequestDiagnostic("recruitment_list", request.signal.aborted ? "intentional_abort" : "stale_generation_rejection");
                return;
            }
            setApplicants((current) => append ? [...current, ...page.items] : page.items);
            setNextCursor(page.next_after_case_id);
        } catch (caught) {
            if (!request.isCurrent()) {
                emitSensitiveRequestDiagnostic("recruitment_list", request.signal.aborted ? "intentional_abort" : "stale_generation_rejection");
            } else if (sequence === listRequestSequence.current) {
                if (axios.isCancel(caught)) emitSensitiveRequestDiagnostic("recruitment_list", "unexpected_cancellation");
                denyAndClear(recruitmentError(caught, "Unable to load authorized applicants.") || "Unable to load authorized applicants.");
            } else {
                emitSensitiveRequestDiagnostic("recruitment_list", "stale_generation_rejection");
            }
        } finally {
            request.release();
            if (request.isCurrent() && sequence === listRequestSequence.current) setLoading(false);
        }
    }, [begin, clear, selectedId]);

    useEffect(() => { void loadApplicants(); return clear; }, [clear, loadApplicants]);

    const openApplicant = async (applicant: EmployerApplicant) => {
        const sequence = ++detailRequestSequence.current;
        const request = begin();
        setError("");
        try {
            const detail = await getEmployerApplicant(selectedId, applicant.submission_public_id, request.signal);
            if (request.isCurrent() && sequence === detailRequestSequence.current) setSelectedApplicant(detail);
            else emitSensitiveRequestDiagnostic("recruitment_detail", request.signal.aborted ? "intentional_abort" : "stale_generation_rejection");
        } catch (caught) {
            if (!request.isCurrent()) {
                emitSensitiveRequestDiagnostic("recruitment_detail", request.signal.aborted ? "intentional_abort" : "stale_generation_rejection");
            } else if (sequence !== detailRequestSequence.current) {
                emitSensitiveRequestDiagnostic("recruitment_detail", "stale_generation_rejection");
            } else {
                if (axios.isCancel(caught)) emitSensitiveRequestDiagnostic("recruitment_detail", "unexpected_cancellation");
                denyAndClear(recruitmentError(caught, "Applicant disclosure is no longer authorized.") || "Applicant disclosure is no longer authorized.");
            }
        } finally { request.release(); }
    };

    const downloadResume = async () => {
        if (!selectedApplicant) return;
        const request = begin();
        setError("");
        try {
            const blob = await getEmployerApplicantResume(selectedId, selectedApplicant.submission_public_id, request.signal);
            if (!request.isCurrent()) return;
            const url = createObjectUrl(blob);
            const anchor = document.createElement("a");
            anchor.href = url;
            anchor.download = "candidate-resume.pdf";
            anchor.rel = "noopener noreferrer";
            anchor.click();
            revokeObjectUrl(url);
            setNotice("Authorized resume transfer started. This does not prove recipient viewing.");
        } catch (caught) {
            if (request.isCurrent()) denyAndClear(recruitmentError(caught, "Resume disclosure is no longer authorized."));
        } finally { request.release(); }
    };

    const runPrivileged = async (operation: PendingOperation) => {
        setError("");
        try { await operation.execute(); }
        catch (caught) {
            if (isRecentMfaRequired(caught)) { setPendingOperation(operation); return; }
            const message = recruitmentError(caught, `Unable to ${operation.label}.`);
            if (message.includes("authorization changed") || message.includes("no longer available")) denyAndClear(message);
            else setError(message);
        }
    };

    const transition = () => {
        if (!selectedApplicant) return;
        const normalizedInterviewAt = targetStage === "INTERVIEW" && interviewAt ? new Date(interviewAt).toISOString() : null;
        const normalizedUrl = targetStage === "INTERVIEW" && interviewUrl.trim() ? interviewUrl.trim() : null;
        const signature = `${selectedApplicant.submission_public_id}:${selectedApplicant.stage}:${selectedApplicant.stage_version}:${targetStage}:${normalizedInterviewAt}:${normalizedUrl}`;
        if (!command.current || command.current.signature !== signature) command.current = { signature, key: `recruitment-transition:${crypto.randomUUID()}` };
        const originalApplicant = selectedApplicant;
        const originalCommand = command.current;
        const operation: PendingOperation = {
            label: "record this human recruitment decision",
            execute: async () => {
                const request = begin();
                try {
                    await transitionEmployerApplicant(selectedId, originalApplicant, targetStage, normalizedInterviewAt, normalizedUrl, originalCommand.key, request.signal);
                    if (!request.isCurrent()) return;
                    command.current = null;
                    setTransitionOpen(false);
                    setNotice("Human-controlled recruitment status recorded with immutable evidence.");
                    await loadApplicants();
                } finally { request.release(); }
            },
        };
        void runPrivileged(operation);
    };

    return (
        <Container maxWidth="lg" sx={{ py: 4 }}>
            <Stack spacing={3}>
                <div>
                    <Typography variant="h4" fontWeight={700}>Recruitment workspace</Typography>
                    <Typography color="text.secondary">Only consented applicants released by the backend are shown. Every access is re-authorized and audited before content release.</Typography>
                </div>
                {error && <Alert severity="error" role="alert">{error}</Alert>}
                {notice && <Alert severity="success" role="status">{notice}</Alert>}
                <FormControl fullWidth sx={{ maxWidth: 520 }}>
                    <InputLabel id="recruitment-organization-label">Organization</InputLabel>
                    <Select labelId="recruitment-organization-label" label="Organization" value={selectedId} onChange={(event) => setSelectedId(event.target.value)}>
                        {organizations.map((organization) => <MenuItem key={organization.public_id} value={organization.public_id}>{organization.display_name} — {organization.role}</MenuItem>)}
                    </Select>
                </FormControl>
                {selectedOrganization?.role === "VIEWER" && <Alert severity="warning">Viewer membership does not authorize applicant access.</Alert>}
                {!loading && organizations.length === 0 && (
                    <Alert severity="error" role="alert">Employer authorization is unavailable. An active TOTP-authenticated organization membership is required.</Alert>
                )}
                {loading && <LoadingState label="Loading authorized applicants" />}
                {!loading && applicants.length === 0 && !error && <EmptyState title="No authorized applicants" description="No currently eligible, active and consented disclosures are available to this membership." />}
                <Stack direction={{ xs: "column", md: "row" }} spacing={3} alignItems="flex-start">
                    <Stack spacing={1} sx={{ width: { xs: "100%", md: 390 } }}>
                        {applicants.map((applicant) => (
                            <Card key={applicant.submission_public_id} variant="outlined">
                                <CardActionArea onClick={() => void openApplicant(applicant)}>
                                    <CardContent>
                                        <Typography variant="h6">{applicant.job_title}</Typography>
                                        <Typography>{applicant.candidate_display_name}</Typography>
                                        <Chip label={applicant.stage.replaceAll("_", " ")} sx={{ mt: 1 }} />
                                    </CardContent>
                                </CardActionArea>
                            </Card>
                        ))}
                        {nextCursor && <Button onClick={() => void loadApplicants(nextCursor, true)}>Load next 25 applicants</Button>}
                    </Stack>
                    {selectedApplicant && (
                        <Card component="section" aria-labelledby="applicant-detail-heading" variant="outlined" sx={{ flex: 1, width: "100%" }}>
                            <CardContent><Stack spacing={2}>
                                <Typography id="applicant-detail-heading" variant="h5">{selectedApplicant.job_title}</Typography>
                                <Typography>Candidate: {selectedApplicant.candidate_display_name}</Typography>
                                {selectedApplicant.contact_email && <Typography>Consented contact: {selectedApplicant.contact_email}</Typography>}
                                <Typography>Current human-review stage: {selectedApplicant.stage.replaceAll("_", " ")}</Typography>
                                {selectedApplicant.interview_at && selectedApplicant.interview_url && (
                                    <Button component="a" href={selectedApplicant.interview_url} target="_blank" rel="noopener noreferrer" sx={{ alignSelf: "flex-start" }}>Open current HTTPS interview link</Button>
                                )}
                                <Alert severity="info">Access evidence records authorization and release, not proof that any person viewed this content.</Alert>
                                <Stack direction={{ xs: "column", sm: "row" }} spacing={1}>
                                    {selectedApplicant.resume_available && <Button variant="outlined" onClick={() => void downloadResume()}>Download currently authorized resume</Button>}
                                    {allowedTargets[selectedApplicant.stage]?.length > 0 && <Button variant="contained" onClick={() => { setTargetStage(allowedTargets[selectedApplicant.stage][0]); setInterviewAt(""); setInterviewUrl(""); command.current = null; setTransitionOpen(true); }}>Record human decision</Button>}
                                </Stack>
                                <Typography variant="h6">Immutable stage history</Typography>
                                {selectedApplicant.history.map((entry) => <Typography key={`${entry.stage}-${entry.occurred_at}`} variant="body2">{entry.stage.replaceAll("_", " ")} — {new Date(entry.occurred_at).toLocaleString()}</Typography>)}
                            </Stack></CardContent>
                        </Card>
                    )}
                </Stack>
            </Stack>

            <Dialog open={transitionOpen} onClose={() => setTransitionOpen(false)} fullWidth maxWidth="sm" aria-labelledby="transition-title">
                <DialogTitle id="transition-title">Record human recruitment decision</DialogTitle>
                <DialogContent><Stack spacing={2} sx={{ pt: 1 }}>
                    <Alert severity="warning">This app does not make automated hiring decisions. Confirm the stage selected by an authorized human reviewer.</Alert>
                    <FormControl fullWidth><InputLabel id="target-stage-label">Target stage</InputLabel><Select labelId="target-stage-label" label="Target stage" value={targetStage} onChange={(event) => { setTargetStage(event.target.value); command.current = null; }}>{(selectedApplicant ? allowedTargets[selectedApplicant.stage] ?? [] : []).map((stage) => <MenuItem key={stage} value={stage}>{stage.replaceAll("_", " ")}</MenuItem>)}</Select></FormControl>
                    {targetStage === "INTERVIEW" && <><TextField type="datetime-local" label="Interview time" value={interviewAt} onChange={(event) => { setInterviewAt(event.target.value); command.current = null; }} slotProps={{ inputLabel: { shrink: true } }} /><TextField label="HTTPS external interview URL" value={interviewUrl} onChange={(event) => { setInterviewUrl(event.target.value); command.current = null; }} /></>}
                </Stack></DialogContent>
                <DialogActions><Button onClick={() => setTransitionOpen(false)}>Cancel</Button><Button variant="contained" onClick={transition}>Record decision</Button></DialogActions>
            </Dialog>
            <MfaStepUpDialog open={Boolean(pendingOperation)} operationLabel={pendingOperation?.label ?? "change recruitment state"} onCancel={() => setPendingOperation(null)} onVerified={async () => { const operation = pendingOperation; setPendingOperation(null); if (operation) await runPrivileged(operation); }} />
        </Container>
    );
}
