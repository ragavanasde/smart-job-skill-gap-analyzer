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
    beginLostFactorRecovery,
    confirmLostFactorRecovery,
    mfaErrorMessage,
    type RestrictedEnrollmentMaterial,
} from "../api/mfaApi";
import RecoveryCodesPanel from "../components/RecoveryCodesPanel";
import TotpEnrollmentPanel from "../components/TotpEnrollmentPanel";
import { useAuth } from "../contexts/AuthContext";

export default function MfaRecovery() {
    const navigate = useNavigate();
    const { expireSession } = useAuth();
    const [email, setEmail] = useState("");
    const [password, setPassword] = useState("");
    const [recoveryCode, setRecoveryCode] = useState("");
    const [material, setMaterial] = useState<RestrictedEnrollmentMaterial | null>(null);
    const [recoveryCodes, setRecoveryCodes] = useState<string[] | null>(null);
    const [loading, setLoading] = useState(false);
    const [error, setError] = useState("");

    const start = async (event: React.FormEvent) => {
        event.preventDefault();
        expireSession();
        setLoading(true);
        setError("");
        try {
            const nextMaterial = await beginLostFactorRecovery({
                email,
                current_password: password,
                recovery_code: recoveryCode,
            });
            setEmail("");
            setPassword("");
            setRecoveryCode("");
            setMaterial(nextMaterial);
        } catch (caught) {
            setPassword("");
            setRecoveryCode("");
            setError(mfaErrorMessage(caught, "Lost-factor recovery could not be started."));
        } finally {
            setLoading(false);
        }
    };

    const confirm = async (totpCode: string) => {
        if (!material) return;
        setLoading(true);
        setError("");
        try {
            const completed = await confirmLostFactorRecovery(totpCode, material.csrf_token);
            setMaterial(null);
            setRecoveryCodes(completed.recovery_codes);
        } catch (caught) {
            setError(mfaErrorMessage(caught, "The replacement authenticator could not be confirmed."));
        } finally {
            setLoading(false);
        }
    };

    const expired = () => {
        setMaterial(null);
        setError(
            "The restricted recovery capability expired. The old factor remains revoked and recovery fails closed.",
        );
    };

    return (
        <Box sx={{ minHeight: "100vh", display: "grid", placeItems: "center", p: 2 }}>
            <Paper sx={{ p: { xs: 3, sm: 4 }, width: "100%", maxWidth: 560 }}>
                {error && <Alert severity="error" sx={{ mb: 2 }}>{error}</Alert>}
                {recoveryCodes ? (
                    <>
                        <Typography variant="h4" fontWeight={700} sx={{ mb: 2 }}>
                            Recovery completed
                        </Typography>
                        <RecoveryCodesPanel
                            codes={recoveryCodes}
                            onContinue={() => {
                                setRecoveryCodes(null);
                                expireSession();
                                navigate("/login", {
                                    replace: true,
                                    state: { message: "Authenticator replaced. Fresh sign-in with your password and new TOTP is required." },
                                });
                            }}
                        />
                    </>
                ) : material ? (
                    <TotpEnrollmentPanel
                        material={material}
                        title="Enroll your replacement authenticator"
                        warning="This transition cannot be cancelled or converted into a login. Complete enrollment before expiry."
                        loading={loading}
                        onConfirm={confirm}
                        onExpire={expired}
                    />
                ) : (
                    <Stack component="form" spacing={2} onSubmit={start}>
                        <Typography variant="h4" fontWeight={700}>Lost-factor recovery</Typography>
                        <Alert severity="warning">
                            Recovery requires your current password and one unused recovery code.
                            It revokes the old factor and all sessions, then permits only TOTP re-enrollment.
                        </Alert>
                        <TextField
                            label="Email"
                            type="email"
                            autoComplete="email"
                            value={email}
                            onChange={(event) => setEmail(event.target.value)}
                            required
                        />
                        <TextField
                            label="Current password"
                            type="password"
                            autoComplete="current-password"
                            value={password}
                            onChange={(event) => setPassword(event.target.value)}
                            required
                        />
                        <TextField
                            label="Unused recovery code"
                            type="password"
                            autoComplete="off"
                            value={recoveryCode}
                            onChange={(event) => setRecoveryCode(event.target.value)}
                            inputProps={{ maxLength: 64 }}
                            required
                        />
                        <Button type="submit" variant="contained" disabled={loading}>
                            {loading ? <CircularProgress size={22} color="inherit" /> : "Start restricted recovery"}
                        </Button>
                        <Link component={RouterLink} to="/login">Cancel before recovery starts</Link>
                    </Stack>
                )}
            </Paper>
        </Box>
    );
}
