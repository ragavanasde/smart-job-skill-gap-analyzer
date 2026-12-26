import api from "./api";

export type NotificationItem = {
    public_id: string;
    notification_kind: string;
    template_code: string;
    parameters: Record<string, string | number | boolean>;
    state: "UNREAD" | "READ" | "DISMISSED" | "EXPIRED";
    created_at: string;
    expires_at: string | null;
};

export type NotificationList = { items: NotificationItem[]; next_cursor: string | null };

export function listNotifications(signal?: AbortSignal, cursor?: string): Promise<NotificationList> {
    return api.get<NotificationList>("/notifications", {
        params: cursor ? { cursor } : undefined,
        signal,
    }).then(({ data }) => data);
}

export function markNotificationRead(publicId: string, signal?: AbortSignal): Promise<NotificationItem> {
    return api.post<NotificationItem>(`/notifications/${publicId}/read`, undefined, { signal }).then(({ data }) => data);
}

export function dismissNotification(publicId: string, signal?: AbortSignal): Promise<NotificationItem> {
    return api.post<NotificationItem>(`/notifications/${publicId}/dismiss`, undefined, { signal }).then(({ data }) => data);
}
