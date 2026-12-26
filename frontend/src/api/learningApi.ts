import api from "./api";
import { safeExternalUrl } from "../utils/externalUrl";

export type LearningProgressItem = {
    skill_key: string;
    item_type: "topic" | "project" | "mission";
    item_key: string;
    status: "not_started" | "in_progress" | "completed";
    xp_earned: number;
};

export type LearningProgress = {
    roadmap_id: string;
    items: LearningProgressItem[];
    total_xp: number;
    current_level: { level: number; title: string; xp: number };
    next_level: { level: number; title: string; xp: number } | null;
    gamification: GamificationDashboard;
};

export type GamificationDashboard = {
    total_xp: number;
    current_level: { level: number; title: string; xp: number };
    next_level: { level: number; title: string; xp: number } | null;
    level_progress: number;
    current_streak: number;
    longest_streak: number;
    daily_goal: { target: number; progress: number; completed: boolean };
    weekly_goal: { target: number; progress: number; completed: boolean };
    badges: { key: string; name: string; description: string; unlocked_at: string }[];
    achievements: { key: string; name: string; description: string; unlocked_at: string }[];
};

export const syncLearningProgress = async (roadmap_id: string, roadmap: unknown[]) => {
    const response = await api.post<LearningProgress>("/learning/progress/sync", { roadmap_id, roadmap });
    return response.data;
};

export const getLearningProgress = async (roadmap_id: string) => {
    const response = await api.get<LearningProgress>(`/learning/progress/${roadmap_id}`);
    return response.data;
};

export const updateLearningProgress = async (
    roadmap_id: string,
    item: Omit<LearningProgressItem, "xp_earned">,
) => {
    const response = await api.patch<LearningProgress>(`/learning/progress/${roadmap_id}`, item);
    return response.data;
};

export type LearningResource = { id: number; title: string; description: string; category: string; topic: string; skill: string; resource_type: string; url: string | null; source: string };
export const getLearningResources = async (skill?: string) => {
    const { data } = await api.get<LearningResource[]>("/learning/resources", { params: skill ? { skill } : undefined });
    return data.map((resource) => ({ ...resource, url: safeExternalUrl(resource.url) }));
};

export type LearningRecommendationItem = {
    resource_id: number;
    title: string;
    resource_kind: string;
    provider: string;
    skill: string;
    skill_key: string;
    learning_cost: "FREE" | "PAID" | "UNKNOWN";
    certificate_cost: "FREE" | "PAID" | "UNKNOWN";
    difficulty: "BEGINNER" | "INTERMEDIATE" | "ADVANCED" | "UNKNOWN";
    estimated_hours: number | null;
    safe_url: string | null;
    credential_outcome: string | null;
    rank_explanation: {
        skill_match: string;
        target_relevance: string;
        learning_access: string;
        difficulty: string;
    };
};

export type LearningRecommendationGroup = {
    skill: string;
    skill_key: string;
    priority: string;
    reason: string;
    items: LearningRecommendationItem[];
};

export type LearningRecommendations = {
    target: {
        target_id: number;
        company: string;
        role: string;
        source_type: string;
        roadmap_id: string | null;
    } | null;
    groups: LearningRecommendationGroup[];
    next_cursor: string | null;
    reason: string | null;
};

export async function getLearningRecommendations(options: {
    limit?: number;
    skillLimit?: number;
    cursor?: string | null;
    signal?: AbortSignal;
} = {}) {
    const response = await api.get<LearningRecommendations>("/learning/recommendations", {
        params: {
            limit: options.limit ?? 5,
            skill_limit: options.skillLimit ?? 20,
            ...(options.cursor ? { cursor: options.cursor } : {}),
        },
        signal: options.signal,
    });
    return response.data;
}
