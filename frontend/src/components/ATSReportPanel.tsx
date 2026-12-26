import { Accordion, AccordionDetails, AccordionSummary, Alert, Box, Button, Chip, Divider, LinearProgress, List, ListItem, ListItemIcon, ListItemText, Stack, Typography } from "@mui/material";
import ExpandMoreIcon from "@mui/icons-material/ExpandMore";
import CheckCircleOutlineIcon from "@mui/icons-material/CheckCircleOutline";
import RadioButtonUncheckedIcon from "@mui/icons-material/RadioButtonUnchecked";
import type { ATSReport } from "../types/resume";
import { downloadATSReport } from "../api/resumeApi";

function buildFixChecklist(report: ATSReport): Array<{ label: string; done: boolean; priority: "high" | "medium" }> {
    const checks: Array<{ label: string; done: boolean; priority: "high" | "medium" }> = [];
    const c = report.components;
    const s = report.sections;
    const contacts = report.contact_information;

    if (!contacts.email) checks.push({ label: "Add your email address to the contact section", done: false, priority: "high" });
    if (!contacts.phone) checks.push({ label: "Add your phone number to the contact section", done: false, priority: "high" });
    if (!contacts.linkedin) checks.push({ label: "Add your LinkedIn profile URL", done: false, priority: "medium" });
    if (!contacts.github) checks.push({ label: "Add your GitHub profile URL", done: false, priority: "medium" });
    if (!s.summary) checks.push({ label: "Add a Summary / Objective section aligned to your target role", done: false, priority: "high" });
    if (!s.experience) checks.push({ label: "Add a Work Experience section", done: false, priority: "high" });
    if (!s.education) checks.push({ label: "Add an Education section", done: false, priority: "high" });
    if (!s.projects) checks.push({ label: "Add a Projects section with technology, contribution, and outcome", done: false, priority: "high" });
    if (!s.skills) checks.push({ label: "Add a Skills / Technical Skills section", done: false, priority: "high" });
    if (!s.certifications) checks.push({ label: "Add a Certifications section if you have any", done: false, priority: "medium" });
    if (c.experience?.score < 70) checks.push({ label: "Quantify experience bullets with numbers, percentages, or scale (e.g. 'reduced load time by 40%')", done: false, priority: "high" });
    if (c.formatting?.score < 80) checks.push({ label: "Use consistent bullet points and keep lines under 180 characters for ATS compatibility", done: false, priority: "medium" });
    if (report.keywords.missing.length > 0) checks.push({ label: `Add missing keywords to your resume: ${report.keywords.missing.slice(0, 5).join(", ")}${report.keywords.missing.length > 5 ? ` +${report.keywords.missing.length - 5} more` : ""}`, done: false, priority: "high" });
    if (c.projects?.score < 60) checks.push({ label: "Improve project descriptions — add measurable outcomes and technologies used", done: false, priority: "medium" });

    // Mark already-done items
    if (contacts.email) checks.push({ label: "Email address present ✓", done: true, priority: "medium" });
    if (contacts.phone) checks.push({ label: "Phone number present ✓", done: true, priority: "medium" });
    if (s.summary) checks.push({ label: "Summary section detected ✓", done: true, priority: "medium" });
    if (s.experience) checks.push({ label: "Experience section detected ✓", done: true, priority: "medium" });
    if (s.skills) checks.push({ label: "Skills section detected ✓", done: true, priority: "medium" });

    return checks.sort((a, b) => {
        if (a.done !== b.done) return a.done ? 1 : -1;
        if (a.priority !== b.priority) return a.priority === "high" ? -1 : 1;
        return 0;
    });
}

export default function ATSReportPanel({ report, resumeId }: { report: ATSReport; resumeId?: number }) {
    const download = (type: string) => { if (resumeId) void downloadATSReport(resumeId, type); };
    const checklist = buildFixChecklist(report);
    const pending = checklist.filter(item => !item.done);
    const done = checklist.filter(item => item.done);

    return (
        <Stack spacing={2} sx={{ mt: 3 }}>
            <Stack direction={{ xs: "column", sm: "row" }} spacing={2} sx={{ alignItems: { sm: "center" } }}>
                <Box sx={{ flex: 1 }}>
                    <Typography variant="h5">ATS Resume Report</Typography>
                    <Typography color="text.secondary">Evidence-based analysis of your uploaded resume and active target.</Typography>
                </Box>
                <Typography variant="h2" color={report.overall_score >= 70 ? "success.main" : "warning.main"}>{report.overall_score}</Typography>
            </Stack>

            <Stack direction="row" spacing={1} flexWrap="wrap">
                {Object.entries(report.components).map(([key, item]) => (
                    <Box key={key} sx={{ minWidth: 180, flex: "1 1 22%" }}>
                        <Typography variant="body2">{key.replaceAll("_", " ")}</Typography>
                        <LinearProgress variant="determinate" value={item.score} color={item.score >= 70 ? "success" : "warning"} sx={{ my: .5 }} />
                        <Typography variant="caption" color="text.secondary">{item.explanation}</Typography>
                    </Box>
                ))}
            </Stack>

            {/* Fix Checklist — Priority 1 */}
            <Box sx={{ border: "1px solid", borderColor: "divider", borderRadius: 2, p: 2 }}>
                <Stack direction="row" spacing={1} alignItems="center" sx={{ mb: 1 }}>
                    <Typography variant="h6" sx={{ flex: 1 }}>Fix Your Resume</Typography>
                    <Chip label={`${pending.length} actions`} color={pending.length === 0 ? "success" : "warning"} size="small" />
                </Stack>
                <Typography variant="body2" color="text.secondary" sx={{ mb: 1.5 }}>
                    Complete these in order to improve your ATS score and unlock more job recommendations.
                </Typography>
                {pending.length === 0 && (
                    <Alert severity="success" sx={{ mb: 1 }}>All checklist items are complete. Your resume looks great!</Alert>
                )}
                <List dense disablePadding>
                    {pending.map((item, i) => (
                        <ListItem key={i} disableGutters sx={{ py: 0.25 }}>
                            <ListItemIcon sx={{ minWidth: 32 }}>
                                <RadioButtonUncheckedIcon fontSize="small" color={item.priority === "high" ? "error" : "warning"} />
                            </ListItemIcon>
                            <ListItemText
                                primary={item.label}
                                primaryTypographyProps={{ variant: "body2", fontWeight: item.priority === "high" ? 600 : 400 }}
                            />
                            {item.priority === "high" && <Chip label="High" size="small" color="error" sx={{ ml: 1 }} />}
                        </ListItem>
                    ))}
                    {done.length > 0 && (
                        <>
                            <Divider sx={{ my: 1 }} />
                            {done.map((item, i) => (
                                <ListItem key={`done-${i}`} disableGutters sx={{ py: 0.25, opacity: 0.6 }}>
                                    <ListItemIcon sx={{ minWidth: 32 }}>
                                        <CheckCircleOutlineIcon fontSize="small" color="success" />
                                    </ListItemIcon>
                                    <ListItemText primary={item.label} primaryTypographyProps={{ variant: "body2" }} />
                                </ListItem>
                            ))}
                        </>
                    )}
                </List>
            </Box>

            <Stack direction="row" spacing={1} flexWrap="wrap">
                <Button variant="outlined" onClick={() => download("ats")}>Download ATS Report</Button>
                <Button variant="outlined" onClick={() => download("skill-gap")}>Skill Gap PDF</Button>
                <Button variant="outlined" onClick={() => download("preparation")}>Preparation PDF</Button>
            </Stack>

            <Accordion defaultExpanded>
                <AccordionSummary expandIcon={<ExpandMoreIcon />}>Keyword Analysis · {report.keywords.match_percentage}% match</AccordionSummary>
                <AccordionDetails>
                    <Typography>Matched</Typography>
                    <Stack direction="row" flexWrap="wrap" spacing={1} sx={{ mb: 2 }}>{report.keywords.matched.map(item => <Chip key={item} label={item} color="success" size="small" />)}</Stack>
                    <Typography>Missing and recommended</Typography>
                    <Stack direction="row" flexWrap="wrap" spacing={1}>{report.keywords.missing.map(item => <Chip key={item} label={item} color="warning" size="small" />)}</Stack>
                </AccordionDetails>
            </Accordion>

            <Accordion>
                <AccordionSummary expandIcon={<ExpandMoreIcon />}>Skill Gap · {report.skill_gap.estimated_learning_days} estimated days</AccordionSummary>
                <AccordionDetails>
                    <Typography>Strong skills: {report.skill_gap.strong.length ? report.skill_gap.strong.join(", ") : "Not Available"}</Typography>
                    <Typography>Priority skills: {report.skill_gap.priority.length ? report.skill_gap.priority.join(", ") : "Not Available"}</Typography>
                </AccordionDetails>
            </Accordion>

            <Accordion>
                <AccordionSummary expandIcon={<ExpandMoreIcon />}>Resume Sections</AccordionSummary>
                <AccordionDetails>
                    <Stack spacing={1}>{Object.entries(report.sections).map(([section, present]) => <Typography key={section} color={present ? "success.main" : "warning.main"}>{section}: {present ? "Detected" : "Missing"}</Typography>)}</Stack>
                </AccordionDetails>
            </Accordion>

            {report.projects.length ? (
                <Accordion>
                    <AccordionSummary expandIcon={<ExpandMoreIcon />}>Project Analysis</AccordionSummary>
                    <AccordionDetails>
                        <Stack spacing={1}>{report.projects.map(project => <Box key={project.title}><Typography fontWeight={700}>{project.title}</Typography><Typography variant="body2">{project.relevance} · {project.improvement}</Typography><Divider sx={{ mt: 1 }} /></Box>)}</Stack>
                    </AccordionDetails>
                </Accordion>
            ) : (
                <Alert severity="info">Project analysis: no project section was detected.</Alert>
            )}
        </Stack>
    );
}
