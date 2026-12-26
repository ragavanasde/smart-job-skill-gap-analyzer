import {
    createContext,
    useCallback,
    useContext,
    useEffect,
    useMemo,
    useRef,
    useState,
} from "react";
import type { ReactNode } from "react";

import {
    clearActiveTarget as clearActiveTargetApi,
    generateActiveTargetRoadmap,
    getActiveTarget,
    setCustomTarget as setCustomTargetApi,
    setTargetFromJob as setTargetFromJobApi,
} from "../api/targetApi";
import { useAuth } from "./AuthContext";
import type { RoadmapResponse } from "../services/roadmapService";
import type { ActiveTarget, CustomTargetPayload } from "../types/target";
import companyIntelligenceService from "../services/companyIntelligenceService";
import { getLearningProgress, type LearningProgress } from "../api/learningApi";

/** @deprecated Prefer ActiveTarget - kept for gradual migration of SelectedJob usages. */
export interface SelectedJob {
    id: number;
    title: string;
    company: string;
    location: string;
}

const LEGACY_LEARNING_PLAN_STORAGE_KEY = "learning_plan";
const LEGACY_SELECTED_JOB_STORAGE_KEY = "selected_job";
const LEARNING_PLAN_STORAGE_PREFIX = "learning_plan:user:";

interface WorkflowContextValue {
    activeTarget: ActiveTarget | null;
    selectedJob: SelectedJob | null;
    learningPlan: RoadmapResponse | null;
    roadmapProgress: number;
    targetReady: boolean;
    selectJob: (job: SelectedJob | null) => void;
    setActiveTarget: (target: ActiveTarget | null) => void;
    setLearningPlan: (plan: RoadmapResponse | null) => void;
    setRoadmapProgress: (progress: number) => void;
    selectScrapedTarget: (jobId: number) => Promise<{ target: ActiveTarget; roadmap: RoadmapResponse }>;
    selectCustomTarget: (payload: CustomTargetPayload) => Promise<{ target: ActiveTarget; roadmap: RoadmapResponse }>;
    clearTarget: () => Promise<void>;
    refreshTarget: () => Promise<void>;
    targetIntelligence: any | null;
}

const WorkflowContext = createContext<WorkflowContextValue | undefined>(undefined);

function learningPlanStorageKey(userId: number): string {
    return `${LEARNING_PLAN_STORAGE_PREFIX}${userId}`;
}

function clearLegacyWorkflowStorage(): void {
    localStorage.removeItem(LEGACY_LEARNING_PLAN_STORAGE_KEY);
    localStorage.removeItem(LEGACY_SELECTED_JOB_STORAGE_KEY);
}

function removeStoredLearningPlan(userId: number | null): void {
    if (userId != null) localStorage.removeItem(learningPlanStorageKey(userId));
}

function readLearningPlan(userId: number): RoadmapResponse | null {
    const storageKey = learningPlanStorageKey(userId);
    try {
        const stored = localStorage.getItem(storageKey);
        const plan = stored ? JSON.parse(stored) as RoadmapResponse : null;
        if (plan && !plan.roadmap_id) {
            localStorage.removeItem(storageKey);
            return null;
        }
        return plan;
    } catch {
        localStorage.removeItem(storageKey);
        return null;
    }
}

function toSelectedJob(target: ActiveTarget | null): SelectedJob | null {
    if (!target || target.job_id == null) return null;
    return {
        id: target.job_id,
        title: target.role_title,
        company: target.company,
        location: target.location || "",
    };
}

function learningCompletion(progress: LearningProgress): number {
    const topics = progress.items.filter((item) => item.item_type === "topic");
    if (!topics.length) return 0;
    const completed = topics.filter((item) => item.status === "completed").length;
    return Math.round((completed / topics.length) * 100);
}

export function WorkflowProvider({ children }: { children: ReactNode }) {
    const { user, ready } = useAuth();
    const currentUserId = user?.id ?? null;
    const currentUserIdRef = useRef<number | null>(currentUserId);

    const previousUserIdRef = useRef<number | null>(null);
    const [workflowOwnerId, setWorkflowOwnerId] = useState<number | null>(null);
    const [activeTargetState, setActiveTargetState] = useState<ActiveTarget | null>(null);
    const [learningPlanState, setLearningPlanState] = useState<RoadmapResponse | null>(null);
    const [roadmapProgressState, setRoadmapProgressState] = useState(0);
    const [targetReadyState, setTargetReadyState] = useState(false);
    const [targetIntelligenceState, setTargetIntelligenceState] = useState<any | null>(null);

    useEffect(() => {
        currentUserIdRef.current = currentUserId;
    }, [currentUserId]);

    const resetMemoryState = useCallback(() => {
        setActiveTargetState(null);
        setLearningPlanState(null);
        setRoadmapProgressState(0);
        setTargetIntelligenceState(null);
    }, []);

    const setLearningPlan = useCallback((plan: RoadmapResponse | null) => {
        const ownerId = currentUserIdRef.current;
        setLearningPlanState(plan);
        if (ownerId == null) return;
        const storageKey = learningPlanStorageKey(ownerId);
        if (plan) localStorage.setItem(storageKey, JSON.stringify(plan));
        else localStorage.removeItem(storageKey);
    }, []);

    const setActiveTarget = useCallback((target: ActiveTarget | null) => {
        setActiveTargetState(target);
    }, []);

    const refreshTarget = useCallback(async () => {
        const requestedUserId = currentUserIdRef.current;
        if (requestedUserId == null) {
            resetMemoryState();
            setTargetReadyState(true);
            return;
        }

        setTargetReadyState(false);
        try {
            const target = await getActiveTarget();
            if (currentUserIdRef.current !== requestedUserId) return;

            setActiveTargetState(target);
            const storedPlan = readLearningPlan(requestedUserId);
            if (!target?.roadmap_id || storedPlan?.roadmap_id !== target.roadmap_id) {
                removeStoredLearningPlan(requestedUserId);
                setLearningPlanState(null);
                setRoadmapProgressState(0);
            } else {
                setLearningPlanState(storedPlan);
                try {
                    const progress = await getLearningProgress(storedPlan.roadmap_id);
                    if (currentUserIdRef.current !== requestedUserId) return;
                    setRoadmapProgressState(learningCompletion(progress));
                } catch {
                    if (currentUserIdRef.current !== requestedUserId) return;
                    setRoadmapProgressState(0);
                }
            }
        } catch {
            if (currentUserIdRef.current !== requestedUserId) return;
            setActiveTargetState(null);
            removeStoredLearningPlan(requestedUserId);
            setLearningPlanState(null);
            setRoadmapProgressState(0);
        } finally {
            if (currentUserIdRef.current === requestedUserId) setTargetReadyState(true);
        }
    }, [resetMemoryState]);

    useEffect(() => {
        if (!ready) return;

        clearLegacyWorkflowStorage();
        const previousUserId = previousUserIdRef.current;
        if (previousUserId != null && previousUserId !== currentUserId) {
            removeStoredLearningPlan(previousUserId);
        }
        previousUserIdRef.current = currentUserId;

        resetMemoryState();
        setWorkflowOwnerId(currentUserId);
        if (currentUserId == null) {
            setTargetReadyState(true);
            return;
        }
        void refreshTarget();
    }, [ready, currentUserId, refreshTarget, resetMemoryState]);

    const hasCurrentOwner = currentUserId != null && workflowOwnerId === currentUserId;
    const activeTarget = hasCurrentOwner ? activeTargetState : null;
    const learningPlan = hasCurrentOwner ? learningPlanState : null;
    const roadmapProgress = hasCurrentOwner ? roadmapProgressState : 0;
    const targetIntelligence = hasCurrentOwner ? targetIntelligenceState : null;
    const targetReady = ready && hasCurrentOwner && targetReadyState;

    useEffect(() => {
        if (!activeTarget) {
            setTargetIntelligenceState(null);
            return;
        }
        const requestedUserId = currentUserId;
        void companyIntelligenceService.activeTargetIntelligence()
            .then((result) => {
                if (currentUserIdRef.current === requestedUserId) setTargetIntelligenceState(result);
            })
            .catch(() => {
                if (currentUserIdRef.current === requestedUserId) setTargetIntelligenceState(null);
            });
    }, [activeTarget?.id, currentUserId]);

    const selectScrapedTarget = useCallback(async (jobId: number) => {
        const requestedUserId = currentUserIdRef.current;
        const target = await setTargetFromJobApi(jobId);
        const roadmap = await generateActiveTargetRoadmap();
        if (currentUserIdRef.current === requestedUserId) {
            setActiveTarget({ ...target, roadmap_id: roadmap.roadmap_id });
            setLearningPlan(roadmap);
            setRoadmapProgressState(0);
        }
        return { target, roadmap };
    }, [setActiveTarget, setLearningPlan]);

    const selectCustomTarget = useCallback(async (payload: CustomTargetPayload) => {
        const requestedUserId = currentUserIdRef.current;
        const target = await setCustomTargetApi(payload);
        const roadmap = await generateActiveTargetRoadmap();
        if (currentUserIdRef.current === requestedUserId) {
            setActiveTarget({ ...target, roadmap_id: roadmap.roadmap_id });
            setLearningPlan(roadmap);
            setRoadmapProgressState(0);
        }
        return { target, roadmap };
    }, [setActiveTarget, setLearningPlan]);

    const clearTarget = useCallback(async () => {
        await clearActiveTargetApi();
        setActiveTarget(null);
        setTargetIntelligenceState(null);
        setLearningPlan(null);
        setRoadmapProgressState(0);
    }, [setActiveTarget, setLearningPlan]);

    const selectJob = useCallback((job: SelectedJob | null) => {
        if (!job) {
            setActiveTarget(null);
            setLearningPlan(null);
            setRoadmapProgressState(0);
        }
        // The server-owned active target is authoritative; a client-only job
        // selection is intentionally never persisted or exposed as the target.
    }, [setActiveTarget, setLearningPlan]);

    const value = useMemo(
        () => ({
            activeTarget,
            selectedJob: toSelectedJob(activeTarget),
            learningPlan,
            roadmapProgress,
            targetReady,
            selectJob,
            setActiveTarget,
            setLearningPlan,
            setRoadmapProgress: setRoadmapProgressState,
            selectScrapedTarget,
            selectCustomTarget,
            clearTarget,
            refreshTarget,
            targetIntelligence,
        }),
        [
            activeTarget,
            learningPlan,
            roadmapProgress,
            targetReady,
            selectJob,
            setActiveTarget,
            setLearningPlan,
            selectScrapedTarget,
            selectCustomTarget,
            clearTarget,
            refreshTarget,
            targetIntelligence,
        ],
    );

    return (
        <WorkflowContext.Provider value={value}>
            {children}
        </WorkflowContext.Provider>
    );
}

export function useWorkflow() {
    const context = useContext(WorkflowContext);
    if (!context) throw new Error("useWorkflow must be used within WorkflowProvider");
    return context;
}
