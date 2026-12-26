import { useEffect, useRef, useState } from "react";
import { Alert, Box, Button, CircularProgress, Paper, Typography } from "@mui/material";
import { Link as RouterLink } from "react-router-dom";

import { verifyEmail } from "../api/emailVerificationApi";
import { useAuth } from "../contexts/AuthContext";

type VerificationState = "working" | "success" | "error";

export default function VerifyEmail() {
    const { refreshUser } = useAuth();
    const consumptionStarted = useRef(false);
    const [state, setState] = useState<VerificationState>("working");
    const [message, setMessage] = useState("Verifying your email…");

    useEffect(() => {
        if (consumptionStarted.current) return;
        consumptionStarted.current = true;
        const parameters = new URLSearchParams(window.location.search);
        const token = parameters.get("token");
        window.history.replaceState(null, document.title, window.location.pathname);
        if (!token) {
            setState("error");
            setMessage("This verification link is invalid or expired.");
            return;
        }
        const consume = async () => {
            try {
                setMessage(await verifyEmail(token));
                setState("success");
                await refreshUser();
            } catch {
                setState("error");
                setMessage("This verification link is invalid or expired.");
            }
        };
        void consume();
    }, [refreshUser]);

    return (
        <Box sx={{ minHeight: "100vh", display: "grid", placeItems: "center", p: 2 }}>
            <Paper sx={{ p: 4, width: "100%", maxWidth: 440, borderRadius: 3, textAlign: "center" }}>
                <Typography variant="h4" sx={{ fontWeight: 700, mb: 3 }}>
                    Email verification
                </Typography>
                {state === "working" ? (
                    <><CircularProgress /><Typography sx={{ mt: 2 }}>{message}</Typography></>
                ) : (
                    <Alert severity={state === "success" ? "success" : "error"}>{message}</Alert>
                )}
                <Button component={RouterLink} to="/login" fullWidth sx={{ mt: 3 }}>
                    Continue to login
                </Button>
            </Paper>
        </Box>
    );
}
