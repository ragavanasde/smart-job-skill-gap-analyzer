import { Alert, Button, Paper, Stack, Typography } from "@mui/material";
import type { ReactNode } from "react";

import PageLoading from "./PageLoading";

export function LoadingState({ label }: { label: string }) {
    return <PageLoading label={label} />;
}

export function ErrorState({ message, onRetry }: { message: string; onRetry?: () => void }) {
    return (
        <Alert
            severity="error"
            role="alert"
            action={onRetry ? <Button color="inherit" onClick={onRetry}>Retry</Button> : undefined}
        >
            {message}
        </Alert>
    );
}

export function EmptyState({ title, description, action }: { title: string; description: string; action?: ReactNode }) {
    return (
        <Paper variant="outlined" sx={{ p: 4, textAlign: "center" }}>
            <Stack spacing={1.5} alignItems="center">
                <Typography variant="h6">{title}</Typography>
                <Typography color="text.secondary">{description}</Typography>
                {action}
            </Stack>
        </Paper>
    );
}
