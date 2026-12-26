import { useState } from "react";
import {
    Alert,
    Box,
    Button,
    CircularProgress,
    IconButton,
    InputAdornment,
    Link,
    Paper,
    Snackbar,
    TextField,
    Typography,
} from "@mui/material";
import { Visibility, VisibilityOff } from "@mui/icons-material";
import { Link as RouterLink, useNavigate } from "react-router-dom";

import { useAuth } from "../contexts/AuthContext";

const passwordIsValid = (value: string) =>
    value.length >= 8
    && value.length <= 128
    && /[A-Z]/.test(value)
    && /[a-z]/.test(value)
    && /\d/.test(value)
    && /[^A-Za-z0-9]/.test(value);

export default function Register() {
    const { register } = useAuth();
    const navigate = useNavigate();
    const [name, setName] = useState("");
    const [email, setEmail] = useState("");
    const [password, setPassword] = useState("");
    const [confirmation, setConfirmation] = useState("");
    const [showPassword, setShowPassword] = useState(false);
    const [showConfirmation, setShowConfirmation] = useState(false);
    const [error, setError] = useState("");
    const [loading, setLoading] = useState(false);

    async function submit(event: React.FormEvent) {
        event.preventDefault();
        if (!passwordIsValid(password)) {
            setError("Password must be 8–128 characters and include uppercase, lowercase, number, and special character.");
            return;
        }
        if (password !== confirmation) {
            setError("Passwords do not match.");
            return;
        }
        setLoading(true);
        setError("");
        try {
            const message = await register(name, email, password, confirmation);
            navigate("/verify-email/request", { replace: true, state: { message } });
        } catch {
            setError("Could not process registration. Please try again.");
        } finally {
            setLoading(false);
        }
    }

    return (
        <Box sx={{ minHeight: "100vh", display: "grid", placeItems: "center", p: 2 }}>
            <Paper component="form" onSubmit={submit} sx={{ p: { xs: 3, sm: 4 }, width: "100%", maxWidth: 440, borderRadius: 3, boxShadow: 5 }}>
                <Typography variant="h4" sx={{ fontWeight: 700 }}>Create account</Typography>
                <Typography color="text.secondary" sx={{ mb: 3 }}>
                    Submit your details, then verify your email when delivery is available.
                </Typography>
                <TextField label="Full name" margin="normal" fullWidth required value={name} onChange={(event) => setName(event.target.value)} />
                <TextField label="Email" type="email" margin="normal" fullWidth required autoComplete="email" value={email} onChange={(event) => setEmail(event.target.value)} />
                <TextField
                    label="Password"
                    type={showPassword ? "text" : "password"}
                    margin="normal"
                    fullWidth
                    required
                    autoComplete="new-password"
                    value={password}
                    onChange={(event) => setPassword(event.target.value)}
                    helperText="8–128 characters; uppercase, lowercase, number, and special character"
                    slotProps={{ input: { endAdornment: <InputAdornment position="end"><IconButton aria-label={showPassword ? "Hide password" : "Show password"} aria-pressed={showPassword} onClick={() => setShowPassword((value) => !value)} onMouseDown={(event) => event.preventDefault()} edge="end">{showPassword ? <VisibilityOff /> : <Visibility />}</IconButton></InputAdornment> } }}
                />
                <TextField
                    label="Confirm password"
                    type={showConfirmation ? "text" : "password"}
                    margin="normal"
                    fullWidth
                    required
                    autoComplete="new-password"
                    value={confirmation}
                    onChange={(event) => setConfirmation(event.target.value)}
                    slotProps={{ input: { endAdornment: <InputAdornment position="end"><IconButton aria-label={showConfirmation ? "Hide confirm password" : "Show confirm password"} aria-pressed={showConfirmation} onClick={() => setShowConfirmation((value) => !value)} onMouseDown={(event) => event.preventDefault()} edge="end">{showConfirmation ? <VisibilityOff /> : <Visibility />}</IconButton></InputAdornment> } }}
                />
                <Button type="submit" fullWidth variant="contained" disabled={loading} sx={{ mt: 2, py: 1.2 }}>
                    {loading ? <CircularProgress size={24} color="inherit" /> : "Create account"}
                </Button>
                <Link component={RouterLink} to="/login" sx={{ display: "block", mt: 2 }}>Already have an account?</Link>
            </Paper>
            <Snackbar open={Boolean(error)} autoHideDuration={6000} onClose={() => setError("")}>
                <Alert severity="error" onClose={() => setError("")}>{error}</Alert>
            </Snackbar>
        </Box>
    );
}
