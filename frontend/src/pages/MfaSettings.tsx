import { useEffect, useState } from "react";
import {
    Alert,
    Box,
    Button,
    Card,
    CardContent,
    CircularProgress,
    Divider,
    FormControlLabel,
    Radio,
    RadioGroup,
    Stack,
    TextField,
    Typography,
} from "@mui/material";
import { useNavigate } from "react-router-dom";

import {
    beginMfaEnrollment,
    confirmMfaEnrollment,
    getMfaStatus,
    isRecentMfaRequired,
    mfaErrorMessage,
    removeMfaFactor,
    replaceRecoveryCodes,
    type EnrollmentMaterial,
    type FactorProof,
    type MfaStatus,
} from "../api/mfaApi";
import MfaStepUpDialog from "../components/MfaStepUpDialog";
import RecoveryCodesPanel from "../components/RecoveryCodesPanel";
import TotpEnrollmentPanel from "../components/TotpEnrollmentPanel";
import { useAuth } from "../contexts/AuthContext";

type ProtectedOperation = "enroll" | "replace-codes" | "remove";

export default function MfaSettings() {
    const navigate = useNavigate();
    const { expireSession } = useAuth();
    const [status, setStatus] = useState<MfaStatus | null>(null);
    const [currentPassword, setCurrentPassword] = useState("");
    const [proofType, setProofType] = useState<"totp" | "recovery">("totp");
    const [currentProof, setCurrentProof] = useState("");
    const [material, setMaterial] = useState<EnrollmentMaterial | null>(null);
    const [recoveryCodes, setRecoveryCodes] = useState<string[] | null>(null);
    const [stepUpFor, setStepUpFor] = useState<ProtectedOperation | null>(null);
    const [loading, setLoading] = useState(true);
    const [error, setError] = useState("");
    const [message, setMessage] = useState("");

    const loadStatus = async () => {
        setError("");
        try {
            setStatus(await getMfaStatus());
        } catch (caught) {
            setError(mfaErrorMessage(caught, "Unable to load MFA settings."));
        } finally {
            setLoading(false);
        }
    };

    useEffect(() => {
        void loadStatus();
    }, []);

    const factorProof = (): FactorProof => ({
        current_password: currentPassword,
        ...(status?.enabled
            ? (proofType === "totp" ? { totp_code: currentProof } : { recovery_code: currentProof })
            : {}),
    });

    const clearProofs = () => {
        setCurrentPassword("");
        setCurrentProof("");
    };

    const handleProtectedError = (caught: unknown, operation: ProtectedOperation, fallback: string) => {
        if (isRecentMfaRequired(caught)) {
            setStepUpFor(operation);
            setError("");
            return;
        }
        setError(mfaErrorMessage(caught, fallback));
    };

    const beginEnrollment = async () => {
        setLoading(true);
        setError("");
        setMessage("");
        try {
            const nextMaterial = await beginMfaEnrollment(factorProof());
            clearProofs();
            setMaterial(nextMaterial);
        } catch (caught) {
            handleProtectedError(caught, "enroll", "Unable to begin authenticator enrollment.");
        } finally {
            setLoading(false);
        }
    };

    const confirmEnrollment = async (totpCode: string) => {
        setLoading(true);
        setError("");
        try {
            const completed = await confirmMfaEnrollment(totpCode);
            setMaterial(null);
            setRecoveryCodes(completed.recovery_codes);
        } catch (caught) {
            handleProtectedError(caught, "enroll", "Unable to confirm authenticator enrollment.");
        } finally {
            setLoading(false);
        }
    };

    const replaceCodes = async () => {
        setLoading(true);
        setError("");
        setMessage("");
        try {
            const completed = await replaceRecoveryCodes(factorProof());
            clearProofs();
            setRecoveryCodes(completed.recovery_codes);
        } catch (caught) {
            handleProtectedError(caught, "replace-codes", "Unable to replace recovery codes.");
        } finally {
            setLoading(false);
        }
    };

    const removeFactor = async () => {
        setLoading(true);
        setError("");
        setMessage("");
        try {
            await removeMfaFactor(factorProof());
            clearProofs();
            expireSession();
            navigate("/login", {
                replace: true,
                state: { message: "MFA removed. All sessions were revoked; sign in again." },
            });
        } catch (caught) {
            handleProtectedError(caught, "remove", "Unable to remove the authenticator factor.");
        } finally {
            setLoading(false);
        }
    };

    const freshLogin = () => {
        setRecoveryCodes(null);
        expireSession();
        navigate("/login", {
            replace: true,
            state: { message: "Security settings changed. Fresh password and MFA authentication is required." },
        });
    };

    if (loading && !status && !material && !recoveryCodes) {
        return <Box sx={{ display: "grid", placeItems: "center", minHeight: 300 }}><CircularProgress /></Box>;
    }

    if (!status && !material && !recoveryCodes) {
        return (
            <Box sx={{ maxWidth: 760, mx: "auto" }}>
                <Alert
                    severity="error"
                    action={<Button color="inherit" onClick={() => void loadStatus()}>Retry</Button>}
                >
                    {error || "MFA settings are unavailable. No security changes can be made."}
                </Alert>
            </Box>
        );
    }

    return (
        <Box sx={{ maxWidth: 760, mx: "auto" }}>
            <Card>
                <CardContent>
                    {error && <Alert severity="error" sx={{ mb: 2 }}>{error}</Alert>}
                    {message && <Alert severity="success" sx={{ mb: 2 }}>{message}</Alert>}

                    {recoveryCodes ? (
                        <>
                            <Typography variant="h4" fontWeight={700} sx={{ mb: 2 }}>
                                Store your new recovery codes
                            </Typography>
                            <RecoveryCodesPanel codes={recoveryCodes} onContinue={freshLogin} />
                        </>
                    ) : material ? (
                        <Stack spacing={2}>
                            <TotpEnrollmentPanel
                                material={material}
                                title={status?.enabled ? "Confirm replacement authenticator" : "Confirm authenticator"}
                                warning={status?.enabled
                                    ? "The current factor remains authoritative until this replacement is confirmed."
                                    : undefined}
                                loading={loading}
                                onConfirm={confirmEnrollment}
                                onExpire={() => {
                                    setMaterial(null);
                                    setError("Enrollment expired. Start again to create new enrollment material.");
                                    void loadStatus();
                                }}
                            />
                            <Button
                                variant="text"
                                onClick={() => {
                                    setMaterial(null);
                                    setMessage("Enrollment material was removed from this screen. The pending server record expires automatically.");
                                }}
                            >
                                Hide enrollment material
                            </Button>
                        </Stack>
                    ) : (
                        <Stack spacing={3}>
                            <Box>
                                <Typography variant="h4" fontWeight={700}>Multi-factor authentication</Typography>
                                <Typography color="text.secondary">
                                    {status?.enabled
                                        ? `Enabled · ${status.recovery_codes_remaining} unused recovery codes remain`
                                        : "Not enabled"}
                                </Typography>
                            </Box>
                            {status?.pending_enrollment && (
                                <Alert severity="warning">
                                    A pending enrollment exists, but its secret is not recoverable after leaving the original screen.
                                    Start again to replace it safely.
                                </Alert>
                            )}
                            <Alert severity="info">
                                Factor changes revoke all sessions. Existing-factor changes first require recent TOTP step-up,
                                then your password plus a separate current TOTP or unused recovery code.
                            </Alert>
                            <TextField
                                label="Current password"
                                type="password"
                                autoComplete="current-password"
                                value={currentPassword}
                                onChange={(event) => setCurrentPassword(event.target.value)}
                                required
                            />
                            {status?.enabled && (
                                <>
                                    <RadioGroup
                                        row
                                        value={proofType}
                                        onChange={(event) => {
                                            setProofType(event.target.value as "totp" | "recovery");
                                            setCurrentProof("");
                                        }}
                                    >
                                        <FormControlLabel value="totp" control={<Radio />} label="Current TOTP" />
                                        <FormControlLabel value="recovery" control={<Radio />} label="Unused recovery code" />
                                    </RadioGroup>
                                    <TextField
                                        label={proofType === "totp" ? "Current authenticator code" : "Unused recovery code"}
                                        type={proofType === "recovery" ? "password" : "text"}
                                        autoComplete="one-time-code"
                                        value={currentProof}
                                        onChange={(event) => setCurrentProof(event.target.value)}
                                        inputProps={{ maxLength: proofType === "totp" ? 16 : 64 }}
                                        required
                                    />
                                </>
                            )}
                            <Button
                                variant="contained"
                                disabled={!currentPassword || (Boolean(status?.enabled) && !currentProof) || loading}
                                onClick={() => void beginEnrollment()}
                            >
                                {status?.enabled ? "Replace authenticator" : "Enable authenticator"}
                            </Button>
                            {status?.enabled && (
                                <>
                                    <Divider />
                                    <Button
                                        variant="outlined"
                                        disabled={!currentPassword || !currentProof || loading}
                                        onClick={() => void replaceCodes()}
                                    >
                                        Replace recovery codes
                                    </Button>
                                    <Button
                                        color="error"
                                        variant="outlined"
                                        disabled={!currentPassword || !currentProof || loading}
                                        onClick={() => void removeFactor()}
                                    >
                                        Remove authenticator
                                    </Button>
                                </>
                            )}
                        </Stack>
                    )}
                </CardContent>
            </Card>

            <MfaStepUpDialog
                open={stepUpFor !== null}
                operationLabel="change MFA security settings"
                onCancel={() => setStepUpFor(null)}
                onVerified={() => {
                    setStepUpFor(null);
                    setCurrentProof("");
                    setMessage(
                        "Recent TOTP verification succeeded. Enter a separate current-factor proof and submit the operation again.",
                    );
                }}
            />
        </Box>
    );
}
