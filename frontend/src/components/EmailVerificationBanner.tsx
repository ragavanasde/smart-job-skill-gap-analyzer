import { useState } from "react";
import { Alert, Button, Snackbar } from "@mui/material";

import { resendEmailVerification } from "../api/emailVerificationApi";
import { useAuth } from "../contexts/AuthContext";

export default function EmailVerificationBanner() {
    const { user } = useAuth();
    const [loading, setLoading] = useState(false);
    const [message, setMessage] = useState("");

    if (!user || user.email_verified) return null;

    async function resend() {
        setLoading(true);
        try {
            setMessage(await resendEmailVerification());
        } catch {
            setMessage("We could not process the verification request.");
        } finally {
            setLoading(false);
        }
    }

    return (
        <>
            <Alert
                severity="info"
                action={<Button color="inherit" size="small" disabled={loading} onClick={() => void resend()}>Resend link</Button>}
                sx={{ borderRadius: 0 }}
            >
                Verify your email to complete your account identity. Your existing sign-in remains available.
            </Alert>
            <Snackbar open={Boolean(message)} autoHideDuration={6000} onClose={() => setMessage("")}>
                <Alert severity="info" onClose={() => setMessage("")}>{message}</Alert>
            </Snackbar>
        </>
    );
}
