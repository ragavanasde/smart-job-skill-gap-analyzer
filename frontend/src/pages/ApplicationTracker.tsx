import { useEffect, useState } from "react";
import {
    Alert, Box, Button, Container, Dialog, DialogActions, DialogContent, DialogTitle,
    MenuItem, Paper, Snackbar, Stack, Step, StepLabel, Stepper, TextField, Typography,
} from "@mui/material";
import { Link as RouterLink } from "react-router-dom";

import applicationService from "../services/applicationService";
import { EmptyState, ErrorState, LoadingState } from "../components/PageState";
import CandidateRecruitmentStatusPanel from "../components/CandidateRecruitmentStatusPanel";

const fallbackStages = ["Applied", "In Progress", "Shortlisted", "Interview", "Offer", "Accepted", "Rejected", "Withdrawn"];
type Application = { id: number; company: string; job_title: string; location?: string; status: string; source_type: string; notes?: string; rounds?: Array<{ round_number: number; title: string }> };

export default function ApplicationTracker() {
    const [applications, setApplications] = useState<Application[]>([]);
    const [loading, setLoading] = useState(true);
    const [error, setError] = useState("");
    const [notice, setNotice] = useState("");
    const [saving, setSaving] = useState<number | null>(null);
    const [open, setOpen] = useState(false);
    const [form, setForm] = useState({ company_name: "", job_title: "", location: "", job_url: "", notes: "", status: "Applied" });

    const load = async () => {
        setLoading(true);
        setError("");
        try { setApplications(await applicationService.getApplications()); }
        catch { setError("Unable to load applications."); }
        finally { setLoading(false); }
    };
    useEffect(() => { void load(); }, []);

    const update = async (application: Application, status: string) => {
        setSaving(application.id);
        setError("");
        try {
            await applicationService.updateApplication(application.id, status);
            await load();
            setNotice("Application stage saved.");
        } catch {
            setError("Could not save the application stage.");
        } finally {
            setSaving(null);
        }
    };

    const addCustom = async () => {
        try {
            await applicationService.createCustomApplication(form);
            setOpen(false);
            setForm({ company_name: "", job_title: "", location: "", job_url: "", notes: "", status: "Applied" });
            await load();
            setNotice("Custom application added.");
        } catch {
            setError("Could not add the custom application.");
        }
    };

    return (
        <Container maxWidth="lg" sx={{ py: 4 }}>
            <CandidateRecruitmentStatusPanel />
            <Stack direction={{ xs: "column", sm: "row" }} justifyContent="space-between" spacing={2} sx={{ mb: 3 }}>
                <Box>
                    <Typography variant="h4" fontWeight={700}>Application Progress</Typography>
                    <Typography color="text.secondary">Company-specific rounds are loaded from verified database records.</Typography>
                </Box>
                <Button variant="contained" onClick={() => setOpen(true)}>Add custom application</Button>
            </Stack>
            {error && <ErrorState message={error} onRetry={() => void load()} />}
            {loading && !applications.length ? <LoadingState label="Loading application history" /> : null}
            <Stack spacing={2}>
                {applications.map((application) => {
                    const stages = application.rounds?.length
                        ? ["Applied", ...application.rounds.map((round) => round.title)]
                        : fallbackStages;
                    const active = stages.indexOf(application.status);
                    const failed = ["Rejected", "Withdrawn"].includes(application.status);
                    const isInterview = application.status === "Interview" || application.status === "Shortlisted";
                    return (
                        <Paper key={application.id} sx={{ p: 3 }}>
                            <Typography variant="h6">{application.job_title}</Typography>
                            <Typography color="text.secondary">
                                {application.company}{application.location ? ` · ${application.location}` : ""} · {application.source_type}
                            </Typography>
                            <Box sx={{ overflowX: "auto", py: 2 }}>
                                <Stepper activeStep={failed ? -1 : Math.max(active, 0)} alternativeLabel>
                                    {stages.map((stage) => <Step key={stage}><StepLabel error={failed}>{stage}</StepLabel></Step>)}
                                </Stepper>
                            </Box>
                            <TextField
                                select
                                size="small"
                                label="Current status"
                                value={application.status}
                                disabled={saving === application.id}
                                onChange={(event) => void update(application, event.target.value)}
                            >
                                {stages.map((stage) => <MenuItem key={stage} value={stage}>{stage}</MenuItem>)}
                            </TextField>
                            {!application.rounds?.length && (
                                <Typography variant="caption" display="block" sx={{ mt: 1 }} color="text.secondary">
                                    Company-specific rounds: Not Available
                                </Typography>
                            )}
                            {isInterview && (
                                <Alert
                                    severity="info"
                                    sx={{ mt: 2 }}
                                    action={(
                                        <Stack direction="row" spacing={1}>
                                            <Button component={RouterLink} to="/interviews?type=technical" color="inherit" size="small">Mock Interview</Button>
                                            <Button component={RouterLink} to="/career-gps" color="inherit" size="small">Skill Gap</Button>
                                        </Stack>
                                    )}
                                >
                                    You're at the <strong>{application.status}</strong> stage for <strong>{application.company}</strong>. Prepare now!
                                </Alert>
                            )}
                        </Paper>
                    );
                })}
            </Stack>
            {!loading && !error && applications.length === 0 && (
                <EmptyState title="No applications yet" description="Track a listed job or add one manually to start your application history." />
            )}
            <Dialog open={open} onClose={() => setOpen(false)} fullWidth maxWidth="sm">
                <DialogTitle>Add custom application</DialogTitle>
                <DialogContent>
                    <Stack spacing={2} sx={{ pt: 1 }}>
                        <TextField required label="Company" value={form.company_name} onChange={(event) => setForm({ ...form, company_name: event.target.value })} />
                        <TextField required label="Job title" value={form.job_title} onChange={(event) => setForm({ ...form, job_title: event.target.value })} />
                        <TextField label="Location" value={form.location} onChange={(event) => setForm({ ...form, location: event.target.value })} />
                        <TextField label="Job URL" value={form.job_url} onChange={(event) => setForm({ ...form, job_url: event.target.value })} />
                        <TextField label="Notes" multiline minRows={2} value={form.notes} onChange={(event) => setForm({ ...form, notes: event.target.value })} />
                    </Stack>
                </DialogContent>
                <DialogActions>
                    <Button onClick={() => setOpen(false)}>Cancel</Button>
                    <Button
                        variant="contained"
                        disabled={!form.company_name.trim() || !form.job_title.trim()}
                        onClick={() => void addCustom()}
                    >
                        Add
                    </Button>
                </DialogActions>
            </Dialog>
            <Snackbar open={Boolean(notice)} autoHideDuration={3500} onClose={() => setNotice("")} message={notice} />
        </Container>
    );
}
