import { useCallback, useEffect, useMemo, useState } from "react";
import {
    Alert,
    Box,
    Button,
    Card,
    CardContent,
    Checkbox,
    Chip,
    Divider,
    LinearProgress,
    List,
    ListItem,
    ListItemText,
    Stack,
    Typography,
} from "@mui/material";
import { Link as RouterLink } from "react-router-dom";

import { getLearningProgress, getLearningResources, syncLearningProgress, updateLearningProgress, type LearningProgress, type LearningProgressItem, type LearningResource } from "../api/learningApi";
import { useWorkflow } from "../contexts/WorkflowContext";
import type { RoadmapSkill, RoadmapTopic } from "../services/roadmapService";
import CandidateWorkflow from "../components/CandidateWorkflow";
import { LoadingState } from "../components/PageState";
import LearningRecommendationsPanel from "../components/LearningRecommendationsPanel";

const MISSIONS = [
    ["watch-course", "Watch Course"],
    ["read-documentation", "Read Documentation"],
    ["solve-problems", "Solve Problems"],
    ["complete-quiz", "Complete Quiz"],
    ["build-mini-project", "Build Mini Project"],
] as const;

function slug(value: string) {
    return value.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
}

function topicDetails(topic: RoadmapTopic, index: number) {
    if (typeof topic === "string") return { key: `topic-${index + 1}-${slug(topic)}`, title: topic, description: "" };
    const title = topic.title || topic.name || `Topic ${index + 1}`;
    return { key: `topic-${index + 1}-${slug(title)}`, title, description: topic.description || "" };
}

function projectDetails(project: RoadmapSkill["projects"][number], index: number) {
    const title = typeof project === "string" ? project : project.title || project.name || `Project ${index + 1}`;
    return { key: `project-${index + 1}-${slug(title)}`, title, description: typeof project === "string" ? "" : project.description || "" };
}

function statusLabel(status: LearningProgressItem["status"]) {
    return status === "completed" ? "Completed" : status === "in_progress" ? "In Progress" : "Not Started";
}

export default function LearningDashboard() {
    const { learningPlan, activeTarget, setRoadmapProgress, targetReady } = useWorkflow();
    const [progress, setProgress] = useState<LearningProgress | null>(null);
    const [loading, setLoading] = useState(true);
    const [error, setError] = useState<string | null>(null);
    const [resources, setResources] = useState<LearningResource[]>([]);

    useEffect(() => { void getLearningResources().then(setResources).catch(() => setError("Unable to load learning resources.")); }, []);

    const loadProgress = useCallback(async () => {
        if (!learningPlan) return;
        setLoading(true);
        setError(null);
        try {
            const synced = await syncLearningProgress(learningPlan.roadmap_id, learningPlan.roadmap);
            setProgress(synced);
        } catch (requestError) {
            try {
                setProgress(await getLearningProgress(learningPlan.roadmap_id));
            } catch {
                setError(requestError instanceof Error ? requestError.message : "Unable to load learning progress.");
            }
        } finally {
            setLoading(false);
        }
    }, [learningPlan]);

    useEffect(() => { void loadProgress(); }, [loadProgress]);

    const updateItem = useCallback(async (item: Omit<LearningProgressItem, "xp_earned">) => {
        if (!learningPlan) return;
        try {
            setProgress(await updateLearningProgress(learningPlan.roadmap_id, item));
        } catch (requestError) {
            setError(requestError instanceof Error ? requestError.message : "Unable to save progress.");
        }
    }, [learningPlan]);

    const progressMap = useMemo(() => new Map((progress?.items || []).map((item) => [`${item.skill_key}:${item.item_type}:${item.item_key}`, item])), [progress]);
    const totalTopics = learningPlan?.roadmap.reduce((total, skill) => total + skill.topics.length, 0) || 0;
    const completedTopics = learningPlan?.roadmap.reduce((total, skill) => total + skill.topics.filter((topic, index) => progressMap.get(`${skill.skill_key}:topic:${topicDetails(topic, index).key}`)?.status === "completed").length, 0) || 0;

    useEffect(() => {
        setRoadmapProgress(totalTopics ? Math.round((completedTopics / totalTopics) * 100) : 0);
    }, [completedTopics, setRoadmapProgress, totalTopics]);

    const todayFocus = useMemo(() => {
        if (!learningPlan) return null;
        let topic: { skillName: string; title: string; skillKey: string; itemKey: string } | null = null;
        let mission: { skillName: string; title: string; skillKey: string; itemKey: string } | null = null;
        let project: { skillName: string; title: string; skillKey: string; itemKey: string } | null = null;
        for (const skill of learningPlan.roadmap) {
            if (!topic) {
                const inProgress = skill.topics.find((t, i) => progressMap.get(`${skill.skill_key}:topic:${topicDetails(t, i).key}`)?.status === "in_progress");
                const next = inProgress ?? skill.topics.find((t, i) => !progressMap.get(`${skill.skill_key}:topic:${topicDetails(t, i).key}`) || progressMap.get(`${skill.skill_key}:topic:${topicDetails(t, i).key}`)?.status === "not_started");
                if (next) { const d = topicDetails(next, skill.topics.indexOf(next)); topic = { skillName: skill.skill, title: d.title, skillKey: skill.skill_key, itemKey: d.key }; }
            }
            if (!mission) {
                const nextMission = MISSIONS.find(([key]) => !progressMap.get(`${skill.skill_key}:mission:${key}`) || progressMap.get(`${skill.skill_key}:mission:${key}`)?.status === "not_started");
                if (nextMission) mission = { skillName: skill.skill, title: nextMission[1], skillKey: skill.skill_key, itemKey: nextMission[0] };
            }
            if (!project) {
                const nextProject = skill.projects.find((p, i) => { const d = projectDetails(p, i); return !progressMap.get(`${skill.skill_key}:project:${d.key}`) || progressMap.get(`${skill.skill_key}:project:${d.key}`)?.status === "not_started"; });
                if (nextProject) { const idx = skill.projects.indexOf(nextProject); const d = projectDetails(nextProject, idx); project = { skillName: skill.skill, title: d.title, skillKey: skill.skill_key, itemKey: d.key }; }
            }
            if (topic && mission && project) break;
        }
        return { topic, mission, project };
    }, [learningPlan, progressMap]);

    if (!targetReady) return <LoadingState label="Loading your active target and learning plan" />;

    if (!learningPlan) {
        return (
            <Stack spacing={3}>
                <Alert severity="info" action={<Button component={RouterLink} to="/jobs" color="inherit">Choose Target</Button>}>Select a scraped company or paste a custom job description to start learning.</Alert>
                <LearningRecommendationsPanel scopeKey="no-active-target" />
            </Stack>
        );
    }

    if (loading && !progress) {
        return <LoadingState label="Loading saved learning progress" />;
    }

    return (
        <Stack spacing={3}>
            <Box>
                <Typography variant="h4" sx={{ fontWeight: 700 }}>Learning Dashboard</Typography>
                <Stack direction="row" spacing={1} alignItems="center" sx={{ mt: 0.5 }}>
                    <Typography color="text.secondary">{learningPlan.company} · {learningPlan.role}</Typography>
                    {activeTarget && (
                        <Chip
                            size="small"
                            label={activeTarget.source_type === "scraped" ? "Scraped Company" : "Custom Job Description"}
                        />
                    )}
                </Stack>
            </Box>
            <CandidateWorkflow activeTarget={activeTarget} hasRoadmap progress={totalTopics ? Math.round((completedTopics / totalTopics) * 100) : 0} />
            {error && <Alert severity="error" onClose={() => setError(null)}>{error}</Alert>}
            <Card><CardContent><Stack spacing={1.25}>
                <Stack direction="row" sx={{ justifyContent: "space-between", alignItems: "center" }}>
                    <Typography variant="h6">Plan completion</Typography>
                    <Chip color="primary" label={`${totalTopics ? Math.round((completedTopics / totalTopics) * 100) : 0}% complete`} />
                </Stack>
                <LinearProgress variant="determinate" value={totalTopics ? (completedTopics / totalTopics) * 100 : 0} />
                <Typography variant="body2" color="text.secondary">{completedTopics} of {totalTopics} topics completed · {learningPlan.estimated_days} estimated days</Typography>
            </Stack></CardContent></Card>
            {todayFocus && (todayFocus.topic || todayFocus.mission || todayFocus.project) && (
                <Card sx={{ border: "2px solid", borderColor: "primary.main", borderRadius: 2 }}>
                    <CardContent>
                        <Stack direction="row" spacing={1} alignItems="center" sx={{ mb: 1.5 }}>
                            <Typography variant="h6" sx={{ flex: 1 }}>Today's Focus</Typography>
                            <Chip label="Start here" color="primary" size="small" />
                        </Stack>
                        <Stack spacing={1}>
                            {todayFocus.topic && (
                                <Box sx={{ p: 1.5, borderRadius: 1, bgcolor: "action.hover" }}>
                                    <Typography variant="caption" color="text.secondary">TOPIC · {todayFocus.topic.skillName}</Typography>
                                    <Typography fontWeight={600}>{todayFocus.topic.title}</Typography>
                                    <Button size="small" sx={{ mt: 0.5 }} onClick={() => void updateItem({ skill_key: todayFocus.topic!.skillKey, item_type: "topic", item_key: todayFocus.topic!.itemKey, status: "in_progress" })}>Start Topic</Button>
                                </Box>
                            )}
                            {todayFocus.mission && (
                                <Box sx={{ p: 1.5, borderRadius: 1, bgcolor: "action.hover" }}>
                                    <Typography variant="caption" color="text.secondary">MISSION · {todayFocus.mission.skillName}</Typography>
                                    <Typography fontWeight={600}>{todayFocus.mission.title}</Typography>
                                    <Button size="small" sx={{ mt: 0.5 }} onClick={() => void updateItem({ skill_key: todayFocus.mission!.skillKey, item_type: "mission", item_key: todayFocus.mission!.itemKey, status: "completed" })}>Mark Complete</Button>
                                </Box>
                            )}
                            {todayFocus.project && (
                                <Box sx={{ p: 1.5, borderRadius: 1, bgcolor: "action.hover" }}>
                                    <Typography variant="caption" color="text.secondary">PROJECT · {todayFocus.project.skillName}</Typography>
                                    <Typography fontWeight={600}>{todayFocus.project.title}</Typography>
                                    <Button size="small" sx={{ mt: 0.5 }} onClick={() => void updateItem({ skill_key: todayFocus.project!.skillKey, item_type: "project", item_key: todayFocus.project!.itemKey, status: "in_progress" })}>Start Project</Button>
                                </Box>
                            )}
                        </Stack>
                    </CardContent>
                </Card>
            )}
            {progress?.gamification && <GamificationSummary gamification={progress.gamification} />}
            <Card><CardContent><Typography variant="h5" gutterBottom>Verified learning resources</Typography><Stack spacing={1}>{resources.map((resource) => <Box key={resource.id}>{resource.url ? <Typography component="a" href={resource.url} target="_blank" rel="noreferrer" fontWeight={700}>{resource.title}</Typography> : <Typography fontWeight={700}>{resource.title} (link unavailable)</Typography>}<Typography variant="body2" color="text.secondary">{resource.skill} · {resource.resource_type} · {resource.description}</Typography></Box>)}{!resources.length && <Typography color="text.secondary">No verified learning resources are available yet.</Typography>}</Stack></CardContent></Card>
                    <LearningRecommendationsPanel
                        scopeKey={activeTarget ? `${activeTarget.id}:${activeTarget.roadmap_id || "no-roadmap"}` : "no-active-target"}
                    />
            {learningPlan.roadmap.map((skill) => <LearningSkillCard key={skill.skill_key} skill={skill} progressMap={progressMap} onUpdate={updateItem} />)}
        </Stack>
    );
}

function GamificationSummary({ gamification }: { gamification: LearningProgress["gamification"] }) {
    const goalValue = (progressValue: number, target: number) => target ? Math.min(100, (progressValue / target) * 100) : 0;
    return <Card variant="outlined"><CardContent><Box component="details">
        <Typography component="summary" fontWeight={700} sx={{ cursor: "pointer" }}>Optional milestones and achievements</Typography>
        <Typography variant="body2" color="text.secondary" sx={{ mt: 1 }}>Progress completion remains the primary learning measure. These personal milestones do not affect hiring suitability.</Typography>
        <Stack spacing={2} sx={{ mt: 2 }}>
            <Typography>Learning streak: {gamification.current_streak} days · personal best {gamification.longest_streak} days · Level {gamification.current_level.level} {gamification.current_level.title} · {gamification.total_xp} XP</Typography>
            <Box><Typography variant="body2">Daily goal: {gamification.daily_goal.progress} of {gamification.daily_goal.target} completions</Typography><LinearProgress aria-label="Daily optional milestone" sx={{ mt: 0.5 }} variant="determinate" value={goalValue(gamification.daily_goal.progress, gamification.daily_goal.target)} /></Box>
            <Box><Typography variant="body2">Weekly goal: {gamification.weekly_goal.progress} of {gamification.weekly_goal.target} completions</Typography><LinearProgress aria-label="Weekly optional milestone" sx={{ mt: 0.5 }} variant="determinate" value={goalValue(gamification.weekly_goal.progress, gamification.weekly_goal.target)} /></Box>
            <Box><Typography variant="body2" fontWeight={700}>Badges and achievements</Typography>{gamification.badges.length ? <Stack direction="row" flexWrap="wrap" useFlexGap spacing={1} sx={{ mt: 1 }}>{gamification.badges.map((badge) => <Chip key={badge.key} size="small" variant="outlined" label={badge.name} title={badge.description} />)}</Stack> : <Typography variant="body2" color="text.secondary">No optional badges yet.</Typography>}</Box>
        </Stack>
    </Box></CardContent></Card>;
}

function LearningSkillCard({ skill, progressMap, onUpdate }: { skill: RoadmapSkill; progressMap: Map<string, LearningProgressItem>; onUpdate: (item: Omit<LearningProgressItem, "xp_earned">) => Promise<void> }) {
    const completedTopics = skill.topics.filter((topic, index) => progressMap.get(`${skill.skill_key}:topic:${topicDetails(topic, index).key}`)?.status === "completed").length;
    const topicProgress = skill.topics.length ? (completedTopics / skill.topics.length) * 100 : 0;
    const itemStatus = (type: LearningProgressItem["item_type"], key: string) => progressMap.get(`${skill.skill_key}:${type}:${key}`)?.status || "not_started";

    return <Card><CardContent><Stack spacing={2}>
        <Stack direction={{ xs: "column", sm: "row" }} sx={{ justifyContent: "space-between", gap: 1 }}>
            <Box><Typography variant="h5">{skill.skill}</Typography><Typography color="text.secondary">{skill.difficulty} · {skill.estimated_days} days · {skill.xp} roadmap XP</Typography></Box>
            <Chip label={`${Math.round(topicProgress)}%`} color={topicProgress === 100 ? "success" : "default"} />
        </Stack>
        <LinearProgress variant="determinate" value={topicProgress} />
        <Typography variant="h6">Topics</Typography>
        <List disablePadding>{skill.topics.map((topic, index) => { const details = topicDetails(topic, index); const status = itemStatus("topic", details.key); return <ListItem key={details.key} disableGutters secondaryAction={<Stack direction="row" sx={{ alignItems: "center" }}><Button size="small" onClick={() => void onUpdate({ skill_key: skill.skill_key, item_type: "topic", item_key: details.key, status: status === "not_started" ? "in_progress" : "not_started" })}>{status === "in_progress" ? "Pause" : status === "completed" ? "Review" : "Start"}</Button><Checkbox edge="end" checked={status === "completed"} onChange={(event) => void onUpdate({ skill_key: skill.skill_key, item_type: "topic", item_key: details.key, status: event.target.checked ? "completed" : "not_started" })} /></Stack>}><ListItemText primary={details.title} secondary={`${details.description || "Study this topic and apply it in practice."} · ${statusLabel(status)}`} /></ListItem>; })}</List>
        <Divider />
        <Typography variant="h6">Practice Missions</Typography>
        <Stack direction="row" flexWrap="wrap" useFlexGap spacing={1}>{MISSIONS.map(([key, title]) => { const status = itemStatus("mission", key); return <Button key={key} size="small" variant={status === "completed" ? "contained" : "outlined"} color={status === "completed" ? "success" : "primary"} onClick={() => void onUpdate({ skill_key: skill.skill_key, item_type: "mission", item_key: key, status: status === "completed" ? "not_started" : "completed" })}>{title}</Button>; })}</Stack>
        <Divider />
        <Typography variant="h6">Projects</Typography>
        <Stack spacing={1.25}>{skill.projects.map((project, index) => { const details = projectDetails(project, index); const status = itemStatus("project", details.key); const previous = index > 0 ? projectDetails(skill.projects[index - 1], index - 1) : null; const locked = Boolean(previous && itemStatus("project", previous.key) !== "completed"); const nextStatus = status === "not_started" ? "in_progress" : status === "in_progress" ? "completed" : "not_started"; return <Card key={details.key} variant="outlined"><CardContent><Stack direction={{ xs: "column", sm: "row" }} sx={{ justifyContent: "space-between", gap: 1 }}><Box><Typography fontWeight={700}>{details.title}</Typography><Typography variant="body2" color="text.secondary">{details.description}</Typography></Box><Button disabled={locked} variant={status === "completed" ? "contained" : "outlined"} color={status === "completed" ? "success" : "primary"} onClick={() => void onUpdate({ skill_key: skill.skill_key, item_type: "project", item_key: details.key, status: nextStatus })}>{locked ? "Locked" : status === "completed" ? "Completed" : status === "in_progress" ? "Complete Project" : "Start Project"}</Button></Stack></CardContent></Card>; })}</Stack>
    </Stack></CardContent></Card>;
}
