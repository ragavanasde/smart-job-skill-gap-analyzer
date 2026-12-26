import { useCallback, useEffect, useState } from "react";
import {
    Box,
    Button,
    Card,
    CardContent,
    Container,
    Grid,
    List,
    ListItem,
    ListItemText,
    Stack,
    Typography,
} from "@mui/material";
import { Link as RouterLink } from "react-router-dom";

import ActiveTargetSummary from "../components/ActiveTargetSummary";
import CandidateWorkflow from "../components/CandidateWorkflow";
import { EmptyState, ErrorState, LoadingState } from "../components/PageState";
import { useWorkflow } from "../contexts/WorkflowContext";
import dashboardService from "../services/dashboardService";
import type { DashboardData } from "../types/dashboard";

export default function DashboardPage() {
    const { activeTarget, learningPlan, roadmapProgress, targetReady } = useWorkflow();
    const [dashboard, setDashboard] = useState<DashboardData | null>(null);
    const [loading, setLoading] = useState(true);
    const [error, setError] = useState<string | null>(null);

    const loadDashboard = useCallback(async () => {
        setLoading(true);
        setError(null);
        try {
            setDashboard(await dashboardService.getDashboard());
        } catch (requestError) {
            setDashboard(null);
            setError(requestError instanceof Error ? requestError.message : "Unable to load your overview.");
        } finally {
            setLoading(false);
        }
    }, []);

    useEffect(() => { void loadDashboard(); }, [loadDashboard]);

    if ((loading && !dashboard) || !targetReady) return <LoadingState label="Loading your candidate overview" />;
    if (!dashboard) return <ErrorState message={error || "Your candidate overview is unavailable."} onRetry={() => void loadDashboard()} />;

    const metrics = [
        ["Applications", dashboard.total_applications],
        ["Interviews", dashboard.interviews_completed ?? 0],
        ["Offers", dashboard.offer],
        ["Learning", `${roadmapProgress}%`],
    ] as const;

    return (
        <Container maxWidth="lg" sx={{ py: 2 }}>
            <Stack spacing={3}>
                <Box>
                    <Typography variant="h4" fontWeight={700}>Candidate overview</Typography>
                    <Typography color="text.secondary">Continue your plan, then use Analytics or Career GPS when you need the detail.</Typography>
                </Box>

                {error && <ErrorState message={error} onRetry={() => void loadDashboard()} />}
                <CandidateWorkflow activeTarget={activeTarget} hasRoadmap={Boolean(learningPlan)} progress={roadmapProgress} />
                <ActiveTargetSummary target={activeTarget} />

                <Grid container spacing={2} aria-label="Candidate summary">
                    {metrics.map(([title, value]) => (
                        <Grid key={title} size={{ xs: 6, md: 3 }}>
                            <Card variant="outlined" sx={{ height: "100%" }}>
                                <CardContent>
                                    <Typography color="text.secondary">{title}</Typography>
                                    <Typography variant="h4" fontWeight={700} sx={{ mt: 1 }}>{value}</Typography>
                                </CardContent>
                            </Card>
                        </Grid>
                    ))}
                </Grid>

                <Card variant="outlined">
                    <CardContent>
                        <Stack direction={{ xs: "column", sm: "row" }} spacing={2} sx={{ justifyContent: "space-between", alignItems: { sm: "center" } }}>
                            <Box>
                                <Typography variant="h6" fontWeight={700}>Applications</Typography>
                                <Typography color="text.secondary">Status changes, notes and complete history remain in Application Progress.</Typography>
                            </Box>
                            <Button component={RouterLink} to="/applications" variant="contained">Open applications</Button>
                        </Stack>
                        {dashboard.recent.length ? (
                            <List dense aria-label="Recent applications">
                                {dashboard.recent.slice(0, 3).map((application) => (
                                    <ListItem key={application.id} disableGutters>
                                        <ListItemText primary={application.job_title} secondary={`${application.company} · ${application.status}`} />
                                    </ListItem>
                                ))}
                            </List>
                        ) : (
                            <Typography color="text.secondary" sx={{ mt: 2 }}>No applications have been tracked yet.</Typography>
                        )}
                    </CardContent>
                </Card>

                <Stack direction={{ xs: "column", sm: "row" }} spacing={2}>
                    <EmptyState
                        title="Analytics"
                        description="Explore detailed resume, learning, application and activity metrics."
                        action={<Button component={RouterLink} to="/analytics">Open Analytics</Button>}
                    />
                    <EmptyState
                        title="Career GPS"
                        description="Review readiness explanations, skill gaps and your next best action."
                        action={<Button component={RouterLink} to="/career-gps">Open Career GPS</Button>}
                    />
                </Stack>
            </Stack>
        </Container>
    );
}
