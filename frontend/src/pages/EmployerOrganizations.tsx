import {
    Alert,
    Box,
    Button,
    Card,
    CardContent,
    Chip,
    Divider,
    Dialog,
    DialogActions,
    DialogContent,
    DialogTitle,
    FormControl,
    InputLabel,
    MenuItem,
    Select,
    Stack,
    Table,
    TableBody,
    TableCell,
    TableContainer,
    TableHead,
    TableRow,
    TextField,
    Typography,
} from "@mui/material";
import type { SxProps, Theme } from "@mui/material/styles";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import {
    inviteOrganizationMember,
    listOrganizationMemberships,
    listOrganizations,
    organizationErrorMessage,
    submitOrganizationVerification,
    transferOrganizationOwnership,
    updateOrganizationMembership,
    getOrganizationClosureState,
    requestOrganizationClosure,
    type OrganizationMembership,
    type OrganizationRole,
    type OrganizationSummary,
} from "../api/organizationApi";
import { isRecentMfaRequired } from "../api/mfaApi";
import MfaStepUpDialog from "../components/MfaStepUpDialog";
import { Link as RouterLink } from "react-router-dom";
import { EmptyState, ErrorState, LoadingState } from "../components/PageState";
import { useAuth } from "../contexts/AuthContext";
import useSensitiveRequestScope, { isAuthorizationLoss } from "../hooks/useSensitiveRequestScope";

type PendingOperation = { label: string; run: () => Promise<void> };

const manageableVerificationStates = new Set(["UNVERIFIED", "REJECTED", "EXPIRED", "REVOKED"]);

type StatusTone = "default" | "success" | "warning" | "error" | "info";

const statusChipColors: Record<StatusTone, Record<"light" | "dark", { background: string; foreground: string }>> = {
    default: {
        light: { background: "#37474f", foreground: "#ffffff" },
        dark: { background: "#cfd8dc", foreground: "#172126" },
    },
    success: {
        light: { background: "#1b5e20", foreground: "#ffffff" },
        dark: { background: "#a5d6a7", foreground: "#102a12" },
    },
    warning: {
        light: { background: "#7a3e00", foreground: "#ffffff" },
        dark: { background: "#ffcc80", foreground: "#3d2100" },
    },
    error: {
        light: { background: "#b71c1c", foreground: "#ffffff" },
        dark: { background: "#ef9a9a", foreground: "#3b0909" },
    },
    info: {
        light: { background: "#01579b", foreground: "#ffffff" },
        dark: { background: "#90caf9", foreground: "#08243a" },
    },
};

function statusTone(status: string): StatusTone {
    if (status === "ACTIVE" || status === "VERIFIED") return "success";
    if (status === "PENDING" || status === "DRAFT") return "info";
    if (status === "SUSPENDED" || status === "EXPIRED") return "warning";
    if (status === "CLOSED" || status === "REJECTED" || status === "REVOKED") return "error";
    return "default";
}

function statusChipSx(status: string): SxProps<Theme> {
    return (theme) => {
        const colors = statusChipColors[statusTone(status)][theme.palette.mode];
        return {
            backgroundColor: colors.background,
            color: colors.foreground,
            "& .MuiChip-label": { color: "inherit" },
        };
    };
}

function MemberRow({
    member,
    organization,
    currentUserId,
    onUpdate,
    onTransfer,
}: {
    member: OrganizationMembership;
    organization: OrganizationSummary;
    currentUserId: number;
    onUpdate: (member: OrganizationMembership, role: Exclude<OrganizationRole, "OWNER">, status: OrganizationMembership["status"]) => void;
    onTransfer: (member: OrganizationMembership) => void;
}) {
    const [role, setRole] = useState<Exclude<OrganizationRole, "OWNER">>(
        member.role === "OWNER" ? "ADMIN" : member.role,
    );
    const [membershipStatus, setMembershipStatus] = useState(member.status);
    const actorIsOwner = organization.role === "OWNER";
    const targetIsManageable = member.user_id !== currentUserId && member.role !== "OWNER";
    const adminMayManage = organization.role === "ADMIN" && ["RECRUITER", "VIEWER"].includes(member.role);
    const canManage = targetIsManageable && (actorIsOwner || adminMayManage);

    return (
        <TableRow>
            <TableCell>Member {member.id}</TableCell>
            <TableCell>
                {canManage ? (
                    <Select
                        size="small"
                        value={role}
                        aria-label={`Role for member ${member.id}`}
                        onChange={(event) => setRole(event.target.value as Exclude<OrganizationRole, "OWNER">)}
                    >
                        {actorIsOwner && <MenuItem value="ADMIN">Administrator</MenuItem>}
                        <MenuItem value="RECRUITER">Recruiter</MenuItem>
                        <MenuItem value="VIEWER">Viewer</MenuItem>
                    </Select>
                ) : member.role}
            </TableCell>
            <TableCell>
                {canManage ? (
                    <Select
                        size="small"
                        value={membershipStatus}
                        aria-label={`Status for member ${member.id}`}
                        onChange={(event) => setMembershipStatus(event.target.value as OrganizationMembership["status"])}
                    >
                        <MenuItem value="ACTIVE">Active</MenuItem>
                        <MenuItem value="SUSPENDED">Suspended</MenuItem>
                        <MenuItem value="REMOVED">Removed</MenuItem>
                    </Select>
                ) : member.status}
            </TableCell>
            <TableCell align="right">
                {canManage && (
                    <Stack direction={{ xs: "column", sm: "row" }} spacing={1} justifyContent="flex-end">
                        <Button size="small" onClick={() => onUpdate(member, role, membershipStatus)}>Save</Button>
                        {actorIsOwner && member.status === "ACTIVE" && (
                            <Button size="small" color="warning" onClick={() => onTransfer(member)}>
                                Transfer ownership
                            </Button>
                        )}
                    </Stack>
                )}
            </TableCell>
        </TableRow>
    );
}

export default function EmployerOrganizations() {
    const { user } = useAuth();
    const [organizations, setOrganizations] = useState<OrganizationSummary[]>([]);
    const [selectedId, setSelectedId] = useState("");
    const [members, setMembers] = useState<OrganizationMembership[]>([]);
    const [loading, setLoading] = useState(true);
    const [membersLoading, setMembersLoading] = useState(false);
    const [error, setError] = useState("");
    const [memberError, setMemberError] = useState("");
    const [message, setMessage] = useState("");
    const [inviteEmail, setInviteEmail] = useState("");
    const [inviteRole, setInviteRole] = useState<Exclude<OrganizationRole, "OWNER">>("RECRUITER");
    const [pendingOperation, setPendingOperation] = useState<PendingOperation | null>(null);
    const [closureState, setClosureState] = useState<Awaited<ReturnType<typeof getOrganizationClosureState>> | null>(null);
    const [closureDialogOpen, setClosureDialogOpen] = useState(false);
    const closureCommandKey = useRef<string | null>(null);
    const { begin, clear } = useSensitiveRequestScope(`employer-organizations:${selectedId}:${user?.id ?? "signed-out"}`);

    const selected = useMemo(
        () => organizations.find((organization) => organization.public_id === selectedId) ?? null,
        [organizations, selectedId],
    );
    const canAdminister = selected?.role === "OWNER" || selected?.role === "ADMIN";
    const tenantAvailable = selected?.lifecycle_status === "DRAFT" || selected?.lifecycle_status === "ACTIVE";

    const loadOrganizations = useCallback(async () => {
        const request = begin();
        setLoading(true);
        setError("");
        try {
            const rows = await listOrganizations(request.signal);
            if (!request.isCurrent()) return;
            setOrganizations(rows);
            setSelectedId((current) => rows.some((item) => item.public_id === current)
                ? current
                : (rows[0]?.public_id ?? ""));
        } catch (caught) {
            if (!request.isCurrent()) return;
            setOrganizations([]);
            setSelectedId("");
            const message = organizationErrorMessage(caught, "Unable to load employer organizations.");
            setError(message);
            // clear() advances the sensitive-request generation and therefore
            // makes request.isCurrent() false. Finalize the visible loading
            // branch before clearing so a denied response cannot strand the
            // page on an infinite spinner and hide the non-disclosing alert.
            setLoading(false);
            if (isAuthorizationLoss(caught)) clear();
        } finally {
            request.release();
            if (request.isCurrent()) setLoading(false);
        }
    }, [begin, clear]);

    const loadMembers = useCallback(async (organization: OrganizationSummary) => {
        if (!["OWNER", "ADMIN"].includes(organization.role)) {
            setMembers([]);
            setMemberError("");
            return;
        }
        setMembersLoading(true);
        setMemberError("");
        const request = begin();
        try {
            const rows = await listOrganizationMemberships(organization.public_id, request.signal);
            if (!request.isCurrent()) return;
            setMembers(rows);
        } catch (caught) {
            if (!request.isCurrent()) return;
            setMembers([]);
            const message = organizationErrorMessage(caught, "Unable to load organization memberships.");
            setMemberError(message);
            setMembersLoading(false);
            if (isAuthorizationLoss(caught)) clear();
        } finally {
            request.release();
            if (request.isCurrent()) setMembersLoading(false);
        }
    }, [begin, clear]);

    const loadClosureState = useCallback(async (organization: OrganizationSummary) => {
        if (organization.role !== "OWNER") {
            setClosureState(null);
            return;
        }
        const request = begin();
        try {
            const state = await getOrganizationClosureState(organization.public_id, request.signal);
            if (request.isCurrent()) setClosureState(state);
        } catch {
            if (request.isCurrent()) setClosureState(null);
        } finally {
            request.release();
        }
    }, [begin]);

    useEffect(() => { void loadOrganizations(); }, [loadOrganizations]);
    useEffect(() => {
        if (!user) {
            setOrganizations([]);
            setSelectedId("");
            setMembers([]);
            setClosureState(null);
            setClosureDialogOpen(false);
            setError("");
            setMemberError("");
            setMessage("");
        }
    }, [user]);
    useEffect(() => {
        if (selected && tenantAvailable) void loadMembers(selected);
        else {
            setMembers([]);
            setMemberError("");
        }
    }, [loadMembers, selected, tenantAvailable]);
    useEffect(() => {
        setClosureState(null);
        if (selected) void loadClosureState(selected);
    }, [loadClosureState, selected]);

    const runPrivileged = async (operation: PendingOperation) => {
        setError("");
        setMessage("");
        try {
            await operation.run();
        } catch (caught) {
            if (isRecentMfaRequired(caught)) {
                setPendingOperation(operation);
                return;
            }
            setError(organizationErrorMessage(caught, `Unable to ${operation.label}.`));
        }
    };

    const invite = async () => {
        if (!selected) return;
        await runPrivileged({
            label: "create the invitation",
            run: async () => {
                const invitation = await inviteOrganizationMember(selected.public_id, inviteEmail, inviteRole);
                setInviteEmail("");
                setMessage(`Invitation recorded and expires ${new Date(invitation.expires_at).toLocaleString()}. Live email delivery remains disabled.`);
            },
        });
    };

    const updateMember = async (
        member: OrganizationMembership,
        role: Exclude<OrganizationRole, "OWNER">,
        status: OrganizationMembership["status"],
    ) => {
        if (!selected) return;
        await runPrivileged({
            label: "update the membership",
            run: async () => {
                await updateOrganizationMembership(selected.public_id, member.id, role, status);
                await loadMembers(selected);
                setMessage("Membership updated. Existing sessions for that member were revoked.");
            },
        });
    };

    const transferOwner = async (member: OrganizationMembership) => {
        if (!selected) return;
        await runPrivileged({
            label: "transfer ownership",
            run: async () => {
                await transferOrganizationOwnership(selected.public_id, member.id);
                setMessage("Ownership transferred. Sign in again before further organization access.");
            },
        });
    };

    const submitVerification = async () => {
        if (!selected) return;
        await runPrivileged({
            label: "submit manual verification",
            run: async () => {
                await submitOrganizationVerification(selected);
                setMessage("Manual verification review requested. No live provider was contacted.");
                await loadOrganizations();
            },
        });
    };

    const closeOrganization = async () => {
        if (!selected || !closureState) return;
        if (!closureCommandKey.current?.startsWith(`org-close-${selected.public_id}-`)) {
            closureCommandKey.current = `org-close-${selected.public_id}-${Date.now()}`;
        }
        const operationKey = closureCommandKey.current;
        await runPrivileged({
            label: "close the organization",
            run: async () => {
                const request = begin();
                try {
                    const result = await requestOrganizationClosure(selected.public_id, {
                        idempotency_key: operationKey,
                        expected_organization_version: closureState.organization_version,
                        expected_membership_version: closureState.membership_version,
                        reason_code: "OWNER_REQUESTED_CLOSURE",
                    }, request.signal);
                    if (!request.isCurrent()) return;
                    closureCommandKey.current = null;
                    setClosureDialogOpen(false);
                    setOrganizations((current) => current.map((item) => item.public_id === selected.public_id
                        ? { ...item, lifecycle_status: "CLOSED" }
                        : item));
                    setMessage(result.financial_reconciliation_required
                        ? "Organization closed. Financial reconciliation evidence remains retained and access is disabled."
                        : "Organization closed. Employer access and disclosures are disabled.");
                } finally {
                    request.release();
                }
            },
        });
    };

    if (loading) return <LoadingState label="Loading employer organizations" />;
    if (error && organizations.length === 0) {
        return <ErrorState message={error} onRetry={() => void loadOrganizations()} />;
    }
    if (organizations.length === 0) {
        return (
            <Box sx={{ maxWidth: 900, mx: "auto" }}>
                <Typography variant="h4" fontWeight={700} sx={{ mb: 2 }}>Employer organizations</Typography>
                <EmptyState
                    title="No available employer organization"
                    description="Your account has no active organization membership. Candidate workflows remain available from the main navigation."
                />
            </Box>
        );
    }

    return (
        <Stack spacing={3} sx={{ maxWidth: 1100, mx: "auto" }}>
            <Box>
                <Typography variant="h4" fontWeight={700}>Employer organizations</Typography>
                <Typography color="text.secondary">
                    Organization access comes only from your active server-verified membership.
                </Typography>
            </Box>
            {error && <ErrorState message={error} />}
            {message && <Alert severity="success" role="status">{message}</Alert>}
            <Stack direction={{ xs: "column", sm: "row" }} spacing={1}>
                <Button component={RouterLink} to="/employer-jobs" variant="contained">Open employer jobs</Button>
                <Button component={RouterLink} to="/employer-recruitment" variant="outlined">Open recruitment workspace</Button>
            </Stack>

            <FormControl fullWidth>
                <InputLabel id="organization-selector-label">Organization</InputLabel>
                <Select
                    labelId="organization-selector-label"
                    label="Organization"
                    value={selectedId}
                    onChange={(event) => {
                        setSelectedId(event.target.value);
                        setClosureState(null);
                        setClosureDialogOpen(false);
                        setMessage("");
                        setError("");
                    }}
                >
                    {organizations.map((organization) => (
                        <MenuItem key={organization.public_id} value={organization.public_id}>
                            {organization.display_name}
                        </MenuItem>
                    ))}
                </Select>
            </FormControl>

            {selected && (
                <Card component="section" aria-labelledby="organization-profile-heading">
                    <CardContent>
                        <Stack spacing={2}>
                            <Box>
                                <Typography id="organization-profile-heading" variant="h5" fontWeight={700}>
                                    {selected.display_name}
                                </Typography>
                                <Typography color="text.secondary">Your role: {selected.role}</Typography>
                            </Box>
                            <Stack direction="row" spacing={1} useFlexGap flexWrap="wrap">
                                <Chip label={`Lifecycle: ${selected.lifecycle_status}`} sx={statusChipSx(selected.lifecycle_status)} />
                                <Chip label={`Verification: ${selected.verification_status}`} sx={statusChipSx(selected.verification_status)} />
                            </Stack>
                            {!tenantAvailable && (
                                <Alert severity="warning">
                                    This organization is {selected.lifecycle_status.toLowerCase()}. Tenant operations are disabled.
                                </Alert>
                            )}
                            {["EXPIRED", "REVOKED", "REJECTED"].includes(selected.verification_status) && (
                                <Alert severity="warning">
                                    Verification is {selected.verification_status.toLowerCase()}. Recruitment capabilities remain disabled.
                                </Alert>
                            )}
                            {canAdminister && tenantAvailable && manageableVerificationStates.has(selected.verification_status) && (
                                <Button variant="outlined" onClick={() => void submitVerification()}>
                                    Request manual verification review
                                </Button>
                            )}
                            {selected.role === "OWNER" && selected.lifecycle_status === "ACTIVE" && selected.verification_status === "VERIFIED" && closureState?.can_request && (
                                <Button
                                    color="error"
                                    variant="outlined"
                                    onClick={() => setClosureDialogOpen(true)}
                                >
                                    Close organization
                                </Button>
                            )}
                        </Stack>
                    </CardContent>
                </Card>
            )}

            {selected && canAdminister && tenantAvailable && (
                <Card component="section" aria-labelledby="membership-heading">
                    <CardContent>
                        <Stack spacing={2}>
                            <Typography id="membership-heading" variant="h5" fontWeight={700}>Membership administration</Typography>
                            <Alert severity="info">
                                Roles and organization IDs shown by the browser never grant authority; every operation is re-authorized by the backend.
                            </Alert>
                            <Stack direction={{ xs: "column", md: "row" }} spacing={2} alignItems={{ md: "flex-end" }}>
                                <TextField
                                    label="Invitee email"
                                    type="email"
                                    value={inviteEmail}
                                    onChange={(event) => setInviteEmail(event.target.value)}
                                    autoComplete="off"
                                    fullWidth
                                />
                                <FormControl sx={{ minWidth: 180 }}>
                                    <InputLabel id="invitation-role-label">Role</InputLabel>
                                    <Select
                                        labelId="invitation-role-label"
                                        label="Role"
                                        value={inviteRole}
                                        onChange={(event) => setInviteRole(event.target.value as Exclude<OrganizationRole, "OWNER">)}
                                    >
                                        {selected.role === "OWNER" && <MenuItem value="ADMIN">Administrator</MenuItem>}
                                        <MenuItem value="RECRUITER">Recruiter</MenuItem>
                                        <MenuItem value="VIEWER">Viewer</MenuItem>
                                    </Select>
                                </FormControl>
                                <Button variant="contained" disabled={!inviteEmail.trim()} onClick={() => void invite()}>
                                    Create invitation
                                </Button>
                            </Stack>
                            <Divider />
                            {memberError && <ErrorState message={memberError} onRetry={() => void loadMembers(selected)} />}
                            {membersLoading ? <LoadingState label="Loading organization memberships" /> : (
                                <TableContainer>
                                    <Table size="small">
                                        <caption>Organization memberships available to your authorized administrative role.</caption>
                                        <TableHead>
                                            <TableRow>
                                                <TableCell>Member</TableCell>
                                                <TableCell>Role</TableCell>
                                                <TableCell>Status</TableCell>
                                                <TableCell align="right">Actions</TableCell>
                                            </TableRow>
                                        </TableHead>
                                        <TableBody>
                                            {members.map((member) => (
                                                <MemberRow
                                                    key={member.id}
                                                    member={member}
                                                    organization={selected}
                                                    currentUserId={user?.id ?? -1}
                                                    onUpdate={(row, role, status) => void updateMember(row, role, status)}
                                                    onTransfer={(row) => void transferOwner(row)}
                                                />
                                            ))}
                                        </TableBody>
                                    </Table>
                                </TableContainer>
                            )}
                        </Stack>
                    </CardContent>
                </Card>
            )}

            <MfaStepUpDialog
                open={pendingOperation !== null}
                operationLabel={pendingOperation?.label ?? "change organization settings"}
                onCancel={() => setPendingOperation(null)}
                onVerified={async () => {
                    const operation = pendingOperation;
                    setPendingOperation(null);
                    if (operation) await runPrivileged(operation);
                }}
            />
            <Dialog
                open={closureDialogOpen}
                onClose={() => setClosureDialogOpen(false)}
                aria-labelledby="organization-closure-dialog-title"
            >
                <DialogTitle id="organization-closure-dialog-title">Close organization</DialogTitle>
                <DialogContent>
                    <Typography>
                        Closing this organization immediately disables employer access, publication and current disclosures.
                        Immutable consent, recruitment, security and financial evidence is retained.
                    </Typography>
                </DialogContent>
                <DialogActions>
                    <Button onClick={() => setClosureDialogOpen(false)}>Cancel</Button>
                    <Button color="error" variant="contained" onClick={() => void closeOrganization()}>
                        Confirm organization closure
                    </Button>
                </DialogActions>
            </Dialog>
        </Stack>
    );
}
