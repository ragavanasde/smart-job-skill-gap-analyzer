import axios from "axios";

import api from "./api";

export type CatalogOccupationSummary = {
    occupation_key: string;
    label: string;
    category_key: string | null;
    source_key: string;
    source_version: string;
};

export type CatalogSkillSummary = {
    skill_key: string;
    label: string;
    skill_type: "TECHNICAL" | "SOFT" | "TRANSFERABLE" | "TOOL" | "KNOWLEDGE" | "DOMAIN" | "OTHER";
    source_key: string;
    source_version: string;
};

export type CatalogPage<T> = {
    items: T[];
    total: number;
    page: number;
    page_size: number;
};

/** Convert catalog transport failures into bounded, non-sensitive UI copy. */
export function catalogErrorMessage(error: unknown): string {
    if (axios.isCancel(error) || (axios.isAxiosError(error) && error.code === "ERR_CANCELED")) return "";
    if (!axios.isAxiosError(error)) return "The role catalog could not be loaded. Please retry.";
    const status = error.response?.status ?? 0;
    if (status === 401 || status === 403) return "Catalog access requires an authenticated candidate session.";
    if (status === 404) return "The requested catalog resource is unavailable.";
    if (status === 409) return "The catalog changed. Reload and retry your request.";
    if (status === 422) return "The catalog search was not accepted. Review the search and retry.";
    if (status >= 500 || status === 0) return "Catalog temporarily unavailable. Please retry.";
    return "The role catalog could not be loaded. Please retry.";
}

export type CatalogOccupationDetail = CatalogOccupationSummary & {
    description: string | null;
    aliases: string[];
    skills: Array<{
        skill_key: string;
        label: string;
        relation_type: "REQUIRED" | "PREFERRED" | "OPTIONAL";
        evidence_level: "DIRECT" | "DERIVED";
    }>;
};

export type CatalogSkillDetail = CatalogSkillSummary & {
    description: string | null;
    aliases: string[];
    occupations: Array<{
        occupation_key: string;
        label: string;
        relation_type: "REQUIRED" | "PREFERRED" | "OPTIONAL";
        evidence_level: "DIRECT" | "DERIVED";
    }>;
};

export const searchCatalogOccupations = ({ signal, ...params }: {
    search?: string;
    category?: string;
    page?: number;
    page_size?: number;
    signal?: AbortSignal;
} = {}) => api.get<CatalogPage<CatalogOccupationSummary>>("/catalog/occupations", { params, signal }).then(({ data }) => data);

export const getCatalogOccupation = (occupationKey: string, signal?: AbortSignal) =>
    api.get<CatalogOccupationDetail>(`/catalog/occupations/${encodeURIComponent(occupationKey)}`, { signal }).then(({ data }) => data);

export const searchCatalogSkills = ({ signal, ...params }: {
    search?: string;
    skill_type?: CatalogSkillSummary["skill_type"];
    page?: number;
    page_size?: number;
    signal?: AbortSignal;
} = {}) => api.get<CatalogPage<CatalogSkillSummary>>("/catalog/skills", { params, signal }).then(({ data }) => data);

export const getCatalogSkill = (skillKey: string, signal?: AbortSignal) =>
    api.get<CatalogSkillDetail>(`/catalog/skills/${encodeURIComponent(skillKey)}`, { signal }).then(({ data }) => data);
