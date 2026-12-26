import { useEffect, useRef, useState } from "react";
import {
    Alert, Button, Checkbox, CircularProgress, Dialog, DialogActions, DialogContent,
    DialogTitle, FormControl, FormControlLabel, InputLabel, MenuItem, Select, Stack, Typography,
} from "@mui/material";

import {
    CONSENT_POLICY_VERSION, listOwnedResumes, submissionError, submitCandidateJob,
    type CandidateSubmissionReceipt, type OwnedResume, type SubmissionMaterialKind,
} from "../api/jobSubmissionsApi";
import useSensitiveRequestScope, { isAuthorizationLoss } from "../hooks/useSensitiveRequestScope";
import type { Job } from "../types/job";

type PendingCommand = { signature: string; idempotencyKey: string };

export default function CandidateSubmissionDialog({ job, open, onClose, onSubmitted }: {
    job: Job | null;
    open: boolean;
    onClose: () => void;
    onSubmitted: (receipt: CandidateSubmissionReceipt) => void;
}) {
    const { begin, clear } = useSensitiveRequestScope(`candidate-submit:${job?.employer_publication_id ?? "none"}`);
    const [materialKind, setMaterialKind] = useState<SubmissionMaterialKind>("BOUNDED_PROFILE");
    const [resumeId, setResumeId] = useState<number | "">("");
    const [resumes, setResumes] = useState<OwnedResume[]>([]);
    const [consented, setConsented] = useState(false);
    const [loading, setLoading] = useState(false);
    const [error, setError] = useState("");
    const pending = useRef<PendingCommand | null>(null);

    useEffect(() => {
        if (!open || !job?.employer_publication_id) return;
        setConsented(false);
        setError("");
        pending.current = null;
        const request = begin();
        void listOwnedResumes(request.signal)
            .then((items) => { if (request.isCurrent()) setResumes(items); })
            .catch((caught) => {
                if (!request.isCurrent()) return;
                if (isAuthorizationLoss(caught)) { clear(); setResumes([]); setLoading(false); }
                setError(submissionError(caught, "Unable to load owned resumes."));
            })
            .finally(request.release);
        return request.release;
    }, [begin, job?.employer_publication_id, open]);

    const close = () => {
        clear();
        setResumes([]);
        setResumeId("");
        setConsented(false);
        setError("");
        pending.current = null;
        onClose();
    };

    const submit = async () => {
        if (!job?.employer_publication_id || !consented) return;
        if (materialKind === "SELECTED_RESUME" && resumeId === "") return;
        const signature = `${job.employer_publication_id}:${materialKind}:${resumeId}`;
        if (!pending.current || pending.current.signature !== signature) {
            pending.current = { signature, idempotencyKey: `candidate-submit:${job.employer_publication_id}` };
        }
        const command = pending.current;
        const request = begin();
        setLoading(true);
        setError("");
        try {
            const receipt = await submitCandidateJob(
                job.employer_publication_id,
                materialKind,
                materialKind === "SELECTED_RESUME" ? Number(resumeId) : null,
                command.idempotencyKey,
                request.signal,
            );
            if (!request.isCurrent()) return;
            pending.current = null;
            onSubmitted(receipt);
            close();
        } catch (caught) {
            if (request.isCurrent()) {
                if (isAuthorizationLoss(caught)) { clear(); setResumes([]); setLoading(false); }
                setError(submissionError(caught, "Unable to submit this application."));
            }
        } finally {
            request.release();
            if (request.isCurrent()) setLoading(false);
        }
    };

    return (
        <Dialog open={open} onClose={loading ? undefined : close} fullWidth maxWidth="sm" aria-labelledby="candidate-consent-title">
            <DialogTitle id="candidate-consent-title">Apply to {job?.company ?? "employer"}</DialogTitle>
            <DialogContent>
                <Stack spacing={2} sx={{ pt: 1 }}>
                    <Typography>Submit for <strong>{job?.title}</strong>. This is separate from your private application tracker.</Typography>
                    <Alert severity="info">
                        The employer receives your display name and contact email plus only the material selected below. Private notes, other applications, authentication data and premium status are never included.
                    </Alert>
                    {error && <Alert severity="error" role="alert">{error}</Alert>}
                    <FormControl fullWidth>
                        <InputLabel id="submission-material-label">Application material</InputLabel>
                        <Select
                            labelId="submission-material-label"
                            label="Application material"
                            value={materialKind}
                            onChange={(event) => {
                                setMaterialKind(event.target.value as SubmissionMaterialKind);
                                setConsented(false);
                                pending.current = null;
                            }}
                        >
                            <MenuItem value="BOUNDED_PROFILE">Bounded profile: headline and skills</MenuItem>
                            <MenuItem value="SELECTED_RESUME">One selected resume</MenuItem>
                        </Select>
                    </FormControl>
                    {materialKind === "SELECTED_RESUME" && (
                        <FormControl fullWidth>
                            <InputLabel id="owned-resume-label">Owned resume</InputLabel>
                            <Select
                                labelId="owned-resume-label"
                                label="Owned resume"
                                value={resumeId}
                                onChange={(event) => {
                                    setResumeId(Number(event.target.value));
                                    setConsented(false);
                                    pending.current = null;
                                }}
                            >
                                {resumes.map((resume) => <MenuItem key={resume.id} value={resume.id}>{resume.filename}</MenuItem>)}
                            </Select>
                        </FormControl>
                    )}
                    {materialKind === "SELECTED_RESUME" && resumes.length === 0 && (
                        <Alert severity="warning">Upload an available resume before selecting resume disclosure.</Alert>
                    )}
                    <FormControlLabel
                        control={<Checkbox checked={consented} onChange={(event) => setConsented(event.target.checked)} />}
                        label={`I affirmatively consent under ${CONSENT_POLICY_VERSION} to disclose identity/contact and ${materialKind === "SELECTED_RESUME" ? "this selected resume" : "the bounded profile"} to this employer for this application.`}
                    />
                    <Typography variant="caption" color="text.secondary">
                        Withdrawal stops future disclosure but retains minimal consent and integrity evidence.
                    </Typography>
                </Stack>
            </DialogContent>
            <DialogActions>
                <Button onClick={close} disabled={loading}>Cancel</Button>
                <Button variant="contained" onClick={() => void submit()} disabled={loading || !consented || (materialKind === "SELECTED_RESUME" && resumeId === "")}>
                    {loading ? <CircularProgress size={22} color="inherit" /> : "Consent and submit"}
                </Button>
            </DialogActions>
        </Dialog>
    );
}
