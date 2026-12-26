import { useState } from "react";
import {
    Alert,
    Button,
    CircularProgress,
    Dialog,
    DialogActions,
    DialogContent,
    DialogTitle,
    Stack,
    TextField,
} from "@mui/material";

import { beginStepUp, mfaErrorMessage, verifyStepUp } from "../api/mfaApi";
import MfaExpiryNotice from "./MfaExpiryNotice";

export default function MfaStepUpDialog({
    open,
    operationLabel,
    onVerified,
    onCancel,
}: {
    open: boolean;
    operationLabel: string;
    onVerified: () => void | Promise<void>;
    onCancel: () => void;
}) {
    const [csrfToken, setCsrfToken] = useState<string | null>(null);
    const [deadline, setDeadline] = useState<number | null>(null);
    const [totpCode, setTotpCode] = useState("");
    const [loading, setLoading] = useState(false);
    const [error, setError] = useState("");

    const clear = () => {
        setCsrfToken(null);
        setDeadline(null);
        setTotpCode("");
        setError("");
        setLoading(false);
    };

    const cancel = () => {
        clear();
        onCancel();
    };

    const start = async () => {
        setLoading(true);
        setError("");
        try {
            const challenge = await beginStepUp();
            setCsrfToken(challenge.csrf_token);
            setDeadline(Date.now() + challenge.expires_in * 1000);
        } catch (caught) {
            setError(mfaErrorMessage(caught, "Unable to start additional authentication."));
        } finally {
            setLoading(false);
        }
    };

    const verify = async (event: React.FormEvent) => {
        event.preventDefault();
        if (!csrfToken || !deadline || deadline <= Date.now()) return;
        setLoading(true);
        setError("");
        try {
            await verifyStepUp(totpCode, csrfToken);
            clear();
            await onVerified();
        } catch (caught) {
            setTotpCode("");
            setError(mfaErrorMessage(caught, "Authenticator verification failed."));
        } finally {
            setLoading(false);
        }
    };

    return (
        <Dialog open={open} onClose={loading ? undefined : cancel} fullWidth maxWidth="xs">
            <DialogTitle>Additional authentication required</DialogTitle>
            <DialogContent>
                <Stack component="form" id="mfa-step-up-form" onSubmit={verify} spacing={2} sx={{ pt: 1 }}>
                    <Alert severity="info">
                        Verify a current authenticator code before you {operationLabel}.
                        Recovery codes cannot authorize this operation.
                    </Alert>
                    {error && <Alert severity="error">{error}</Alert>}
                    {!csrfToken && (
                        <Button variant="outlined" onClick={() => void start()} disabled={loading}>
                            {loading ? <CircularProgress size={22} /> : "Start verification"}
                        </Button>
                    )}
                    {csrfToken && deadline && (
                        <>
                            <MfaExpiryNotice
                                deadline={deadline}
                                onExpire={() => {
                                    setCsrfToken(null);
                                    setDeadline(null);
                                    setTotpCode("");
                                    setError("The additional-authentication challenge expired. Start verification again.");
                                }}
                            />
                            <TextField
                                label="Authenticator code"
                                value={totpCode}
                                onChange={(event) => setTotpCode(event.target.value)}
                                inputProps={{ inputMode: "numeric", autoComplete: "one-time-code", maxLength: 16 }}
                                required
                                autoFocus
                            />
                        </>
                    )}
                </Stack>
            </DialogContent>
            <DialogActions>
                <Button onClick={cancel} disabled={loading}>Cancel</Button>
                <Button
                    type="submit"
                    form="mfa-step-up-form"
                    variant="contained"
                    disabled={!csrfToken || !totpCode || loading}
                >
                    {loading ? <CircularProgress size={22} color="inherit" /> : "Verify and continue"}
                </Button>
            </DialogActions>
        </Dialog>
    );
}
