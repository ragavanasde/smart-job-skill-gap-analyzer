import { useState } from "react";
import {
    Alert,
    Box,
    Button,
    CircularProgress,
    Link,
    Paper,
    TextField,
    Typography,
} from "@mui/material";
import { Link as RouterLink, useLocation } from "react-router-dom";

import { requestEmailVerification } from "../api/emailVerificationApi";

export default function RequestEmailVerification() {
    const location = useLocation();
    const [email, setEmail] = useState("");
    const [message, setMessage] = useState(
        (location.state as { message?: string } | null)?.message ?? "",
    );
    const [error, setError] = useState("");
    const [loading, setLoading] = useState(false);

    async function submit(event: React.FormEvent) {
        event.preventDefault();
        setLoading(true);
        setError("");
        try {
            setMessage(await requestEmailVerification(email));
        } catch {
            setError("We could not process the verification request.");
        } finally {
            setLoading(false);
        }
    }

    return (
        <Box sx={{ minHeight: "100vh", display: "grid", placeItems: "center", p: 2 }}>
            <Paper component="form" onSubmit={submit} sx={{ p: 4, width: "100%", maxWidth: 440, borderRadius: 3 }}>
                <Typography variant="h4" sx={{ fontWeight: 700 }}>
                    Verify your email
                </Typography>
                <Typography color="text.secondary" sx={{ mt: 1, mb: 3 }}>
                    Enter your email. Eligible unverified accounts receive a new verification link.
                </Typography>
                {message && <Alert severity="success" sx={{ mb: 2 }}>{message}</Alert>}
                {error && <Alert severity="error" sx={{ mb: 2 }}>{error}</Alert>}
                <TextField
                    label="Email"
                    type="email"
                    value={email}
                    onChange={(event) => setEmail(event.target.value)}
                    fullWidth
                    required
                    autoComplete="email"
                />
                <Button type="submit" variant="contained" fullWidth disabled={loading} sx={{ mt: 2 }}>
                    {loading ? <CircularProgress size={24} color="inherit" /> : "Request verification link"}
                </Button>
                <Link component={RouterLink} to="/login" sx={{ display: "block", mt: 2 }}>
                    Back to login
                </Link>
            </Paper>
        </Box>
    );
}
