import NotificationsNoneOutlinedIcon from "@mui/icons-material/NotificationsNoneOutlined";
import {
    Alert,
    Badge,
    Box,
    Button,
    CircularProgress,
    Divider,
    IconButton,
    List,
    ListItem,
    ListItemText,
    Popover,
    Stack,
    Typography,
} from "@mui/material";
import { useCallback, useEffect, useMemo, useState, type MouseEvent } from "react";

import { dismissNotification, listNotifications, markNotificationRead, type NotificationItem } from "../api/notificationApi";
import { useAuth } from "../contexts/AuthContext";
import useSensitiveRequestScope from "../hooks/useSensitiveRequestScope";

function notificationLabel(item: NotificationItem): string {
    const labels: Record<string, string> = {
        PRIVACY_EXPORT_READY: "Your privacy export is ready.",
        PRIVACY_REQUEST_COMPLETED: "Your privacy request completed.",
        ORGANIZATION_CLOSURE_COMPLETED: "Organization closure completed.",
        PAYMENT_RECONCILIATION_REQUIRED: "Payment evidence requires reconciliation.",
        RECONCILIATION_REVIEWED: "Payment reconciliation was reviewed.",
        SUBSCRIPTION_STATUS_UPDATED: "Your subscription status changed.",
        SECURITY_NOTICE: "A security notice is available.",
    };
    return labels[item.template_code] ?? "A new account notification is available.";
}

export default function NotificationCenter() {
    const { user } = useAuth();
    const { begin, clear } = useSensitiveRequestScope(`notifications:${user?.id ?? "signed-out"}`);
    const [anchor, setAnchor] = useState<HTMLElement | null>(null);
    const [items, setItems] = useState<NotificationItem[]>([]);
    const [loading, setLoading] = useState(false);
    const [error, setError] = useState("");

    const unreadCount = useMemo(() => items.filter((item) => item.state === "UNREAD").length, [items]);
    const unreadCountLabel = unreadCount > 99 ? "99+" : String(unreadCount);
    // Badge content is visible button content. Keep the bounded value in the
    // accessible name for zero, ordinary counts and the MUI 99+ rendering.
    const notificationButtonLabel = `Notifications, ${unreadCountLabel} unread`;
    const open = Boolean(anchor);

    const load = useCallback(async () => {
        const request = begin();
        setLoading(true);
        setError("");
        try {
            const result = await listNotifications(request.signal);
            if (request.isCurrent()) setItems(result.items);
        } catch {
            if (request.isCurrent()) setError("Notifications could not be loaded.");
        } finally {
            request.release();
            if (request.isCurrent()) setLoading(false);
        }
    }, [begin]);

    useEffect(() => () => clear(), [clear]);

    const handleOpen = (event: MouseEvent<HTMLElement>) => {
        setAnchor(event.currentTarget);
        void load();
    };

    const mutate = async (item: NotificationItem, operation: "read" | "dismiss") => {
        const request = begin();
        try {
            const updated = operation === "read"
                ? await markNotificationRead(item.public_id, request.signal)
                : await dismissNotification(item.public_id, request.signal);
            if (request.isCurrent()) setItems((current) => current.map((candidate) => candidate.public_id === updated.public_id ? updated : candidate));
        } catch {
            if (request.isCurrent()) setError("Notification action was not applied.");
        } finally {
            request.release();
        }
    };

    if (!user || user.role === "admin") return null;

    return (
        <>
            <IconButton aria-label={notificationButtonLabel} onClick={handleOpen} color="inherit">
                <Badge badgeContent={unreadCount} color="primary" max={99}>
                    <NotificationsNoneOutlinedIcon />
                </Badge>
            </IconButton>
            <Popover
                open={open}
                anchorEl={anchor}
                onClose={() => setAnchor(null)}
                aria-label="Notifications"
                slotProps={{ paper: { sx: { width: "min(92vw, 420px)", maxHeight: 480, p: 1 } } }}
            >
                <Box component="section" aria-labelledby="notification-center-heading">
                    <Typography id="notification-center-heading" variant="h6" sx={{ px: 1, py: 0.5 }}>Notifications</Typography>
                    <Divider />
                    {loading && <Stack alignItems="center" sx={{ p: 2 }}><CircularProgress size={24} aria-label="Loading notifications" /></Stack>}
                    {error && <Alert severity="error" role="alert" sx={{ m: 1 }}>{error}</Alert>}
                    {!loading && !error && items.length === 0 && <Typography role="status" sx={{ p: 2 }}>No active notifications.</Typography>}
                    {!loading && items.length > 0 && (
                        <List aria-label="Active notifications" dense>
                            {items.map((item) => (
                                <ListItem key={item.public_id} divider alignItems="flex-start" secondaryAction={
                                    <Stack direction="row" spacing={0.5}>
                                        {item.state === "UNREAD" && <Button size="small" onClick={() => void mutate(item, "read")} aria-label={`Mark notification as read: ${notificationLabel(item)}`}>Read</Button>}
                                        <Button size="small" onClick={() => void mutate(item, "dismiss")} aria-label={`Dismiss notification: ${notificationLabel(item)}`}>Dismiss</Button>
                                    </Stack>
                                }>
                                    <ListItemText primary={notificationLabel(item)} secondary={new Date(item.created_at).toLocaleString()} />
                                </ListItem>
                            ))}
                        </List>
                    )}
                </Box>
            </Popover>
        </>
    );
}
