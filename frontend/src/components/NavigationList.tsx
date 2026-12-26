import {
    List,
    ListItemButton,
    ListItemIcon,
    ListItemText,
    ListSubheader,
} from "@mui/material";
import { Link, useLocation } from "react-router-dom";

import {
    getNavigationGroups,
    isNavigationItemActive,
    type NavigationRole,
} from "../navigation/navigation";

type Props = {
    role: NavigationRole;
    ariaLabel: string;
    onNavigate?: () => void;
};

export default function NavigationList({ role, ariaLabel, onNavigate }: Props) {
    const location = useLocation();

    return (
        <List component="div" aria-label={ariaLabel} sx={{ py: 1 }}>
            {getNavigationGroups(role).map((group) => (
                <List
                    component="div"
                    disablePadding
                    key={group.label}
                    subheader={(
                        <ListSubheader
                            component="div"
                            disableSticky
                            sx={{ bgcolor: "transparent", lineHeight: 2.5, fontWeight: 700 }}
                        >
                            {group.label}
                        </ListSubheader>
                    )}
                >
                    {group.items.map((item) => {
                        const active = isNavigationItemActive(item, location.pathname);
                        const Icon = item.icon;
                        return (
                            <ListItemButton
                                key={item.path}
                                component={Link}
                                to={item.path}
                                selected={active}
                                aria-current={active ? "page" : undefined}
                                onClick={onNavigate}
                                sx={{
                                    mx: 1,
                                    mb: 0.5,
                                    borderRadius: 2,
                                    minHeight: 44,
                                    "&.Mui-selected": {
                                        bgcolor: "primary.main",
                                        color: "primary.contrastText",
                                        "&:hover": { bgcolor: "primary.dark" },
                                        "& .MuiListItemIcon-root": { color: "inherit" },
                                    },
                                }}
                            >
                                <ListItemIcon sx={{ minWidth: 38 }} aria-hidden="true">
                                    <Icon fontSize="small" />
                                </ListItemIcon>
                                <ListItemText primary={item.label} primaryTypographyProps={{ fontWeight: 650 }} />
                            </ListItemButton>
                        );
                    })}
                </List>
            ))}
        </List>
    );
}
