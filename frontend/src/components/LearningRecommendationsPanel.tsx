import { useCallback, useEffect, useRef, useState } from "react";
import {
    Alert,
    Box,
    Button,
    Card,
    CardContent,
    Chip,
    Divider,
    Link as MuiLink,
    Stack,
    Typography,
} from "@mui/material";
import axios from "axios";

import { getLearningRecommendations, type LearningRecommendations } from "../api/learningApi";
import useSensitiveRequestScope, { isAuthorizationLoss } from "../hooks/useSensitiveRequestScope";
import { safeExternalUrl } from "../utils/externalUrl";

function recommendationError(error: unknown): string {
    if (axios.isAxiosError(error)) {
        const detail = error.response?.data?.detail;
        if (detail === "TARGET_STALE") return "Your target changed. Reload recommendations for the current target.";
        if (detail === "CATALOG_CHANGED") return "The curated catalog changed. Reload to receive a stable recommendation page.";
        if (typeof detail === "string" && detail) return detail;
    }
    return "Recommendations are temporarily unavailable.";
}

function costLabel(learning: string, certificate: string) {
    return `Learning: ${learning} · Certificate: ${certificate}`;
}

export default function LearningRecommendationsPanel({ scopeKey }: { scopeKey: string }) {
    const [data, setData] = useState<LearningRecommendations | null>(null);
    const [cursor, setCursor] = useState<string | null>(null);
    const [loading, setLoading] = useState(true);
    const [error, setError] = useState<string | null>(null);
    const sequence = useRef(0);
    const { begin } = useSensitiveRequestScope(`learning-recommendations:${scopeKey}`);

    useEffect(() => {
        sequence.current += 1;
        setData(null);
        setCursor(null);
        setError(null);
        setLoading(true);
    }, [scopeKey]);

    const load = useCallback(async (nextCursor: string | null = null) => {
        const sequenceId = ++sequence.current;
        const request = begin();
        setLoading(true);
        setError(null);
        if (!nextCursor) {
            setData(null);
            setCursor(null);
        }
        try {
            const result = await getLearningRecommendations({ cursor: nextCursor, signal: request.signal });
            if (!request.isCurrent() || sequenceId !== sequence.current) return;
            setData(result);
            setCursor(nextCursor);
        } catch (caught) {
            if (!request.isCurrent() || sequenceId !== sequence.current || axios.isCancel(caught)) return;
            if (isAuthorizationLoss(caught)) setData(null);
            setError(recommendationError(caught));
            if (!nextCursor) setData(null);
        } finally {
            request.release();
            if (request.isCurrent() && sequenceId === sequence.current) setLoading(false);
        }
    }, [begin, scopeKey]);

    useEffect(() => {
        void load();
    }, [load]);

    return (
        <Card component="section" aria-labelledby="learning-recommendations-title">
            <CardContent>
                <Stack spacing={2}>
                    <Box>
                        <Typography id="learning-recommendations-title" variant="h5">Curated recommendations</Typography>
                        <Typography color="text.secondary" sx={{ mt: 0.5 }}>
                            Server-ranked resources for the missing skills in your active target. Recommendations never use premium, commission or hiring signals.
                        </Typography>
                    </Box>
                    {loading && !data && <Typography role="status">Loading recommendations…</Typography>}
                    {error && <Alert severity="error" role="alert" action={<Button color="inherit" onClick={() => void load(cursor)}>Retry</Button>}>{error}</Alert>}
                    {!loading && !error && data?.reason === "NO_ACTIVE_TARGET" && (
                        <Alert severity="info">Choose an active target to receive skill-based recommendations.</Alert>
                    )}
                    {!loading && !error && data && data.groups.length === 0 && data.reason !== "NO_ACTIVE_TARGET" && (
                        <Alert severity="info">No approved learning resources are available for the current skill gaps.</Alert>
                    )}
                    {data?.groups.map((group) => (
                        <Box key={group.skill_key} component="section" aria-labelledby={`recommendation-${group.skill_key}`}>
                            <Stack direction={{ xs: "column", sm: "row" }} spacing={1} alignItems={{ sm: "center" }} sx={{ mb: 1 }}>
                                <Typography id={`recommendation-${group.skill_key}`} variant="h6">{group.skill}</Typography>
                                <Chip size="small" label={`${group.priority} priority`} />
                            </Stack>
                            <Typography variant="body2" color="text.secondary" sx={{ mb: 1.5 }}>{group.reason}</Typography>
                            <Stack spacing={1.5}>
                                {group.items.map((item) => {
                                    const safeUrl = safeExternalUrl(item.safe_url);
                                    return (
                                        <Box key={item.resource_id} data-testid="learning-recommendation-item" sx={{ p: 1.5, border: "1px solid", borderColor: "divider", borderRadius: 1 }}>
                                            {safeUrl ? <MuiLink href={safeUrl} target="_blank" rel="noopener noreferrer" fontWeight={700}>{item.title}</MuiLink> : <Typography fontWeight={700}>{item.title} (link unavailable)</Typography>}
                                            <Typography variant="body2" color="text.secondary">{item.provider} · {item.resource_kind} · {item.difficulty}</Typography>
                                            <Typography variant="body2">{costLabel(item.learning_cost, item.certificate_cost)}</Typography>
                                            {item.estimated_hours != null && <Typography variant="body2" color="text.secondary">Estimated effort: {item.estimated_hours} hours</Typography>}
                                            {item.credential_outcome && <Typography variant="body2" color="text.secondary">Credential outcome: {item.credential_outcome}</Typography>}
                                        </Box>
                                    );
                                })}
                            </Stack>
                            <Divider sx={{ mt: 2 }} />
                        </Box>
                    ))}
                    {data?.next_cursor && (
                        <Button variant="outlined" onClick={() => void load(data.next_cursor)} disabled={loading}>
                            {loading ? "Loading…" : "Next recommendation page"}
                        </Button>
                    )}
                </Stack>
            </CardContent>
        </Card>
    );
}
