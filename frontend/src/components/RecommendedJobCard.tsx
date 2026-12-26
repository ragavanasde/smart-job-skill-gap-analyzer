import {
    Card,
    CardContent,
    Typography,
    Box,
    Chip,
    LinearProgress,
    Stack,
    Button,
    Dialog,
    DialogTitle,
    DialogContent,
    DialogActions,
    TextField,
} from "@mui/material";
import { useNavigate } from "react-router-dom";
import { useState } from "react";
import type { RecommendedJob } from "../types/resume";
import { useWorkflow } from "../contexts/WorkflowContext";

interface Props {
    job: RecommendedJob;
}

function buildEmailDraft(job: RecommendedJob): string {
    const skills = job.matched_skills.slice(0, 5).join(", ");
    return `Subject: Application for ${job.job_title} at ${job.company}

Dear Hiring Team,

I am writing to express my interest in the ${job.job_title} position at ${job.company}.

My background includes hands-on experience with ${skills || "relevant technologies"}, which aligns well with the requirements for this role. I am confident that my skills and enthusiasm make me a strong candidate.

I would welcome the opportunity to discuss how I can contribute to your team. Please find my resume attached.

Thank you for your time and consideration.

Best regards,
[Your Name]
[Your Email] | [Your Phone]`;
}

export default function RecommendedJobCard({ job }: Props) {
    const navigate = useNavigate();
    const { selectScrapedTarget } = useWorkflow();
    const [loading, setLoading] = useState(false);
    const [error, setError] = useState<string | null>(null);
    const [emailOpen, setEmailOpen] = useState(false);
    const [emailText, setEmailText] = useState("");
    const [copied, setCopied] = useState(false);

    const handleGenerateRoadmap = async () => {
        setLoading(true);
        setError(null);
        try {
            const { roadmap } = await selectScrapedTarget(job.job_id);
            navigate("/learning", { state: roadmap });
        } catch (requestError) {
            setError(requestError instanceof Error ? requestError.message : "Could not generate the learning roadmap.");
        } finally {
            setLoading(false);
        }
    };

    const handleOpenEmail = () => {
        setEmailText(buildEmailDraft(job));
        setCopied(false);
        setEmailOpen(true);
    };

    const handleCopy = async () => {
        await navigator.clipboard.writeText(emailText);
        setCopied(true);
    };

    return (
        <Card elevation={2} sx={{ borderRadius: 2, height: "100%" }}>
            <CardContent>
                <Box sx={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", mb: 1 }}>
                    <div>
                        <Typography variant="h6">{job.job_title}</Typography>
                        <Typography color="text.secondary" variant="body2">
                            {job.company}
                        </Typography>
                        <Typography color="text.secondary" variant="caption">
                            {job.location}
                        </Typography>
                        {job.ats_tier && (
                            <Chip
                                label={`ATS: ${job.ats_tier}`}
                                size="small"
                                sx={{ mt: 0.5, fontSize: "0.65rem", height: 18, backgroundColor: "#f3e5f5", color: "#6a1b9a" }}
                            />
                        )}
                    </div>

                    <Box sx={{ textAlign: "right" }}>
                        <Typography variant="subtitle1">{job.match_percentage}%</Typography>
                        <Typography variant="caption" color="text.secondary">
                            Match
                        </Typography>
                    </Box>
                </Box>

                <Box sx={{ mb: 1 }}>
                    <LinearProgress variant="determinate" value={job.match_percentage} />
                </Box>

                <Stack direction="row" spacing={1} useFlexGap sx={{ flexWrap: "wrap", mb: 1 }}>
                    {job.matched_skills.map((s) => (
                        <Chip key={s} label={s} size="small" sx={{ backgroundColor: "#c8e6c9", color: "#1b5e20", fontWeight: 500 }} />
                    ))}
                    {job.missing_skills.map((s) => (
                        <Chip key={s} label={s} size="small" sx={{ backgroundColor: "#ffcdd2", color: "#b71c1c", fontWeight: 500 }} />
                    ))}
                </Stack>

                {error && (
                    <Typography color="error" variant="caption" display="block" sx={{ mb: 1 }}>
                        {error}
                    </Typography>
                )}

                <Stack direction="row" spacing={1} flexWrap="wrap" useFlexGap>
                    <Button
                        size="small"
                        component="a"
                        href={job.url}
                        target="_blank"
                        rel="noopener noreferrer"
                    >
                        View Job
                    </Button>
                    <Button size="small" onClick={handleOpenEmail}>Draft Email</Button>
                    <Button size="small" variant="contained" disabled={loading} onClick={() => void handleGenerateRoadmap()}>
                        {loading ? "Preparing…" : "Set Target & Learn"}
                    </Button>
                </Stack>
            </CardContent>

            {/* Email Draft Dialog */}
            <Dialog open={emailOpen} onClose={() => setEmailOpen(false)} maxWidth="sm" fullWidth>
                <DialogTitle>Cold Email Draft — {job.job_title} at {job.company}</DialogTitle>
                <DialogContent>
                    <Typography variant="caption" color="text.secondary" sx={{ mb: 1, display: "block" }}>
                        Pre-filled with your matched skills. Edit before sending.
                    </Typography>
                    <TextField
                        multiline
                        fullWidth
                        minRows={14}
                        value={emailText}
                        onChange={(e) => setEmailText(e.target.value)}
                        sx={{ fontFamily: "monospace" }}
                    />
                </DialogContent>
                <DialogActions>
                    <Button onClick={() => setEmailOpen(false)}>Close</Button>
                    <Button variant="contained" onClick={() => void handleCopy()}>
                        {copied ? "Copied!" : "Copy to Clipboard"}
                    </Button>
                </DialogActions>
            </Dialog>
        </Card>
    );
}
