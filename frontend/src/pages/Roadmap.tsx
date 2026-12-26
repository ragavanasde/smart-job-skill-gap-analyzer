import { useLocation, Link as RouterLink } from "react-router-dom";
import {
    Alert,
    Box,
    Button,
    Card,
    CardContent,
    Chip,
    Divider,
    LinearProgress,
    Stack,
    Typography,
    List,
    ListItem,
    ListItemText,
    Link as MuiLink,
} from "@mui/material";
import { useEffect, useState } from "react";

import type { RoadmapResponse } from "../services/roadmapService";
import { useWorkflow } from "../contexts/WorkflowContext";
import CandidateWorkflow from "../components/CandidateWorkflow";
import { EmptyState, ErrorState, LoadingState } from "../components/PageState";
import LearningRecommendationsPanel from "../components/LearningRecommendationsPanel";
import { safeExternalUrl } from "../utils/externalUrl";

function textForTopic(topic: string | { title?: string; name?: string; description?: string }) {
    return typeof topic === "string" ? topic : topic.title || topic.name || "Unnamed Topic";
}

function descriptionForTopic(topic: string | { title?: string; name?: string; description?: string }) {
    return typeof topic === "string" ? "" : topic.description || "";
}

export default function Roadmap() {
    const location = useLocation();
    const { learningPlan, setLearningPlan, activeTarget, roadmapProgress, targetReady } = useWorkflow();
    const [roadmap, setRoadmap] = useState<RoadmapResponse | null>(learningPlan);
    const [error, setError] = useState<string | null>(null);

    useEffect(() => {
        if (location.state && targetReady) {
            const state = location.state as RoadmapResponse;
            if (state?.roadmap_id && state?.roadmap && state.roadmap_id === activeTarget?.roadmap_id) {
                setRoadmap(state);
                setLearningPlan(state);
                setError(null);
                return;
            }
            setError("This roadmap does not match your current active target.");
        }
    }, [activeTarget?.roadmap_id, location.state, setLearningPlan, targetReady]);

    useEffect(() => {
        if (!location.state && learningPlan) {
            setRoadmap(learningPlan);
        }
    }, [learningPlan, location.state]);

    if (!targetReady) return <LoadingState label="Loading your active target and roadmap" />;
    if (!roadmap && error) return <ErrorState message={error} />;
    if (!roadmap) return (
        <Stack spacing={3}>
            <EmptyState title="No roadmap yet" description="Choose a listed job or provide a job description to generate your plan." action={<Button component={RouterLink} to="/jobs" variant="contained">Choose target</Button>} />
            <LearningRecommendationsPanel scopeKey="no-active-target" />
        </Stack>
    );

    return (
        <Box maxWidth={1200} mx="auto" mt={4} px={2}>
            {error && <Alert severity="error" sx={{ mb: 2 }} onClose={() => setError(null)}>{error}</Alert>}
            <Stack direction="row" spacing={1} alignItems="center" sx={{ mb: 1 }} useFlexGap flexWrap="wrap">
                <Typography variant="h4" fontWeight="bold">
                    {roadmap.company}
                </Typography>
                {activeTarget && (
                    <Chip
                        size="small"
                        label={activeTarget.source_type === "scraped" ? "Scraped Company" : "Custom Job Description"}
                    />
                )}
            </Stack>

            <Typography color="text.secondary" mb={3}>
                {roadmap.role}
            </Typography>

            <CandidateWorkflow activeTarget={activeTarget} hasRoadmap progress={roadmapProgress} />

            <LearningRecommendationsPanel
                scopeKey={activeTarget ? `${activeTarget.id}:${activeTarget.roadmap_id || "no-roadmap"}` : "no-active-target"}
            />

            <Card sx={{ mt: 3 }}>
                <CardContent>
                    <Typography variant="h6">Job Match</Typography>
                    <LinearProgress
                        variant="determinate"
                        value={roadmap.match_percentage}
                        sx={{ height: 10, borderRadius: 5, my: 2 }}
                    />
                    <Typography>{roadmap.match_percentage}%</Typography>

                    <Divider sx={{ my: 3 }} />

                    <Stack direction="row" spacing={2} mb={3}>
                        <Chip color="primary" label={`XP ${roadmap.total_xp}`} />
                        <Chip color="secondary" label={roadmap.current_level?.title || "N/A"} />
                        <Chip label={`${roadmap.estimated_days} Days`} />
                    </Stack>
                </CardContent>
            </Card>

            <Box mt={4}>
                {roadmap.roadmap.map((skill) => (
                    <Card key={skill.skill} sx={{ mb: 3 }}>
                        <CardContent>
                            <Stack direction="row" justifyContent="space-between">
                                <Typography variant="h5">
                                    {skill.skill}
                                </Typography>
                                <Chip label={skill.difficulty} />
                            </Stack>

                            <Typography color="text.secondary">
                                Priority {skill.priority} · {skill.category}
                            </Typography>

                            <Typography mt={2}>{skill.description}</Typography>

                            <Stack direction="row" spacing={2} mt={2} flexWrap="wrap" useFlexGap>
                                <Chip label={`XP ${skill.xp}`} color="primary" size="small" />
                                <Chip label={`${skill.estimated_days} days`} size="small" />
                                {skill.dependencies.map((dependency) => <Chip key={dependency} label={`Builds on ${dependency}`} size="small" variant="outlined" />)}
                            </Stack>

                            <Typography mt={2}>
                                Estimated Days: {skill.estimated_days}
                            </Typography>

                            <Divider sx={{ my: 2 }} />

                            <Typography variant="h6">Topics</Typography>
                            <List>
                                {skill.topics.map((topic, index) => (
                                    <ListItem key={index}>
                                        <ListItemText
                                            primary={textForTopic(topic)}
                                            secondary={descriptionForTopic(topic)}
                                        />
                                    </ListItem>
                                ))}
                            </List>

                            <Divider sx={{ my: 2 }} />

                            <Typography variant="h6">Resources</Typography>
                            <List>
                                {skill.resources.map((resource) => (
                                    <ListItem key={`${resource.type}-${resource.title}`}>
                                        <ListItemText
                                            primary={safeExternalUrl(resource.url) ? <MuiLink href={safeExternalUrl(resource.url) || undefined} target="_blank" rel="noopener noreferrer">{resource.title}</MuiLink> : `${resource.title} (link unavailable)`}
                                            secondary={resource.type}
                                        />
                                    </ListItem>
                                ))}
                            </List>

                            <Divider sx={{ my: 2 }} />

                            <Typography variant="h6">Projects</Typography>
                            <List>
                                {skill.projects.map((project, index) => (
                                    <ListItem key={index}>
                                        <ListItemText
                                            primary={project.title || project.name || "Unnamed Project"}
                                            secondary={project.description || ""}
                                        />
                                    </ListItem>
                                ))}
                            </List>

                            <Divider sx={{ my: 2 }} />

                            <Typography variant="h6">Milestones</Typography>
                            <List>
                                {skill.milestones.map((milestone) => (
                                    <ListItem key={milestone.title}>
                                        <ListItemText primary={milestone.title} secondary={milestone.description} />
                                    </ListItem>
                                ))}
                            </List>
                        </CardContent>
                    </Card>
                ))}
            </Box>
        </Box>
    );
}
