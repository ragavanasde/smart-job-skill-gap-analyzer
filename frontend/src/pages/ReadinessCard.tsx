import { useEffect, useState } from "react";
import {
    Alert,
    Box,
    Card,
    CardContent,
    Chip,
    CircularProgress,
    Container,
    LinearProgress,
    Stack,
    Typography,
} from "@mui/material";

import {
    getPublicReadinessCard,
    type PublicReadinessCard as PublicReadinessCardData,
} from "../api/careerGpsApi";

const unavailableMessage = "This readiness card is unavailable or has expired.";

function takeTokenFromFragment(): string | null {
    const rawFragment = window.location.hash.slice(1);
    window.history.replaceState(null, "", "/readiness-card");
    if (!rawFragment) return null;
    try {
        return decodeURIComponent(rawFragment);
    } catch {
        return null;
    }
}

export default function ReadinessCard() {
    const [card, setCard] = useState<PublicReadinessCardData | null>(null);
    const [loading, setLoading] = useState(true);
    const [unavailable, setUnavailable] = useState(false);

    useEffect(() => {
        document.title = "Shared readiness summary";
        const token = takeTokenFromFragment();
        if (!token) {
            setUnavailable(true);
            setLoading(false);
            return;
        }

        void getPublicReadinessCard(token)
            .then(setCard)
            .catch(() => setUnavailable(true))
            .finally(() => setLoading(false));
    }, []);

    return (
        <Box sx={{ minHeight: "100vh", bgcolor: "grey.50", py: { xs: 4, md: 8 } }}>
            <Container maxWidth="sm">
                <Stack spacing={3}>
                    <Box>
                        <Typography variant="h4" component="h1" fontWeight={700}>
                            Shared readiness summary
                        </Typography>
                        <Typography color="text.secondary">
                            A short-lived, candidate-approved snapshot. It does not include contact details,
                            resume content, application history, or account access.
                        </Typography>
                    </Box>

                    {loading && (
                        <Box role="status" aria-label="Loading readiness card" sx={{ py: 8, textAlign: "center" }}>
                            <CircularProgress />
                        </Box>
                    )}
                    {!loading && unavailable && <Alert severity="info">{unavailableMessage}</Alert>}
                    {!loading && card && (
                        <Card>
                            <CardContent>
                                <Stack spacing={2.5}>
                                    <Box>
                                        <Typography variant="h5" fontWeight={700}>{card.name}</Typography>
                                        <Typography color="text.secondary">
                                            {[card.target_role, card.target_company].filter(Boolean).join(" at ") || "No target disclosed"}
                                        </Typography>
                                    </Box>
                                    <Box>
                                        <Typography fontWeight={600}>Readiness score</Typography>
                                        <Typography variant="h3" fontWeight={700}>
                                            {card.readiness_score == null ? "Not available" : `${card.readiness_score}%`}
                                        </Typography>
                                    </Box>
                                    <Box>
                                        <Typography fontWeight={600}>Learning progress: {card.learning_progress}%</Typography>
                                        <LinearProgress variant="determinate" value={card.learning_progress} sx={{ mt: 1 }} />
                                    </Box>
                                    <Box>
                                        <Typography fontWeight={600} gutterBottom>Top skills</Typography>
                                        <Stack direction="row" spacing={1} useFlexGap flexWrap="wrap">
                                            {card.top_skills.length
                                                ? card.top_skills.map((skill) => <Chip key={skill} label={skill} />)
                                                : <Typography color="text.secondary">No skills disclosed</Typography>}
                                        </Stack>
                                    </Box>
                                    <Stack direction={{ xs: "column", sm: "row" }} spacing={2}>
                                        <Box sx={{ flex: 1 }}>
                                            <Typography color="text.secondary">Career path</Typography>
                                            <Typography fontWeight={600}>{card.career_path || "Not available"}</Typography>
                                        </Box>
                                        <Box sx={{ flex: 1 }}>
                                            <Typography color="text.secondary">Experience points</Typography>
                                            <Typography fontWeight={600}>{card.xp}</Typography>
                                        </Box>
                                    </Stack>
                                </Stack>
                            </CardContent>
                        </Card>
                    )}
                </Stack>
            </Container>
        </Box>
    );
}
