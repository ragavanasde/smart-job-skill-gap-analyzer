import { Box, CircularProgress, Typography } from "@mui/material";

export default function PageLoading({ label = "Loading page" }: { label?: string }) {
    return (
        <Box
            role="status"
            aria-live="polite"
            sx={{ minHeight: "40vh", display: "grid", placeItems: "center", p: 3 }}
        >
            <Box sx={{ textAlign: "center" }}>
                <CircularProgress aria-hidden="true" />
                <Typography sx={{ mt: 2 }}>{label}</Typography>
            </Box>
        </Box>
    );
}
