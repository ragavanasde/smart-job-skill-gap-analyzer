import { useCallback, useEffect, useRef, useState } from "react";
import { Alert, Button, Card, CardContent, Chip, Dialog, DialogActions, DialogContent, DialogTitle, Stack, Typography } from "@mui/material";

import {
    getCandidateRecruitmentStatus, listCandidateSubmissions, submissionError,
    withdrawCandidateSubmission, type CandidateRecruitmentStatus, type CandidateSubmissionReceipt,
} from "../api/jobSubmissionsApi";
import useSensitiveRequestScope, { isAuthorizationLoss } from "../hooks/useSensitiveRequestScope";

type SubmissionRow = { receipt: CandidateSubmissionReceipt; status: CandidateRecruitmentStatus | null };

export default function CandidateRecruitmentStatusPanel() {
    const { begin, clear } = useSensitiveRequestScope("candidate-recruitment-status");
    const [rows, setRows] = useState<SubmissionRow[]>([]);
    const [loading, setLoading] = useState(true);
    const [error, setError] = useState("");
    const [pendingWithdrawal, setPendingWithdrawal] = useState<CandidateSubmissionReceipt | null>(null);
    const withdrawCommand = useRef<{ submissionId: string; key: string } | null>(null);

    const load = useCallback(async () => {
        const request = begin();
        setLoading(true);
        setError("");
        try {
            const receipts = await listCandidateSubmissions(request.signal);
            const statuses = await Promise.all(receipts.map(async (receipt) => {
                try { return await getCandidateRecruitmentStatus(receipt.public_id, request.signal); }
                catch (caught) {
                    if (isAuthorizationLoss(caught)) throw caught;
                    return null;
                }
            }));
            if (request.isCurrent()) setRows(receipts.map((receipt, index) => ({ receipt, status: statuses[index] })));
        } catch (caught) {
            if (request.isCurrent()) {
                clear();
                setRows([]);
                setLoading(false);
                setError(submissionError(caught, "Unable to load employer-submission status."));
            }
        } finally {
            request.release();
            if (request.isCurrent()) setLoading(false);
        }
    }, [begin]);

    useEffect(() => { void load(); return clear; }, [clear, load]);

    const withdraw = async () => {
        if (!pendingWithdrawal) return;
        if (!withdrawCommand.current || withdrawCommand.current.submissionId !== pendingWithdrawal.public_id) {
            withdrawCommand.current = { submissionId: pendingWithdrawal.public_id, key: `candidate-withdraw:${pendingWithdrawal.public_id}:v${pendingWithdrawal.state_version}` };
        }
        const request = begin();
        setError("");
        try {
            await withdrawCandidateSubmission(pendingWithdrawal, withdrawCommand.current.key, request.signal);
            if (!request.isCurrent()) return;
            withdrawCommand.current = null;
            setPendingWithdrawal(null);
            await load();
        } catch (caught) {
            if (request.isCurrent()) {
                if (isAuthorizationLoss(caught)) { clear(); setRows([]); }
                setError(submissionError(caught, "Unable to withdraw this submission."));
            }
        } finally { request.release(); }
    };

    return (
        <Stack component="section" aria-labelledby="employer-submissions-heading" spacing={2} sx={{ mb: 4 }}>
            <div>
                <Typography id="employer-submissions-heading" variant="h5" fontWeight={700}>Employer submissions</Typography>
                <Typography color="text.secondary">Consented employer disclosures are separate from the private tracker below.</Typography>
            </div>
            {error && <Alert severity="error" role="alert">{error}</Alert>}
            {loading && <Typography role="status">Loading employer submissions…</Typography>}
            {!loading && rows.length === 0 && <Alert severity="info">No consented employer submissions yet.</Alert>}
            {rows.map(({ receipt, status }) => (
                <Card key={receipt.public_id} variant="outlined">
                    <CardContent>
                        <Stack spacing={1}>
                            <Stack direction={{ xs: "column", sm: "row" }} spacing={1} alignItems={{ sm: "center" }}>
                                <Typography variant="h6">{status?.job_title ?? `Job ${receipt.job_id}`}</Typography>
                                <Chip label={`Submission: ${receipt.state}`} color={receipt.state === "ACTIVE" ? "success" : "default"} />
                                {status && <Chip label={`Employer status: ${status.stage.replaceAll("_", " ")}`} variant="outlined" />}
                            </Stack>
                            <Typography variant="body2">Shared: {receipt.consent_scopes.join(" and ").replaceAll("_", " ")}</Typography>
                            <Typography variant="body2" color="text.secondary">Disclosure is currently {receipt.disclosure_available ? "available to authorized employer members" : "not available"}.</Typography>
                            {status?.interview_at && status.interview_url && receipt.state === "ACTIVE" && (
                                <Button component="a" href={status.interview_url} target="_blank" rel="noopener noreferrer" sx={{ alignSelf: "flex-start" }}>
                                    Open HTTPS interview link for {new Date(status.interview_at).toLocaleString()}
                                </Button>
                            )}
                            {receipt.state === "ACTIVE" && <Button color="error" variant="outlined" onClick={() => setPendingWithdrawal(receipt)} sx={{ alignSelf: "flex-start" }}>Withdraw employer submission</Button>}
                        </Stack>
                    </CardContent>
                </Card>
            ))}
            <Dialog open={Boolean(pendingWithdrawal)} onClose={() => setPendingWithdrawal(null)} aria-labelledby="withdraw-submission-title">
                <DialogTitle id="withdraw-submission-title">Withdraw employer submission?</DialogTitle>
                <DialogContent><Alert severity="warning">Withdrawal immediately revokes future disclosure and interview-link access after commit. Minimal consent and integrity evidence remains.</Alert></DialogContent>
                <DialogActions>
                    <Button onClick={() => setPendingWithdrawal(null)}>Keep active</Button>
                    <Button color="error" variant="contained" onClick={() => void withdraw()}>Confirm withdrawal</Button>
                </DialogActions>
            </Dialog>
        </Stack>
    );
}
