import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
    Alert, Button, Card, CardActions, CardContent, Chip, Container, Dialog,
    DialogActions, DialogContent, DialogTitle, FormControl, InputLabel, MenuItem,
    Select, Stack, TextField, Typography,
} from "@mui/material";

import {
    createEmployerDraft, employerJobError, listEmployerDraftRevisions, listEmployerDrafts,
    listEmployerPublications, publishEmployerDraft, reviseEmployerDraft,
    suggestEmployerDraft, transitionEmployerPublication, updateEmployerPublication, type EmployerJobContent,
    type EmployerJobDraft, type EmployerJobPublication, type EmployerJobRevision,
} from "../api/employerJobsApi";
import { searchCatalogOccupations, type CatalogOccupationSummary } from "../api/catalogApi";
import { isRecentMfaRequired } from "../api/mfaApi";
import { listOrganizations, type OrganizationSummary } from "../api/organizationApi";
import MfaStepUpDialog from "../components/MfaStepUpDialog";
import { EmptyState, LoadingState } from "../components/PageState";
import useSensitiveRequestScope, { isAuthorizationLoss } from "../hooks/useSensitiveRequestScope";

const emptyContent: EmployerJobContent = {
    title: "", location: "", description: "", department: null,
    employment_type: null, application_url: null, catalog_occupation_key: null,
    catalog_source_key: null, catalog_source_version: null,
    required_skill_keys: [], preferred_skill_keys: [], custom_skills: [],
};
type PendingOperation = { label: string; execute: () => Promise<void> };
type WorkspaceLoadOptions = { successNotice?: string };

export default function EmployerJobs() {
    const [organizations, setOrganizations] = useState<OrganizationSummary[]>([]);
    const [selectedId, setSelectedId] = useState("");
    const selected = useMemo(() => organizations.find((item) => item.public_id === selectedId) ?? null, [organizations, selectedId]);
    const { begin, clear } = useSensitiveRequestScope(`employer-jobs:${selectedId}`);
    const [drafts, setDrafts] = useState<EmployerJobDraft[]>([]);
    const [publications, setPublications] = useState<EmployerJobPublication[]>([]);
    const [loading, setLoading] = useState(true);
    const [error, setError] = useState("");
    const [notice, setNotice] = useState("");
    const [editor, setEditor] = useState<{ draft: EmployerJobDraft | null; content: EmployerJobContent } | null>(null);
    const [revisions, setRevisions] = useState<EmployerJobRevision[] | null>(null);
    const [pendingOperation, setPendingOperation] = useState<PendingOperation | null>(null);
    const [catalogOccupations, setCatalogOccupations] = useState<CatalogOccupationSummary[]>([]);
    const [catalogLoading, setCatalogLoading] = useState(false);
    const [catalogError, setCatalogError] = useState("");
    const [customSkillsText, setCustomSkillsText] = useState("");
    const [suggestedRequiredLabels, setSuggestedRequiredLabels] = useState<string[]>([]);
    const [suggestedPreferredLabels, setSuggestedPreferredLabels] = useState<string[]>([]);
    const commandKeys = useRef(new Map<string, string>());

    const commandKey = (signature: string) => {
        const existing = commandKeys.current.get(signature);
        if (existing) return existing;
        const created = `employer-job:${crypto.randomUUID()}`;
        commandKeys.current.set(signature, created);
        return created;
    };
    const finishCommand = (signature: string) => commandKeys.current.delete(signature);

    const openCreateEditor = async () => {
        setEditor({ draft: null, content: emptyContent });
        setCustomSkillsText("");
        setSuggestedRequiredLabels([]);
        setSuggestedPreferredLabels([]);
        setCatalogError("");
        setCatalogLoading(true);
        const request = begin();
        try {
            const page = await searchCatalogOccupations({ page_size: 25, signal: request.signal });
            if (request.isCurrent()) setCatalogOccupations(page.items);
        } catch {
            if (request.isCurrent()) setCatalogError("Role suggestions are temporarily unavailable. You can still create an ordinary draft.");
        } finally { request.release(); if (request.isCurrent()) setCatalogLoading(false); }
    };

    const applyCatalogRole = async (occupationKey: string) => {
        if (!selectedId || !occupationKey || !editor) return;
        setCatalogLoading(true);
        setCatalogError("");
        const request = begin();
        try {
            const suggestion = await suggestEmployerDraft(selectedId, occupationKey, customSkillsText.split(",").map((value) => value.trim()).filter(Boolean), request.signal);
            if (!request.isCurrent()) return;
            setSuggestedRequiredLabels(suggestion.suggested_required_skill_labels);
            setSuggestedPreferredLabels(suggestion.suggested_preferred_skill_labels);
            setEditor((current) => current ? { ...current, content: { ...suggestion, location: current.content.location || suggestion.location } } : current);
        } catch (caught) {
            if (request.isCurrent()) setCatalogError(employerJobError(caught, "Unable to generate a role suggestion."));
        } finally { request.release(); if (request.isCurrent()) setCatalogLoading(false); }
    };

    const loadOrganizations = useCallback(async () => {
        const request = begin();
        try {
            const items = await listOrganizations();
            if (!request.isCurrent()) return;
            setOrganizations(items);
            setSelectedId((current) => items.some((item) => item.public_id === current) ? current : items[0]?.public_id ?? "");
        } catch (caught) {
            if (request.isCurrent()) setError(employerJobError(caught, "Unable to load employer organizations."));
        } finally { request.release(); }
    }, [begin]);

    const loadWorkspace = useCallback(async ({ successNotice }: WorkspaceLoadOptions = {}) => {
        // The initial empty selection must not invalidate the organizations
        // request that establishes the tenant. Scope changes already clear
        // stale workspace data when a real organization is selected/switched.
        if (selectedId) clear();
        setDrafts([]);
        setPublications([]);
        setError("");
        setNotice("");
        setRevisions(null);
        commandKeys.current.clear();
        if (!selectedId) { setLoading(false); return; }
        const request = begin();
        setLoading(true);
        try {
            const [draftItems, publicationItems] = await Promise.all([
                listEmployerDrafts(selectedId, request.signal),
                listEmployerPublications(selectedId, request.signal),
            ]);
            if (!request.isCurrent()) return;
            setDrafts(draftItems);
            setPublications(publicationItems);
            if (successNotice) setNotice(successNotice);
        } catch (caught) {
            if (request.isCurrent()) {
                setDrafts([]);
                setPublications([]);
                setError(employerJobError(caught, "Unable to load employer jobs."));
            }
        } finally {
            request.release();
            if (request.isCurrent()) setLoading(false);
        }
    }, [begin, clear, selectedId]);

    useEffect(() => { void loadOrganizations(); }, [loadOrganizations]);
    useEffect(() => { void loadWorkspace(); return clear; }, [clear, loadWorkspace]);

    const runPrivileged = async (operation: PendingOperation) => {
        setError("");
        try { await operation.execute(); }
        catch (caught) {
            if (isRecentMfaRequired(caught)) { setPendingOperation(operation); return; }
            if (isAuthorizationLoss(caught)) {
                clear();
                setDrafts([]);
                setPublications([]);
            }
            setError(employerJobError(caught, `Unable to ${operation.label}.`));
        }
    };

    const saveDraft = () => {
        if (!selectedId || !editor) return;
        const signature = editor.draft
            ? `revise:${editor.draft.public_id}:${editor.draft.version}:${JSON.stringify(editor.content)}`
            : `create:${JSON.stringify(editor.content)}`;
        const payload = { ...editor.content };
        const operation: PendingOperation = {
            label: editor.draft ? "save the job revision" : "create the job draft",
            execute: async () => {
                const request = begin();
                try {
                    if (editor.draft) await reviseEmployerDraft(selectedId, editor.draft.public_id, payload, editor.draft.version, commandKey(signature), request.signal);
                    else await createEmployerDraft(selectedId, payload, commandKey(signature), request.signal);
                    if (!request.isCurrent()) return;
                    finishCommand(signature);
                    setEditor(null);
                    const successNotice = editor.draft
                        ? "Immutable job revision added."
                        : "Job draft created. It is not publicly visible.";
                    await loadWorkspace({ successNotice });
                } finally { request.release(); }
            },
        };
        void runPrivileged(operation);
    };

    const mutatePublication = (draft: EmployerJobDraft, publication: EmployerJobPublication | undefined, action: "publish" | "update" | "close" | "reactivate") => {
        if (!selectedId) return;
        const stateVersion = publication?.state_version ?? 0;
        const signature = `${action}:${draft.public_id}:${draft.version}:${stateVersion}`;
        const operation: PendingOperation = {
            label: `${action} this job`,
            execute: async () => {
                const request = begin();
                try {
                    if (action === "publish") await publishEmployerDraft(selectedId, draft.public_id, draft.version, commandKey(signature), request.signal);
                    else if (action === "update" && publication) await updateEmployerPublication(selectedId, publication, draft.version, commandKey(signature), request.signal);
                    else if (publication && (action === "close" || action === "reactivate")) await transitionEmployerPublication(selectedId, publication, action, draft.version, commandKey(signature), request.signal);
                    if (!request.isCurrent()) return;
                    finishCommand(signature);
                    setNotice(`Job ${action} completed after server authorization.`);
                    await loadWorkspace();
                } finally { request.release(); }
            },
        };
        void runPrivileged(operation);
    };

    const showRevisions = async (draft: EmployerJobDraft) => {
        if (!selectedId) return;
        const request = begin();
        try {
            const items = await listEmployerDraftRevisions(selectedId, draft.public_id, request.signal);
            if (request.isCurrent()) setRevisions(items);
        } catch (caught) {
            if (request.isCurrent()) setError(employerJobError(caught, "Unable to load immutable revisions."));
        } finally { request.release(); }
    };

    const canManage = selected && selected.role !== "VIEWER";
    const eligible = selected?.lifecycle_status === "ACTIVE" && selected.verification_status === "VERIFIED";

    return (
        <Container maxWidth="lg" sx={{ py: 4 }}>
            <Stack spacing={3}>
                <div>
                    <Typography variant="h4" fontWeight={700}>Employer jobs</Typography>
                    <Typography color="text.secondary">Drafts are tenant-private. Publication always requires current backend eligibility and authorization.</Typography>
                </div>
                {error && <Alert severity="error" role="alert">{error}</Alert>}
                {notice && <Alert severity="success" role="status">{notice}</Alert>}
                <FormControl fullWidth sx={{ maxWidth: 520 }}>
                    <InputLabel id="job-organization-label">Organization</InputLabel>
                    <Select labelId="job-organization-label" label="Organization" value={selectedId} onChange={(event) => setSelectedId(event.target.value)}>
                        {organizations.map((organization) => <MenuItem key={organization.public_id} value={organization.public_id}>{organization.display_name} — {organization.role}</MenuItem>)}
                    </Select>
                </FormControl>
                {selected && !eligible && <Alert severity="warning">Publication and reactivation are unavailable because this organization is not currently active and verified. Eligibility restoration never republishes automatically.</Alert>}
                {canManage && <Button variant="contained" onClick={() => void openCreateEditor()} sx={{ alignSelf: "flex-start" }}>Create private draft</Button>}
                {loading && <LoadingState label="Loading employer job workspace" />}
                {!loading && drafts.length === 0 && <EmptyState title="No employer job drafts" description="Create a tenant-private draft. It will remain hidden until explicitly published by an eligible employer." />}
                {drafts.map((draft) => {
                    const publication = publications.find((item) => item.draft_public_id === draft.public_id);
                    return (
                        <Card key={draft.public_id} component="section" aria-label={`${draft.title} job draft`} variant="outlined">
                            <CardContent>
                                <Stack spacing={1}>
                                    <Stack direction={{ xs: "column", sm: "row" }} spacing={1} alignItems={{ sm: "center" }}>
                                        <Typography variant="h6">{draft.title}</Typography>
                                        <Chip label={`Draft version ${draft.version}`} />
                                        <Chip label={publication ? `Publication: ${publication.state}` : "Private draft"} color={publication?.state === "PUBLISHED" ? "success" : "default"} />
                                    </Stack>
                                    <Typography>{draft.location}{draft.employment_type ? ` · ${draft.employment_type}` : ""}</Typography>
                                    <Typography color="text.secondary">{draft.description}</Typography>
                                </Stack>
                            </CardContent>
                            <CardActions sx={{ flexWrap: "wrap" }}>
                                <Button onClick={() => void showRevisions(draft)}>Revision history</Button>
                                {canManage && <Button onClick={() => { setCustomSkillsText(draft.custom_skills.join(", ")); setSuggestedRequiredLabels([]); setSuggestedPreferredLabels([]); setEditor({ draft, content: { title: draft.title, location: draft.location, description: draft.description, department: draft.department, employment_type: draft.employment_type, application_url: draft.application_url, catalog_occupation_key: draft.catalog_occupation_key, catalog_source_key: draft.catalog_source_key, catalog_source_version: draft.catalog_source_version, required_skill_keys: draft.required_skill_keys, preferred_skill_keys: draft.preferred_skill_keys, custom_skills: draft.custom_skills } }); }}>Add revision</Button>}
                                {canManage && !publication && <Button variant="contained" disabled={!eligible} onClick={() => mutatePublication(draft, undefined, "publish")}>Publish</Button>}
                                {canManage && publication?.state === "PUBLISHED" && draft.version > publication.draft_version && <Button onClick={() => mutatePublication(draft, publication, "update")}>Publish latest revision</Button>}
                                {canManage && publication?.state === "PUBLISHED" && <Button color="warning" onClick={() => mutatePublication(draft, publication, "close")}>Close publication</Button>}
                                {canManage && publication?.state === "CLOSED" && <Button variant="contained" disabled={!eligible} onClick={() => mutatePublication(draft, publication, "reactivate")}>Explicitly reactivate</Button>}
                            </CardActions>
                        </Card>
                    );
                })}
            </Stack>

            <Dialog open={Boolean(editor)} onClose={() => setEditor(null)} fullWidth maxWidth="md" aria-labelledby="job-editor-title">
                <DialogTitle id="job-editor-title">{editor?.draft ? "Add immutable job revision" : "Create private job draft"}</DialogTitle>
                <DialogContent><Stack spacing={2} sx={{ pt: 1 }}>
                    {!editor?.draft && <FormControl fullWidth>
                        <InputLabel id="catalog-role-label">Catalog role (optional)</InputLabel>
                        <Select labelId="catalog-role-label" label="Catalog role (optional)" value={editor?.content.catalog_occupation_key ?? ""} onChange={(event) => void applyCatalogRole(event.target.value)} disabled={catalogLoading}>
                            <MenuItem value="">No catalog role</MenuItem>
                            {catalogOccupations.map((occupation) => <MenuItem key={occupation.occupation_key} value={occupation.occupation_key}>{occupation.label} · {occupation.source_key} {occupation.source_version}</MenuItem>)}
                        </Select>
                    </FormControl>}
                    {catalogError && <Alert severity="warning" role="status">{catalogError}</Alert>}
                    {editor?.content.catalog_occupation_key && <Typography variant="body2" color="text.secondary">Suggested required skills: {(suggestedRequiredLabels.length ? suggestedRequiredLabels : editor.content.required_skill_keys).join(", ") || "none"}. Suggested preferred skills: {(suggestedPreferredLabels.length ? suggestedPreferredLabels : editor.content.preferred_skill_keys).join(", ") || "none"}.</Typography>}
                    <TextField label="Custom skills (comma-separated)" value={customSkillsText} inputProps={{ maxLength: 2000 }} onChange={(event) => { const value = event.target.value; setCustomSkillsText(value); setEditor((current) => current && ({ ...current, content: { ...current.content, custom_skills: value.split(",").map((item) => item.trim()).filter(Boolean) } })); }} />
                    <TextField required label="Job title" value={editor?.content.title ?? ""} onChange={(event) => setEditor((current) => current && ({ ...current, content: { ...current.content, title: event.target.value } }))} />
                    <TextField required label="Location" value={editor?.content.location ?? ""} onChange={(event) => setEditor((current) => current && ({ ...current, content: { ...current.content, location: event.target.value } }))} />
                    <TextField required multiline minRows={6} label="Description" value={editor?.content.description ?? ""} onChange={(event) => setEditor((current) => current && ({ ...current, content: { ...current.content, description: event.target.value } }))} />
                    <TextField label="Department" value={editor?.content.department ?? ""} onChange={(event) => setEditor((current) => current && ({ ...current, content: { ...current.content, department: event.target.value || null } }))} />
                    <TextField label="Employment type" value={editor?.content.employment_type ?? ""} onChange={(event) => setEditor((current) => current && ({ ...current, content: { ...current.content, employment_type: event.target.value || null } }))} />
                    <TextField label="HTTPS application URL" value={editor?.content.application_url ?? ""} onChange={(event) => setEditor((current) => current && ({ ...current, content: { ...current.content, application_url: event.target.value || null } }))} />
                    <Alert severity="info">Saving creates immutable evidence. Existing revisions are never overwritten.</Alert>
                </Stack></DialogContent>
                <DialogActions><Button onClick={() => setEditor(null)}>Cancel</Button><Button variant="contained" disabled={!editor?.content.title.trim() || !editor.content.location.trim() || !editor.content.description.trim()} onClick={saveDraft}>Save revision</Button></DialogActions>
            </Dialog>

            <Dialog open={revisions !== null} onClose={() => setRevisions(null)} fullWidth maxWidth="md" aria-labelledby="revision-history-title">
                <DialogTitle id="revision-history-title">Immutable revision history</DialogTitle>
                <DialogContent><Stack spacing={2}>{revisions?.map((revision) => <Card key={revision.version} variant="outlined"><CardContent><Typography variant="h6">Version {revision.version}: {revision.title}</Typography><Typography color="text.secondary">{new Date(revision.created_at).toLocaleString()} · content digest {revision.content_hash.slice(0, 12)}…</Typography></CardContent></Card>)}</Stack></DialogContent>
                <DialogActions><Button onClick={() => setRevisions(null)}>Close</Button></DialogActions>
            </Dialog>

            <MfaStepUpDialog open={Boolean(pendingOperation)} operationLabel={pendingOperation?.label ?? "change an employer job"} onCancel={() => setPendingOperation(null)} onVerified={async () => { const operation = pendingOperation; setPendingOperation(null); if (operation) await runPrivileged(operation); }} />
        </Container>
    );
}
