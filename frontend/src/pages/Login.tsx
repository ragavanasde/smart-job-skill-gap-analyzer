import { useState } from "react";
import {
    Alert,
    Box,
    Button,
    CircularProgress,
    FormControlLabel,
    IconButton,
    InputAdornment,
    Link,
    Paper,
    Radio,
    RadioGroup,
    Snackbar,
    Stack,
    TextField,
    Typography,
} from "@mui/material";
import { Visibility, VisibilityOff } from "@mui/icons-material";
import { Link as RouterLink, useLocation, useNavigate } from "react-router-dom";

import { mfaErrorMessage, type MfaLoginProof } from "../api/mfaApi";
import MfaExpiryNotice from "../components/MfaExpiryNotice";
import { useAuth, type AuthUser } from "../contexts/AuthContext";

type ChallengeState = {
    csrfToken: string;
    deadline: number;
};

export default function Login() {
    const { login, completeMfaLogin, ready } = useAuth();
    const navigate = useNavigate();
    const location = useLocation();
    const [email, setEmail] = useState("");
    const [password, setPassword] = useState("");
    const [showPassword, setShowPassword] = useState(false);
    const [challenge, setChallenge] = useState<ChallengeState | null>(null);
    const [proofType, setProofType] = useState<"totp" | "recovery">("totp");
    const [proof, setProof] = useState("");
    const [error, setError] = useState("");
    const [loading, setLoading] = useState(false);
    const successMessage = (location.state as { message?: string } | null)?.message;

    const finishLogin = (authenticatedUser: AuthUser) => {
        const destination = authenticatedUser.role === "admin"
            ? "/admin"
            : ((location.state as { from?: { pathname: string } })?.from?.pathname ?? "/");
        navigate(destination, { replace: true });
    };

    const submitPassword = async (event: React.FormEvent) => {
        event.preventDefault();
        setLoading(true);
        setError("");
        try {
            const result = await login(email, password);
            setPassword("");
            if (result.mfaRequired) {
                setChallenge({
                    csrfToken: result.csrfToken,
                    deadline: Date.now() + result.expiresIn * 1000,
                });
                return;
            }
            finishLogin(result.user);
        } catch {
            setError("Invalid email or password.");
        } finally {
            setLoading(false);
        }
    };

    const submitMfa = async (event: React.FormEvent) => {
        event.preventDefault();
        if (!challenge || challenge.deadline <= Date.now()) return;
        const mfaProof: MfaLoginProof = proofType === "totp"
            ? { totp_code: proof }
            : { recovery_code: proof };
        setLoading(true);
        setError("");
        try {
            const authenticatedUser = await completeMfaLogin(mfaProof, challenge.csrfToken);
            setProof("");
            setChallenge(null);
            finishLogin(authenticatedUser);
        } catch (caught) {
            setProof("");
            setError(mfaErrorMessage(caught, "MFA verification failed."));
        } finally {
            setLoading(false);
        }
    };

    const cancelChallenge = () => {
        setChallenge(null);
        setProof("");
        setPassword("");
        setError("");
    };

    return (
        <Box sx={{ minHeight: "100vh", display: "grid", placeItems: "center", p: 2, bgcolor: "background.default" }}>
            <Paper
                component="form"
                aria-label="Sign in"
                data-auth-login-form="true"
                data-auth-bootstrap={ready ? "ready" : "loading"}
                onSubmit={challenge ? submitMfa : submitPassword}
                sx={{ p: { xs: 3, sm: 4 }, width: "100%", maxWidth: 460, borderRadius: 3, boxShadow: 5 }}
            >
                {successMessage && <Alert severity="success" sx={{ mb: 2 }}>{successMessage}</Alert>}
                <Typography variant="h4" sx={{ fontWeight: 700 }}>
                    {challenge ? "Verify your sign in" : "Welcome back"}
                </Typography>
                <Typography color="text.secondary" sx={{ mb: 3 }}>
                    {challenge
                        ? "Password verification succeeded. Complete MFA before a session is created."
                        : "Sign in to continue building your career plan."}
                </Typography>

                {!challenge ? (
                    <>
                        <TextField
                            margin="normal"
                            label="Email"
                            type="email"
                            fullWidth
                            required
                            autoComplete="email"
                            value={email}
                            onChange={(event) => setEmail(event.target.value)}
                        />
                        <TextField
                            margin="normal"
                            label="Password"
                            type={showPassword ? "text" : "password"}
                            fullWidth
                            required
                            autoComplete="current-password"
                            value={password}
                            onChange={(event) => setPassword(event.target.value)}
                            slotProps={{
                                input: {
                                    endAdornment: (
                                        <InputAdornment position="end">
                                            <IconButton
                                                aria-label={showPassword ? "Hide password" : "Show password"}
                                                aria-pressed={showPassword}
                                                onClick={() => setShowPassword((value) => !value)}
                                                onMouseDown={(event) => event.preventDefault()}
                                                edge="end"
                                            >
                                                {showPassword ? <VisibilityOff /> : <Visibility />}
                                            </IconButton>
                                        </InputAdornment>
                                    ),
                                },
                            }}
                        />
                    </>
                ) : (
                    <Stack spacing={2}>
                        <MfaExpiryNotice
                            deadline={challenge.deadline}
                            onExpire={() => {
                                cancelChallenge();
                                setError("The MFA login challenge expired. Enter your password to start again.");
                            }}
                        />
                        <RadioGroup
                            row
                            value={proofType}
                            onChange={(event) => {
                                setProofType(event.target.value as "totp" | "recovery");
                                setProof("");
                            }}
                        >
                            <FormControlLabel value="totp" control={<Radio />} label="Authenticator code" />
                            <FormControlLabel value="recovery" control={<Radio />} label="Recovery code" />
                        </RadioGroup>
                        <TextField
                            label={proofType === "totp" ? "Authenticator code" : "Recovery code"}
                            value={proof}
                            onChange={(event) => setProof(event.target.value)}
                            autoComplete="one-time-code"
                            inputProps={{ maxLength: proofType === "totp" ? 16 : 64 }}
                            required
                            autoFocus
                        />
                    </Stack>
                )}

                <Button type="submit" fullWidth variant="contained" disabled={loading} sx={{ mt: 2, py: 1.2 }}>
                    {loading
                        ? <CircularProgress size={24} color="inherit" />
                        : (challenge ? "Verify and sign in" : "Login")}
                </Button>

                {challenge ? (
                    <Button fullWidth onClick={cancelChallenge} disabled={loading} sx={{ mt: 1 }}>
                        Cancel and return to password sign in
                    </Button>
                ) : (
                    <>
                        <Box sx={{ display: "flex", justifyContent: "space-between", mt: 2 }}>
                            <Link component={RouterLink} to="/forgot-password">Forgot password?</Link>
                            <Link component={RouterLink} to="/register">Create account</Link>
                        </Box>
                        <Link component={RouterLink} to="/mfa/recovery" sx={{ display: "block", mt: 2 }}>
                            Lost your authenticator?
                        </Link>
                        <Link component={RouterLink} to="/mfa/bootstrap" sx={{ display: "block", mt: 1 }}>
                            Redeem an offline administrator enrollment credential
                        </Link>
                        <Link component={RouterLink} to="/verify-email/request" sx={{ display: "block", mt: 1 }}>
                            Need a verification link?
                        </Link>
                    </>
                )}
            </Paper>
            <Snackbar open={Boolean(error)} autoHideDuration={6000} onClose={() => setError("")}>
                <Alert severity="error" onClose={() => setError("")}>{error}</Alert>
            </Snackbar>
        </Box>
    );
}
