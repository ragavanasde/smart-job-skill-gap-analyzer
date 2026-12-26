import {
    AppBar,
    Avatar,
    Box,
    Divider,
    Drawer,
    IconButton,
    Menu,
    MenuItem,
    Toolbar,
    Typography,
} from "@mui/material";
import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";

import Brightness4Icon from "@mui/icons-material/Brightness4";
import Brightness7Icon from "@mui/icons-material/Brightness7";
import LogoutIcon from "@mui/icons-material/Logout";
import MenuIcon from "@mui/icons-material/Menu";
import PersonIcon from "@mui/icons-material/Person";

import { useAuth } from "../contexts/AuthContext";
import { useThemeMode } from "../hooks/useTheme";
import NavigationList from "./NavigationList";
import NotificationCenter from "./NotificationCenter";

export default function Navbar() {
    const { mode, toggle } = useThemeMode();
    const { user, logout } = useAuth();
    const navigate = useNavigate();
    const role = user?.role === "admin" ? "admin" : "user";
    const profileInitial = user?.full_name?.trim().charAt(0).toUpperCase() || "";

    const [mobileNavigationOpen, setMobileNavigationOpen] = useState(false);
    const [profileMenu, setProfileMenu] = useState<HTMLElement | null>(null);

    async function handleLogout() {
        setProfileMenu(null);
        await logout();
        navigate("/login", { replace: true });
    }

    return (
        <AppBar
            component="header"
            position="static"
            elevation={1}
            sx={{
                bgcolor: "background.paper",
                color: "text.primary",
                borderBottom: "1px solid",
                borderColor: "divider",
                maxWidth: "100%",
            }}
        >
            <Toolbar sx={{ gap: { xs: 0.5, sm: 1 }, px: { xs: 1, sm: 2 } }}>
                <Typography
                    variant="h6"
                    fontWeight="bold"
                    noWrap
                    sx={{ flexGrow: 1, minWidth: 0 }}
                >
                    <Box component="span" sx={{ display: { xs: "none", sm: "inline" } }}>
                        Smart Job Skill Gap Analyzer
                    </Box>
                    <Box component="span" sx={{ display: { xs: "inline", sm: "none" } }}>
                        Skill Gap
                    </Box>
                </Typography>

                <IconButton
                    aria-label="Open navigation menu"
                    aria-controls="mobile-navigation"
                    aria-expanded={mobileNavigationOpen}
                    sx={{ display: { xs: "inline-flex", md: "none" }, flexShrink: 0 }}
                    onClick={() => setMobileNavigationOpen(true)}
                >
                    <MenuIcon />
                </IconButton>

                <Drawer
                    id="mobile-navigation"
                    component="nav"
                    aria-label={role === "admin" ? "Administrator mobile navigation" : "Candidate mobile navigation"}
                    anchor="left"
                    open={mobileNavigationOpen}
                    onClose={() => setMobileNavigationOpen(false)}
                    ModalProps={{ keepMounted: true }}
                    sx={{
                        display: { xs: "block", md: "none" },
                        "& .MuiDrawer-paper": {
                            width: "min(88vw, 320px)",
                            overflowX: "hidden",
                            overflowY: "auto",
                        },
                    }}
                >
                    <Toolbar>
                        <Typography variant="h6" fontWeight={750}>Navigation</Typography>
                    </Toolbar>
                    <Divider />
                    <NavigationList
                        role={role}
                        ariaLabel="Mobile destinations"
                        onNavigate={() => setMobileNavigationOpen(false)}
                    />
                </Drawer>

                <IconButton
                    color="inherit"
                    aria-label={mode === "dark" ? "Switch to light mode" : "Switch to dark mode"}
                    onClick={toggle}
                    sx={{ flexShrink: 0 }}
                >
                    {mode === "dark" ? <Brightness7Icon /> : <Brightness4Icon />}
                </IconButton>

                <NotificationCenter />

                <IconButton
                    // The Avatar's initial is visible button content. Include
                    // that initial in the accessible name so WCAG 2.5.3
                    // label-content-name-mismatch cannot occur.
                    aria-label={`Open profile menu${profileInitial ? ` for ${profileInitial}` : ""}`}
                    aria-haspopup="menu"
                    aria-expanded={Boolean(profileMenu)}
                    sx={{ flexShrink: 0 }}
                    onClick={(event) => setProfileMenu(event.currentTarget)}
                >
                    <Avatar sx={{ width: 36, height: 36, bgcolor: "primary.main" }}>
                        {profileInitial || <PersonIcon />}
                    </Avatar>
                </IconButton>

                <Menu
                    anchorEl={profileMenu}
                    open={Boolean(profileMenu)}
                    onClose={() => setProfileMenu(null)}
                >
                    <Box sx={{ px: 2, py: 1, maxWidth: 280 }}>
                        <Typography fontWeight={600} noWrap>{user?.full_name}</Typography>
                        <Typography variant="body2" color="text.secondary" noWrap>{user?.email}</Typography>
                    </Box>
                    <Divider />
                    <MenuItem component={Link} to="/profile" onClick={() => setProfileMenu(null)}>
                        <PersonIcon sx={{ mr: 1, fontSize: 20 }} />
                        My Profile
                    </MenuItem>
                    <MenuItem onClick={() => void handleLogout()}>
                        <LogoutIcon sx={{ mr: 1, fontSize: 20 }} />
                        Logout
                    </MenuItem>
                </Menu>
            </Toolbar>
        </AppBar>
    );
}
