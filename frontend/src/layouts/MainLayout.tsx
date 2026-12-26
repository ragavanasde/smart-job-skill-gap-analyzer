import { Box } from "@mui/material";
import { useEffect, useRef } from "react";
import { Outlet, useLocation } from "react-router-dom";

import EmailVerificationBanner from "../components/EmailVerificationBanner";
import Navbar from "../components/Navbar";
import Sidebar, { drawerWidth } from "../components/Sidebar";
import { useAuth } from "../contexts/AuthContext";
import { getNavigationLabel } from "../navigation/navigation";

const visuallyHidden = {
    border: 0,
    clip: "rect(0 0 0 0)",
    height: "1px",
    margin: "-1px",
    overflow: "hidden",
    padding: 0,
    position: "absolute",
    whiteSpace: "nowrap",
    width: "1px",
} as const;

export default function MainLayout() {
    const { user } = useAuth();
    const location = useLocation();
    const mainRef = useRef<HTMLElement | null>(null);
    const previousPathRef = useRef(location.pathname);
    const role = user?.role === "admin" ? "admin" : "user";
    const pageLabel = getNavigationLabel(role, location.pathname);

    useEffect(() => {
        if (previousPathRef.current === location.pathname) return;
        const frame = window.requestAnimationFrame(() => {
            previousPathRef.current = location.pathname;
            mainRef.current?.focus({ preventScroll: true });
        });
        return () => window.cancelAnimationFrame(frame);
    }, [location.pathname]);

    return (
        <Box sx={{ display: "flex", minHeight: "100vh", maxWidth: "100%", bgcolor: "background.default" }}>
            <Box
                component="a"
                href="#main-content"
                sx={{
                    position: "fixed",
                    left: 8,
                    top: -80,
                    zIndex: "tooltip",
                    bgcolor: "background.paper",
                    color: "text.primary",
                    px: 2,
                    py: 1,
                    borderRadius: 1,
                    boxShadow: 4,
                    "&:focus": { top: 8 },
                }}
            >
                Skip to main content
            </Box>

            <Sidebar />

            <Box
                sx={{
                    flexGrow: 1,
                    minWidth: 0,
                    maxWidth: { xs: "100%", md: `calc(100% - ${drawerWidth}px)` },
                }}
            >
                <Navbar />
                <EmailVerificationBanner />

                <Box
                    component="main"
                    id="main-content"
                    ref={mainRef}
                    tabIndex={-1}
                    sx={{
                        p: { xs: 1.5, sm: 3, lg: 4 },
                        mx: "auto",
                        width: "100%",
                        maxWidth: 1680,
                        minWidth: 0,
                        boxSizing: "border-box",
                        "&:focus": {
                            outline: "2px solid",
                            outlineColor: "primary.main",
                            outlineOffset: -2,
                        },
                        "& > *": { minWidth: 0, maxWidth: "100%" },
                    }}
                >
                    <Box
                        key={location.key}
                        role="status"
                        aria-live="polite"
                        aria-atomic="true"
                        sx={visuallyHidden}
                    >
                        {pageLabel} page loaded
                    </Box>
                    <Outlet />
                </Box>
            </Box>
        </Box>
    );
}
