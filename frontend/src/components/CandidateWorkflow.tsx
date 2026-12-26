import { Button, Card, CardContent, LinearProgress, Stack, Typography } from "@mui/material";
import { Link as RouterLink } from "react-router-dom";

import type { ActiveTarget } from "../types/target";

const steps = [
    { title: "Resume", path: "/upload", description: "Upload or review your PDF resume." },
    { title: "Target", path: "/jobs", description: "Choose the role that drives your plan." },
    { title: "Roadmap", path: "/roadmap", description: "Review the generated skill plan." },
    { title: "Learning", path: "/learning", description: "Save progress to your owned roadmap." },
] as const;

export default function CandidateWorkflow({ activeTarget, hasRoadmap, progress }: { activeTarget: ActiveTarget | null; hasRoadmap: boolean; progress: number }) {
    return (
        <Card variant="outlined" component="section" aria-labelledby="candidate-workflow-title">
            <CardContent>
                <Typography id="candidate-workflow-title" variant="h6" fontWeight={700}>Resume → Target → Roadmap → Learning</Typography>
                <Typography color="text.secondary" sx={{ mt: 0.5, mb: 2 }}>Each step uses the active target stored by the server.</Typography>
                <Stack direction={{ xs: "column", md: "row" }} spacing={2}>
                    {steps.map((step, index) => {
                        const status = index === 0 ? "Available"
                            : index === 1 ? (activeTarget ? "Selected" : "Required")
                                : index === 2 ? (hasRoadmap ? "Ready" : "Waiting for target")
                                    : hasRoadmap ? `${progress}% complete` : "Waiting for roadmap";
                        return (
                            <Stack key={step.title} spacing={0.75} sx={{ flex: 1, minWidth: 0 }}>
                                <Typography variant="overline" color="text.secondary">Step {index + 1}</Typography>
                                <Button component={RouterLink} to={step.path} variant={index === 3 && hasRoadmap ? "contained" : "outlined"} sx={{ justifyContent: "flex-start" }}>
                                    {step.title}
                                </Button>
                                <Typography variant="body2">{step.description}</Typography>
                                <Typography variant="caption" color="text.secondary">{status}</Typography>
                                {index === 3 && hasRoadmap && <LinearProgress aria-label="Learning progress" variant="determinate" value={progress} />}
                            </Stack>
                        );
                    })}
                </Stack>
            </CardContent>
        </Card>
    );
}
