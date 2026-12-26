import { Divider, Drawer, Toolbar, Typography } from "@mui/material";

import { useAuth } from "../contexts/AuthContext";
import NavigationList from "./NavigationList";

export const drawerWidth = 256;

export default function Sidebar() {
    const { user } = useAuth();
    const role = user?.role === "admin" ? "admin" : "user";

    return (
        <Drawer
            component="nav"
            aria-label={role === "admin" ? "Administrator navigation" : "Candidate navigation"}
            variant="permanent"
            sx={{
                width: drawerWidth,
                flexShrink: 0,
                display: { xs: "none", md: "block" },
                "& .MuiDrawer-paper": {
                    width: drawerWidth,
                    boxSizing: "border-box",
                    overflowX: "hidden",
                    overflowY: "auto",
                },
            }}
        >
            <Toolbar>
                <Typography component="span" variant="h6" fontWeight={750}>Skill Gap</Typography>
            </Toolbar>
            <Divider />
            <NavigationList role={role} ariaLabel="Desktop destinations" />
        </Drawer>
    );
}
