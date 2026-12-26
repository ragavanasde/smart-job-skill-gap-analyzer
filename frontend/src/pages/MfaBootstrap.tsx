import { useState } from "react";
import {
    Alert,
    Box,
    Button,
    CircularProgress,
    Link,
    Paper,
    Stack,
    TextField,
    Typography,
} from "@mui/material";
import { Link as RouterLink, useNavigate } from "react-router-dom";

import {
    beginAdministratorBootstrap,
    confirmAdministratorBootstrap,
    mfaErrorMessage,
    type RestrictedEnrollmentMaterial,
} from "../api/mfaApi";
import RecoveryCodesPanel from "../components/RecoveryCodesPanel";
import TotpEnrollmentPanel from "../components/TotpEnrollmentPanel";
import { useAuth } from "../contexts/AuthContext";

export default function MfaBootstrap() {
    const navigate = useNavigate();
    const { expireSession } = useAuth();
    const [credential, setCredential] = useState("");
    const [material, setMaterial] = useState<RestrictedEnrollmentMaterial | null>(null);
    const [recoveryCodes, setRecoveryCodes] = useState<string[] | null>(null);
    const [loading, setLoading] = useState(false);
    const [error, setError] = useState("");

    const start = async (event: React.FormEvent) => {
        event.preventDefault();
        const submittedCredential = credential;
        setCredential("");
        expireSession();
        setLoading(true);
        setError("");
        try {
            const nextMaterial = await beginAdministratorBootstrap(submittedCredential);
            setMaterial(nextMaterial);
        } catch (caught) {
            setError(mfaErrorMessage(caught, "The offline enrollment credential is unavailable."));
        } finally {
            setLoading(false);
        }
    };

    const confirm = async (totpCode: string) => {
        if (!material) return;
        setLoading(true);
        setError("");
        try {
            const completed = await confirmAdministratorBootstrap(totpCode, material.csrf_token);
            setMaterial(null);
            setRecoveryCodes(completed.recovery_codes);
        } catch (caught) {
            setError(mfaErrorMessage(caught, "The administrator authenticator could not be confirmed."));
        } finally {
            setLoading(false);
        }
    };

    const expired = () => {
        setMaterial(null);
        setError(
            "The enrollment credential expired. Contact the trusted offline operator for explicit replacement or revocation.",
        );
    };

    return (
        <Box sx={{ minHeight: "100vh", display: "grid", placeItems: "center", p: 2 }}>
            <Paper sx={{ p: { xs: 3, sm: 4 }, width: "100%", maxWidth: 560 }}>
                {error && <Alert severity="error" sx={{ mb: 2 }}>{error}</Alert>}
                {recoveryCodes ? (
                    <>
                        <Typography variant="h4" fontWeight={700} sx={{ mb: 2 }}>
                            Administrator authenticator enrolled
                        </Typography>
                        <RecoveryCodesPanel
                            codes={recoveryCodes}
                            onContinue={() => {
                                setRecoveryCodes(null);
                                expireSession();
                                navigate("/login", {
                                    replace: true,
                                    state: { message: "MFA enrolled. Fresh password and TOTP authentication is required." },
                                });
                            }}
                        />
                    </>
                ) : material ? (
                    <TotpEnrollmentPanel
                        material={material}
                        title="Enroll the administrator authenticator"
                        warning="This capability grants enrollment only. It never creates a session or administrator access."
                        loading={loading}
                        onConfirm={confirm}
                        onExpire={expired}
                    />
                ) : (
                    <Stack component="form" spacing={2} onSubmit={start}>
                        <Typography variant="h4" fontWeight={700}>Administrator MFA enrollment</Typography>
                        <Alert severity="info">
                            Enter a credential already delivered by the trusted offline operator.
                            This page cannot issue, replace, or revoke bootstrap credentials.
                        </Alert>
                        <TextField
                            label="Offline bootstrap credential"
                            type="password"
                            autoComplete="off"
                            value={credential}
                            onChange={(event) => setCredential(event.target.value)}
                            inputProps={{ maxLength: 256 }}
                            required
                        />
                        <Button type="submit" variant="contained" disabled={loading}>
                            {loading ? <CircularProgress size={22} color="inherit" /> : "Redeem for restricted enrollment"}
                        </Button>
                        <Link component={RouterLink} to="/login">Return to sign in</Link>
                    </Stack>
                )}
            </Paper>
        </Box>
    );
}
