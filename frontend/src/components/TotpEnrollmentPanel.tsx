import { useMemo, useState } from "react";
import {
    Alert,
    Box,
    Button,
    CircularProgress,
    Paper,
    Stack,
    TextField,
    Typography,
} from "@mui/material";

import type { EnrollmentMaterial } from "../api/mfaApi";
import MfaExpiryNotice from "./MfaExpiryNotice";

export default function TotpEnrollmentPanel({
    material,
    title,
    warning,
    loading,
    onConfirm,
    onExpire,
}: {
    material: EnrollmentMaterial;
    title: string;
    warning?: string;
    loading: boolean;
    onConfirm: (totpCode: string) => void | Promise<void>;
    onExpire: () => void;
}) {
    const [totpCode, setTotpCode] = useState("");
    const deadline = useMemo(() => Date.parse(material.expires_at), [material.expires_at]);

    const submit = async (event: React.FormEvent) => {
        event.preventDefault();
        if (!Number.isFinite(deadline) || deadline <= Date.now()) return;
        await onConfirm(totpCode);
        setTotpCode("");
    };

    return (
        <Stack component="form" onSubmit={submit} spacing={2}>
            <Typography variant="h5" fontWeight={700}>{title}</Typography>
            {warning && <Alert severity="warning">{warning}</Alert>}
            <MfaExpiryNotice
                deadline={Number.isFinite(deadline) ? deadline : 0}
                onExpire={() => {
                    setTotpCode("");
                    onExpire();
                }}
            />
            <Typography>
                Add a new account in your authenticator application by entering this secret manually.
                The secret is held only on this screen and disappears when you leave or it expires.
            </Typography>
            <Paper variant="outlined" sx={{ p: 2 }}>
                <Typography variant="caption" color="text.secondary">TOTP secret</Typography>
                <Box
                    component="code"
                    sx={{ display: "block", mt: 1, overflowWrap: "anywhere", fontSize: "1rem" }}
                >
                    {material.secret}
                </Box>
            </Paper>
            <TextField
                label="Code from the new authenticator"
                value={totpCode}
                onChange={(event) => setTotpCode(event.target.value)}
                autoComplete="one-time-code"
                inputProps={{ inputMode: "numeric", maxLength: 16 }}
                required
            />
            <Button type="submit" variant="contained" disabled={loading || !totpCode}>
                {loading ? <CircularProgress size={22} color="inherit" /> : "Confirm authenticator"}
            </Button>
        </Stack>
    );
}
