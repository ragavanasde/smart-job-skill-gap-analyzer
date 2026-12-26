import { useEffect, useRef, useState } from "react";
import { Alert } from "@mui/material";

export default function MfaExpiryNotice({
    deadline,
    onExpire,
}: {
    deadline: number;
    onExpire: () => void;
}) {
    const expireCallback = useRef(onExpire);
    const [remainingSeconds, setRemainingSeconds] = useState(() =>
        Math.max(0, Math.ceil((deadline - Date.now()) / 1000)),
    );

    useEffect(() => {
        expireCallback.current = onExpire;
    }, [onExpire]);

    useEffect(() => {
        let notified = false;
        const update = () => {
            const remaining = Math.max(0, Math.ceil((deadline - Date.now()) / 1000));
            setRemainingSeconds(remaining);
            if (remaining === 0 && !notified) {
                notified = true;
                expireCallback.current();
            }
        };
        update();
        const timer = window.setInterval(update, 1000);
        return () => window.clearInterval(timer);
    }, [deadline]);

    if (remainingSeconds === 0) {
        return <Alert severity="error">This restricted MFA capability has expired.</Alert>;
    }
    const minutes = Math.floor(remainingSeconds / 60);
    const seconds = String(remainingSeconds % 60).padStart(2, "0");
    return <Alert severity="warning">Complete this step within {minutes}:{seconds}.</Alert>;
}
