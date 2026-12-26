import type { ComponentType } from "react";
import type { SvgIconProps } from "@mui/material/SvgIcon";
import AdminPanelSettingsOutlinedIcon from "@mui/icons-material/AdminPanelSettingsOutlined";
import AnalyticsOutlinedIcon from "@mui/icons-material/AnalyticsOutlined";
import BusinessOutlinedIcon from "@mui/icons-material/BusinessOutlined";
import CodeOutlinedIcon from "@mui/icons-material/CodeOutlined";
import DashboardOutlinedIcon from "@mui/icons-material/DashboardOutlined";
import GpsFixedOutlinedIcon from "@mui/icons-material/GpsFixedOutlined";
import HistoryOutlinedIcon from "@mui/icons-material/HistoryOutlined";
import LockOutlinedIcon from "@mui/icons-material/LockOutlined";
import PersonOutlineOutlinedIcon from "@mui/icons-material/PersonOutlineOutlined";
import RecordVoiceOverOutlinedIcon from "@mui/icons-material/RecordVoiceOverOutlined";
import RouteOutlinedIcon from "@mui/icons-material/RouteOutlined";
import SchoolOutlinedIcon from "@mui/icons-material/SchoolOutlined";
import TimelineOutlinedIcon from "@mui/icons-material/TimelineOutlined";
import UploadFileOutlinedIcon from "@mui/icons-material/UploadFileOutlined";
import WorkOutlineIcon from "@mui/icons-material/WorkOutline";
import GroupsOutlinedIcon from "@mui/icons-material/GroupsOutlined";
import VerifiedOutlinedIcon from "@mui/icons-material/VerifiedOutlined";
import AccountBalanceWalletOutlinedIcon from "@mui/icons-material/AccountBalanceWalletOutlined";
import CategoryOutlinedIcon from "@mui/icons-material/CategoryOutlined";

export type NavigationRole = "user" | "admin";

export type NavigationItem = {
    label: string;
    path: string;
    aliases?: readonly string[];
    icon: ComponentType<SvgIconProps>;
};

export type NavigationGroup = {
    label: string;
    items: readonly NavigationItem[];
};

const candidateNavigationGroups: readonly NavigationGroup[] = [
    {
        label: "Overview",
        items: [
            { label: "Dashboard", path: "/", aliases: ["/dashboard"], icon: DashboardOutlinedIcon },
        ],
    },
    {
        label: "Resume",
        items: [
            { label: "Upload Resume", path: "/upload", icon: UploadFileOutlinedIcon },
            { label: "Resume History", path: "/history", icon: HistoryOutlinedIcon },
        ],
    },
    {
        label: "Discover",
        items: [
            { label: "Jobs & Target", path: "/jobs", icon: WorkOutlineIcon },
            { label: "Role Catalog", path: "/catalog", icon: CategoryOutlinedIcon },
            { label: "Company Preparation", path: "/companies", icon: BusinessOutlinedIcon },
        ],
    },
    {
        label: "Plan & Learn",
        items: [
            { label: "Roadmap", path: "/roadmap", icon: RouteOutlinedIcon },
            { label: "Learning", path: "/learning", icon: SchoolOutlinedIcon },
            { label: "My Credentials", path: "/credentials", icon: VerifiedOutlinedIcon },
            { label: "Subscription & Billing", path: "/subscription", icon: AccountBalanceWalletOutlinedIcon },
            { label: "Privacy & Data", path: "/privacy", icon: LockOutlinedIcon },
            { label: "Career GPS", path: "/career-gps", icon: GpsFixedOutlinedIcon },
            { label: "Analytics", path: "/analytics", icon: AnalyticsOutlinedIcon },
        ],
    },
    {
        label: "Practice",
        items: [
            { label: "Mock Interview", path: "/interviews", icon: RecordVoiceOverOutlinedIcon },
            { label: "Coding Practice", path: "/coding-practice", icon: CodeOutlinedIcon },
        ],
    },
    {
        label: "Track",
        items: [
            { label: "Applications", path: "/applications", icon: TimelineOutlinedIcon },
        ],
    },
    {
        label: "Account",
        items: [
            { label: "Employer Organizations", path: "/employer-organizations", icon: BusinessOutlinedIcon },
            { label: "Employer Jobs", path: "/employer-jobs", icon: WorkOutlineIcon },
            { label: "Recruitment Workspace", path: "/employer-recruitment", icon: GroupsOutlinedIcon },
            { label: "Profile", path: "/profile", icon: PersonOutlineOutlinedIcon },
            { label: "MFA Security", path: "/security/mfa", icon: LockOutlinedIcon },
        ],
    },
];

const adminNavigationGroups: readonly NavigationGroup[] = [
    {
        label: "Administration",
        items: [
            { label: "Admin Dashboard", path: "/admin", icon: AdminPanelSettingsOutlinedIcon },
        ],
    },
    {
        label: "Account",
        items: [
            { label: "Profile", path: "/profile", icon: PersonOutlineOutlinedIcon },
            { label: "MFA Security", path: "/security/mfa", icon: LockOutlinedIcon },
        ],
    },
];

export function getNavigationGroups(role: NavigationRole): readonly NavigationGroup[] {
    return role === "admin" ? adminNavigationGroups : candidateNavigationGroups;
}

export function isNavigationItemActive(item: NavigationItem, pathname: string): boolean {
    return [item.path, ...(item.aliases ?? [])].some((path) => (
        path === "/"
            ? pathname === "/"
            : pathname === path || pathname.startsWith(`${path}/`)
    ));
}

export function getNavigationLabel(role: NavigationRole, pathname: string): string {
    for (const group of getNavigationGroups(role)) {
        const item = group.items.find((candidate) => isNavigationItemActive(candidate, pathname));
        if (item) return item.label;
    }
    return "Page not found";
}
