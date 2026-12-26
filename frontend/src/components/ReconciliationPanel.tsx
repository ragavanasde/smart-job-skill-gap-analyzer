import { Alert, Button, Card, CardContent, MenuItem, Select, Stack, Typography } from "@mui/material";
import { useCallback, useEffect, useState } from "react";

import { applyReconciliationAction, listReconciliation, newReconciliationKey, type ReconciliationAction, type ReconciliationItem } from "../api/reconciliationApi";
import { useAuth } from "../contexts/AuthContext";
import useSensitiveRequestScope from "../hooks/useSensitiveRequestScope";

const ACTIONS: ReconciliationAction[] = ["ACKNOWLEDGE", "MARK_REVIEWED", "KEEP_RECONCILIATION_REQUIRED", "REJECT_EVIDENCE"];

export default function ReconciliationPanel() {
    const { user } = useAuth();
    const { begin, clear } = useSensitiveRequestScope(`admin-reconciliation:${user?.id ?? "signed-out"}`);
    const [items, setItems] = useState<ReconciliationItem[]>([]);
    const [loading, setLoading] = useState(true);
    const [error, setError] = useState("");
    const [message, setMessage] = useState("");
    const [action, setAction] = useState<ReconciliationAction>("MARK_REVIEWED");
    const [busyId, setBusyId] = useState<number | null>(null);

    const load = useCallback(async () => {
        const request = begin();
        setLoading(true);
        setError("");
        try {
            const result = await listReconciliation(request.signal);
            if (request.isCurrent()) setItems(result.items);
        } catch {
            if (request.isCurrent()) setError("Reconciliation evidence could not be loaded.");
        } finally {
            request.release();
            if (request.isCurrent()) setLoading(false);
        }
    }, [begin]);

    useEffect(() => { void load(); return clear; }, [clear, load]);

    const review = async (item: ReconciliationItem) => {
        if (busyId !== null) return;
        const request = begin();
        setBusyId(item.payment_event_id);
        setError("");
        setMessage("");
        try {
            const result = await applyReconciliationAction(item.payment_event_id, {
                action_code: action,
                reason_code: "ADMIN_REVIEW",
                expected_processing_state: item.processing_state,
                expected_processing_version: item.processing_version,
                idempotency_key: newReconciliationKey(),
            }, request.signal);
            if (request.isCurrent()) {
                setMessage(result.replayed ? "The exact reconciliation action was already applied." : "Reconciliation action recorded. Premium entitlement remains server-derived.");
                await load();
            }
        } catch {
            if (request.isCurrent()) setError("Reconciliation action was rejected. Refresh and verify the current evidence version.");
        } finally {
            request.release();
            if (request.isCurrent()) setBusyId(null);
        }
    };

    return (
        <Stack component="section" aria-labelledby="reconciliation-heading" spacing={2}>
            <div>
                <Typography id="reconciliation-heading" variant="h5" component="h2">Payment reconciliation</Typography>
                <Typography color="text.secondary">Offline review records actor-attributed evidence only. It never fabricates captures or grants premium access.</Typography>
            </div>
            {error && <Alert severity="error" role="alert">{error}</Alert>}
            {message && <Alert severity="success" role="status">{message}</Alert>}
            {loading && <Typography role="status">Loading reconciliation evidence</Typography>}
            {!loading && items.length === 0 && <Alert severity="info" role="status">No reconciliation-required payment evidence.</Alert>}
            {items.map((item) => (
                <Card key={item.payment_event_id} component="article" variant="outlined">
                    <CardContent>
                        <Stack spacing={1}>
                            <Typography variant="h6" component="h3">Payment event {item.payment_event_id}</Typography>
                            <Typography>State: {item.processing_state}. Version: {item.processing_version}.</Typography>
                            <Typography>Reason: {item.reason_code ?? "Unspecified"}</Typography>
                            <Select aria-label={`Action for payment event ${item.payment_event_id}`} value={action} onChange={(event) => setAction(event.target.value as ReconciliationAction)} size="small">
                                {ACTIONS.map((value) => <MenuItem key={value} value={value}>{value.replaceAll("_", " ")}</MenuItem>)}
                            </Select>
                            <Button variant="contained" onClick={() => void review(item)} disabled={busyId !== null} aria-label={`Record reconciliation action for payment event ${item.payment_event_id}`}>Record reconciliation action</Button>
                        </Stack>
                    </CardContent>
                </Card>
            ))}
        </Stack>
    );
}
