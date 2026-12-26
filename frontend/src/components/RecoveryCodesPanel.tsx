import { useState } from "react";
import {
    Alert,
    Box,
    Button,
    Checkbox,
    FormControlLabel,
    Paper,
    Stack,
    Typography,
} from "@mui/material";

export default function RecoveryCodesPanel({
    codes,
    onContinue,
}: {
    codes: readonly string[];
    onContinue: () => void;
}) {
    const [acknowledged, setAcknowledged] = useState(false);

    return (
        <Stack spacing={2}>
            <Alert severity="warning">
                These recovery codes are shown once. Store them in a secure offline location.
                They will not be available after you leave this screen.
            </Alert>
            <Paper variant="outlined" sx={{ p: 2 }} aria-label="One-time recovery codes">
                <Box
                    component="ul"
                    sx={{ m: 0, pl: 3, display: "grid", gap: 1, gridTemplateColumns: { sm: "1fr 1fr" } }}
                >
                    {codes.map((code) => (
                        <Typography component="li" key={code} sx={{ fontFamily: "monospace" }}>
                            {code}
                        </Typography>
                    ))}
                </Box>
            </Paper>
            <FormControlLabel
                control={(
                    <Checkbox
                        checked={acknowledged}
                        onChange={(event) => setAcknowledged(event.target.checked)}
                    />
                )}
                label="I stored every code securely."
            />
            <Button variant="contained" disabled={!acknowledged} onClick={onContinue}>
                Continue to fresh sign in
            </Button>
        </Stack>
    );
}
