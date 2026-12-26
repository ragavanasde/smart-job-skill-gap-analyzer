import { useEffect, useMemo, useState } from "react";
import {
  Alert,
  Box,
  Button,
  Card,
  CardContent,
  Chip,
  Container,
  FormControl,
  InputLabel,
  MenuItem,
  Paper,
  Select,
  Stack,
  Tab,
  Tabs,
  TextField,
  Typography,
} from "@mui/material";

import {
  getAssessmentHistory,
  getAssessments,
  getCodingHistory,
  getRecommendedCoding,
  startAssessment,
  submitAssessment,
  type Assessment,
  type AssessmentAttempt,
  type AssessmentHistoryItem,
  type AssessmentResult,
  type CodingHistoryItem,
  type CodingRecommendation,
} from "../api/mockInterviewApi";
import { EmptyState, ErrorState, LoadingState } from "../components/PageState";

const difficultyOptions = ["easy", "medium", "hard"];

export default function CodingPractice() {
  const [tab, setTab] = useState(0);
  const [assessments, setAssessments] = useState<Assessment[]>([]);
  const [attempt, setAttempt] = useState<AssessmentAttempt | null>(null);
  const [questionIndex, setQuestionIndex] = useState(0);
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [result, setResult] = useState<AssessmentResult | null>(null);
  const [assessmentHistory, setAssessmentHistory] = useState<AssessmentHistoryItem[]>([]);
  const [legacyHistory, setLegacyHistory] = useState<CodingHistoryItem[]>([]);
  const [recommendations, setRecommendations] = useState<CodingRecommendation[]>([]);
  const [difficulty, setDifficulty] = useState("");
  const [topic, setTopic] = useState("");
  const [skill, setSkill] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [loadingRecommendations, setLoadingRecommendations] = useState(true);
  const [submitting, setSubmitting] = useState(false);

  const loadCatalogAndHistory = async () => {
    setLoading(true);
    setError("");
    const [assessmentResult, historyResult, legacyResult] = await Promise.allSettled([
      getAssessments(),
      getAssessmentHistory(),
      getCodingHistory(),
    ]);
    if (assessmentResult.status === "fulfilled") setAssessments(assessmentResult.value);
    if (historyResult.status === "fulfilled") setAssessmentHistory(historyResult.value);
    if (legacyResult.status === "fulfilled") setLegacyHistory(legacyResult.value.filter((item) => item.submitted_at));
    if (assessmentResult.status === "rejected" || historyResult.status === "rejected" || legacyResult.status === "rejected") {
      setError("Some assessment content or history could not be loaded.");
    }
    setLoading(false);
  };

  useEffect(() => { void loadCatalogAndHistory(); }, []);

  useEffect(() => {
    let active = true;
    setLoadingRecommendations(true);
    void getRecommendedCoding({
      difficulty: difficulty || undefined,
      topic: topic || undefined,
      skill: skill || undefined,
      experience_level: "fresher",
    })
      .then((response) => { if (active) setRecommendations(response.questions); })
      .catch(() => { if (active) setError("Unable to load target-aware recommendations."); })
      .finally(() => { if (active) setLoadingRecommendations(false); });
    return () => { active = false; };
  }, [difficulty, skill, topic]);

  const openAssessment = async (id: number) => {
    setError("");
    try {
      const next = await startAssessment(id);
      if (!next.questions.length) {
        setError("This assessment has no verified questions available.");
        return;
      }
      setAttempt(next);
      setQuestionIndex(0);
      setAnswers({});
      setResult(null);
      setTab(0);
    } catch {
      setError("Unable to start this assessment. Try another verified assessment.");
    }
  };

  const current = attempt?.questions[questionIndex];
  const answeredCount = useMemo(
    () => attempt?.questions.filter((question) => answers[String(question.id)]?.trim()).length ?? 0,
    [answers, attempt],
  );
  const allAnswered = Boolean(attempt?.questions.length && answeredCount === attempt.questions.length);

  const submit = async () => {
    if (!attempt || !allAnswered || submitting || result) return;
    setSubmitting(true);
    setError("");
    try {
      setResult(await submitAssessment(attempt.id, answers));
      setAssessmentHistory(await getAssessmentHistory());
    } catch {
      setError("The assessment could not be submitted. Your written answers remain on this page so you can retry.");
    } finally {
      setSubmitting(false);
    }
  };

  if (loading && !assessments.length && !attempt) return <LoadingState label="Loading coding assessments and history" />;

  return (
    <Container maxWidth="lg" sx={{ py: 3 }}>
      <Stack spacing={3}>
        <Box>
          <Typography variant="h4" fontWeight={700}>Coding Assessments</Typography>
          <Typography color="text.secondary">Review curated problems and submit written solutions for deterministic rubric scoring. Code is never executed here.</Typography>
        </Box>

        {error && <ErrorState message={error} onRetry={!attempt ? () => void loadCatalogAndHistory() : undefined} />}

        <Tabs value={tab} onChange={(_, value) => setTab(value)} aria-label="Coding assessment views" variant="scrollable" allowScrollButtonsMobile>
          <Tab label="Assessments" id="coding-tab-assessments" aria-controls="coding-panel-assessments" />
          <Tab label="History" id="coding-tab-history" aria-controls="coding-panel-history" />
        </Tabs>

        {tab === 0 && !attempt && (
          <Box id="coding-panel-assessments" role="tabpanel" aria-labelledby="coding-tab-assessments">
            <Stack spacing={3}>
              <Paper variant="outlined" sx={{ p: { xs: 2, sm: 3 } }}>
                <Typography variant="h6">Recommended for your target and skill gap</Typography>
                <Stack direction={{ xs: "column", sm: "row" }} spacing={1.5} sx={{ my: 2 }}>
                  <FormControl size="small" sx={{ minWidth: 150 }}>
                    <InputLabel id="assessment-difficulty-label">Difficulty</InputLabel>
                    <Select labelId="assessment-difficulty-label" label="Difficulty" value={difficulty} onChange={(event) => setDifficulty(event.target.value)}>
                      <MenuItem value="">All difficulties</MenuItem>
                      {difficultyOptions.map((item) => <MenuItem key={item} value={item}>{item[0].toUpperCase() + item.slice(1)}</MenuItem>)}
                    </Select>
                  </FormControl>
                  <TextField size="small" label="Topic" value={topic} onChange={(event) => setTopic(event.target.value)} />
                  <TextField size="small" label="Skill" value={skill} onChange={(event) => setSkill(event.target.value)} />
                </Stack>
                {loadingRecommendations ? <LoadingState label="Loading target-aware recommendations" /> : recommendations.length ? (
                  <Stack spacing={1.5}>
                    {recommendations.slice(0, 6).map((item) => (
                      <Card key={item.id} variant="outlined"><CardContent>
                        <Typography fontWeight={700}>{item.title}</Typography>
                        <Stack direction="row" useFlexGap flexWrap="wrap" gap={1} sx={{ my: 1 }}>
                          <Chip size="small" label={item.category} /><Chip size="small" label={item.difficulty} variant="outlined" />
                          {item.skills.map((itemSkill) => <Chip key={itemSkill} size="small" label={itemSkill} variant="outlined" />)}
                        </Stack>
                        <Typography variant="body2" color="text.secondary">Why recommended: {item.recommendation_reason}</Typography>
                      </CardContent></Card>
                    ))}
                  </Stack>
                ) : <Typography color="text.secondary">No recommendations match these filters. Choose an active target or broaden the filters.</Typography>}
              </Paper>

              <Paper variant="outlined" sx={{ p: { xs: 2, sm: 3 } }}>
                <Typography variant="h6" gutterBottom>Available assessments</Typography>
                {assessments.length ? <Stack spacing={2}>{assessments.map((item) => (
                  <Stack key={item.id} direction={{ xs: "column", sm: "row" }} spacing={1.5} sx={{ justifyContent: "space-between", alignItems: { sm: "center" } }}>
                    <Box>
                      <Typography fontWeight={700}>{item.title}</Typography>
                      <Typography variant="body2" color="text.secondary">{item.difficulty} · {item.question_count} questions · {item.time_limit_minutes} minutes · pass at {item.pass_percentage}%</Typography>
                    </Box>
                    <Button variant="contained" onClick={() => void openAssessment(item.id)}>Start assessment</Button>
                  </Stack>
                ))}</Stack> : <EmptyState title="No assessments available" description="No verified assessment currently matches the curated question catalog." />}
              </Paper>
            </Stack>
          </Box>
        )}

        {tab === 0 && attempt && current && (
          <Box id="coding-panel-assessments" role="tabpanel" aria-labelledby="coding-tab-assessments">
            <Stack spacing={2.5}>
              <Stack direction={{ xs: "column", sm: "row" }} spacing={2} sx={{ justifyContent: "space-between", alignItems: { sm: "center" } }}>
                <Box>
                  <Typography variant="h5" fontWeight={700}>{attempt.assessment.title}</Typography>
                  <Typography color="text.secondary">{attempt.target?.role || "General practice"}{attempt.target?.company ? ` at ${attempt.target.company}` : ""} · {answeredCount}/{attempt.questions.length} answered</Typography>
                </Box>
                <Button variant="outlined" onClick={() => { setAttempt(null); setResult(null); }}>Back to assessments</Button>
              </Stack>

              <Stack direction="row" useFlexGap flexWrap="wrap" gap={1} aria-label="Assessment question navigation">
                {attempt.questions.map((question, index) => (
                  <Button key={question.id} variant={index === questionIndex ? "contained" : "outlined"} aria-current={index === questionIndex ? "step" : undefined} onClick={() => setQuestionIndex(index)}>
                    Question {index + 1}{answers[String(question.id)]?.trim() ? " · answered" : ""}
                  </Button>
                ))}
              </Stack>

              <Paper variant="outlined" sx={{ p: { xs: 2, sm: 3 } }}>
                <Stack spacing={2}>
                  <Box>
                    <Typography variant="overline" color="text.secondary">Question {questionIndex + 1} of {attempt.questions.length}</Typography>
                    <Typography variant="h5">{current.title}</Typography>
                    <Stack direction="row" useFlexGap flexWrap="wrap" gap={1} sx={{ mt: 1 }}><Chip size="small" label={current.category} /><Chip size="small" label={current.topic} variant="outlined" /><Chip size="small" label={current.difficulty || attempt.assessment.difficulty} variant="outlined" /></Stack>
                  </Box>
                  <Typography sx={{ whiteSpace: "pre-wrap" }}>{current.description}</Typography>
                  <Box><Typography fontWeight={700}>Input</Typography><Typography variant="body2">{current.input_format}</Typography></Box>
                  <Box><Typography fontWeight={700}>Expected output</Typography><Typography variant="body2">{current.output_format}</Typography></Box>
                  <Box><Typography fontWeight={700}>Constraints</Typography><Typography variant="body2" sx={{ whiteSpace: "pre-wrap" }}>{current.constraints}</Typography></Box>
                  <Box>
                    <Typography fontWeight={700}>Examples</Typography>
                    <Stack spacing={1} sx={{ mt: 1 }}>{current.examples.map((example, index) => <Paper key={`${example.input}-${index}`} variant="outlined" sx={{ p: 1.5 }}><Typography component="pre" sx={{ m: 0, whiteSpace: "pre-wrap", overflowWrap: "anywhere", fontFamily: "monospace" }}>Input: {example.input}{"\n"}Output: {example.output}</Typography>{example.explanation && <Typography variant="body2" color="text.secondary" sx={{ mt: 1 }}>{example.explanation}</Typography>}</Paper>)}</Stack>
                  </Box>
                  {current.hints?.length ? <Box component="details"><Typography component="summary" fontWeight={700} sx={{ cursor: "pointer" }}>Review hints</Typography><Box component="ul">{current.hints.map((hint) => <li key={hint}>{hint}</li>)}</Box></Box> : null}
                  <TextField
                    fullWidth
                    multiline
                    minRows={8}
                    label={`Written solution for question ${questionIndex + 1}`}
                    helperText="Explain the algorithm, important data structures, edge cases and complexity. Your answer is evaluated by the stored deterministic rubric."
                    value={answers[String(current.id)] || ""}
                    onChange={(event) => setAnswers((existing) => ({ ...existing, [String(current.id)]: event.target.value }))}
                    disabled={Boolean(result)}
                    inputProps={{ maxLength: 10000 }}
                  />
                </Stack>
              </Paper>

              {result && <Alert severity={result.passed ? "success" : "warning"} role="status">
                <Typography fontWeight={700}>{result.passed ? "Assessment passed" : "Assessment complete"} · {result.percentage}%</Typography>
                <Typography>{result.score} answers met the stored rubric. Required score: {result.pass_percentage}%.</Typography>
                <Typography variant="body2">Topics to review: {result.topics.join(", ") || "Review the assigned questions and hints."}</Typography>
              </Alert>}
              <Stack direction={{ xs: "column", sm: "row" }} spacing={1.5} sx={{ justifyContent: "flex-end" }}>
                {!allAnswered && !result && <Typography color="text.secondary" sx={{ alignSelf: "center" }}>Answer every assigned question before submitting.</Typography>}
                <Button variant="contained" disabled={!allAnswered || submitting || Boolean(result)} onClick={() => void submit()}>{submitting ? "Submitting assessment…" : result ? "Assessment submitted" : "Submit for rubric scoring"}</Button>
              </Stack>
            </Stack>
          </Box>
        )}

        {tab === 1 && (
          <Box id="coding-panel-history" role="tabpanel" aria-labelledby="coding-tab-history">
            <Stack spacing={3}>
              <Paper variant="outlined" sx={{ p: { xs: 2, sm: 3 } }}>
                <Typography variant="h6">Safe-rubric assessment history</Typography>
                {assessmentHistory.length ? <Stack spacing={1.5} sx={{ mt: 2 }}>{assessmentHistory.map((item) => <Card key={item.id} variant="outlined"><CardContent><Typography fontWeight={700}>Assessment attempt {item.id}</Typography><Typography color="text.secondary">{item.status} · {item.percentage == null ? "Not scored" : `${item.percentage}%`} · {item.passed == null ? "Result pending" : item.passed ? "Passed" : "Not passed"}</Typography><Typography variant="caption">Started {new Date(item.started_at).toLocaleString()}</Typography></CardContent></Card>)}</Stack> : <Typography color="text.secondary" sx={{ mt: 1 }}>No safe-rubric assessments yet.</Typography>}
              </Paper>
              <Paper variant="outlined" sx={{ p: { xs: 2, sm: 3 } }}>
                <Typography variant="h6">Historical execution attempts</Typography>
                <Typography variant="body2" color="text.secondary">Preserved as read-only evidence. Candidate code execution is no longer available.</Typography>
                {legacyHistory.length ? <Stack spacing={1.5} sx={{ mt: 2 }}>{legacyHistory.map((item) => <Card key={item.id} variant="outlined"><CardContent><Typography fontWeight={700}>{item.question || `Historical attempt ${item.id}`}</Typography><Typography color="text.secondary">{item.language || "Language unavailable"} · {item.status} · score {item.score}</Typography><Typography variant="caption">Submitted {item.submitted_at ? new Date(item.submitted_at).toLocaleString() : "date unavailable"}</Typography></CardContent></Card>)}</Stack> : <Typography color="text.secondary" sx={{ mt: 1 }}>No historical execution attempts.</Typography>}
              </Paper>
            </Stack>
          </Box>
        )}
      </Stack>
    </Container>
  );
}
