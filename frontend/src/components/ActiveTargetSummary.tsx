import { Button, Card, CardContent, Chip, Stack, Typography } from "@mui/material";
import { Link as RouterLink } from "react-router-dom";

import type { ActiveTarget } from "../types/target";
import { EmptyState } from "./PageState";

export default function ActiveTargetSummary({ target, compact = false }: { target: ActiveTarget | null; compact?: boolean }) {
    if (!target) {
        return (
            <EmptyState
                title="Choose a career target"
                description="Select a listed job or provide a job description before generating a roadmap."
                action={<Button component={RouterLink} to="/jobs" variant="contained">Choose target</Button>}
            />
        );
    }

    return (
        <Card component="section" variant="outlined" aria-labelledby="active-target-summary-heading">
            <CardContent>
                <Stack direction={{ xs: "column", sm: "row" }} spacing={2} sx={{ alignItems: { sm: "center" } }}>
                    <Stack spacing={0.5} sx={{ flex: 1, minWidth: 0 }}>
                        <Typography id="active-target-summary-heading" component="h2" variant={compact ? "subtitle1" : "h6"} fontWeight={700}>Active target</Typography>
                        <Typography>{target.role_title} at {target.company}</Typography>
                        <Stack direction="row" spacing={1} useFlexGap flexWrap="wrap">
                            <Chip size="small" label={target.source_type === "scraped" ? "Listed job" : "Provided job description"} />
                            <Chip size="small" color="primary" variant="outlined" label={`${target.match_percentage}% match`} />
                        </Stack>
                    </Stack>
                    <Stack direction="row" spacing={1} useFlexGap flexWrap="wrap">
                        <Button component={RouterLink} to="/companies" size="small">Prepare</Button>
                        <Button component={RouterLink} to="/jobs" size="small" variant="outlined">Change target</Button>
                    </Stack>
                </Stack>
            </CardContent>
        </Card>
    );
}
