import { useCallback, useEffect, useRef, useState } from "react";
import { Alert, Button, Card, CardContent, CircularProgress, Stack, TextField, Typography } from "@mui/material";
import { useNavigate } from "react-router-dom";

import { catalogErrorMessage, searchCatalogOccupations, type CatalogOccupationSummary } from "../api/catalogApi";
import { generateActiveTargetRoadmap, selectCatalogOccupation } from "../api/targetApi";
import { useWorkflow } from "../contexts/WorkflowContext";

export default function RoleCatalog() {
    const navigate = useNavigate();
    const { refreshTarget, setLearningPlan } = useWorkflow();
    const [search, setSearch] = useState("");
    const [items, setItems] = useState<CatalogOccupationSummary[]>([]);
    const [loading, setLoading] = useState(true);
    const [submitting, setSubmitting] = useState<string | null>(null);
    const [error, setError] = useState<string | null>(null);
    const requestRef = useRef<AbortController | null>(null);

    const load = useCallback(async (term: string) => {
        requestRef.current?.abort();
        const controller = new AbortController();
        requestRef.current = controller;
        setLoading(true);
        setError(null);
        try {
            const page = await searchCatalogOccupations({ search: term.trim() || undefined, page_size: 25, signal: controller.signal });
            if (!controller.signal.aborted) setItems(page.items);
        } catch (reason: unknown) {
            if (!controller.signal.aborted) {
                setItems([]);
                setError(catalogErrorMessage(reason));
            }
        } finally {
            if (!controller.signal.aborted) setLoading(false);
        }
    }, []);

    useEffect(() => {
        void load("");
        return () => requestRef.current?.abort();
    }, [load]);

    const choose = async (occupation: CatalogOccupationSummary) => {
        if (submitting) return;
        setSubmitting(occupation.occupation_key);
        setError(null);
        try {
            await selectCatalogOccupation(occupation.occupation_key);
            const roadmap = await generateActiveTargetRoadmap();
            await refreshTarget();
            // refreshTarget deliberately discards a plan whose roadmap id no
            // longer matches the server-owned target.  Persist the newly
            // generated response after that reconciliation so navigation to
            // /roadmap cannot fall through to the empty state.
            setLearningPlan(roadmap);
            navigate("/roadmap");
        } catch (reason: unknown) {
            setError(catalogErrorMessage(reason) || "The catalog occupation could not become your target. Please retry.");
        } finally {
            setSubmitting(null);
        }
    };

    return (
        <Stack spacing={3} component="section" aria-labelledby="role-catalog-heading">
            <div>
                <Typography id="role-catalog-heading" variant="h4" fontWeight={700}>Role catalog</Typography>
                <Typography color="text.secondary">Search source-backed occupations and use one as your candidate target. Requirements come only from the approved catalog import.</Typography>
            </div>
            <Stack direction={{ xs: "column", sm: "row" }} spacing={1} component="form" onSubmit={(event) => { event.preventDefault(); void load(search); }}>
                <TextField fullWidth label="Search occupations" value={search} onChange={(event) => setSearch(event.target.value)} inputProps={{ maxLength: 120 }} />
                <Button type="submit" variant="outlined" disabled={loading}>Search</Button>
            </Stack>
            {error && <Alert severity="error" role="alert" action={<Button color="inherit" size="small" onClick={() => void load(search)}>Retry</Button>}>{error}</Alert>}
            {loading && <Typography role="status">Loading role catalog…</Typography>}
            {!loading && !error && items.length === 0 && <Alert severity="info" role="status">No approved occupations match this search.</Alert>}
            <Stack spacing={2} role="list" aria-label="Catalog occupations">
                {items.map((occupation) => (
                    <Card key={occupation.occupation_key} role="listitem" variant="outlined">
                        <CardContent>
                            <Typography variant="h6">{occupation.label}</Typography>
                            <Typography variant="body2" color="text.secondary">{occupation.category_key || "General occupation"} · Source {occupation.source_key} {occupation.source_version}</Typography>
                            <Button sx={{ mt: 2 }} variant="contained" onClick={() => void choose(occupation)} disabled={submitting !== null}>
                                {submitting === occupation.occupation_key ? <CircularProgress size={18} aria-label="Selecting occupation" /> : "Use as target"}
                            </Button>
                        </CardContent>
                    </Card>
                ))}
            </Stack>
        </Stack>
    );
}
