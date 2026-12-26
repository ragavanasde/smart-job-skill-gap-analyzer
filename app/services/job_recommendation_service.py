from sqlalchemy.orm import Session

from app.models.job import Job, JobStatus
from app.services.job_match_service import JobMatchService
from app.services.job_visibility_service import candidate_visible_jobs


def _ats_tier(ats_score: int) -> tuple[str, int, int]:
    """Return (tier_label, min_match_threshold, top_n) based on ATS score."""
    if ats_score >= 75:
        return "Strong", 25, 8
    if ats_score >= 50:
        return "Good", 30, 6
    if ats_score >= 30:
        return "Fair", 35, 5
    return "Needs Improvement", 40, 3


class JobRecommendationService:
    """Job recommendation service.

    The caller owns the database session and its lifecycle.  This service
    never opens or closes a session; it uses only the session passed in.
    """

    def __init__(self) -> None:
        self.matcher = JobMatchService()

    def recommend_jobs(
        self,
        db: Session,
        resume_skills: list,
        ats_score: int = 0,
    ) -> list:
        tier_label, min_match, top_n = _ats_tier(ats_score)

        jobs = (
            candidate_visible_jobs(db.query(Job))
            .filter(Job.status == JobStatus.ACTIVE)
            .all()
        )

        recommendations = []
        for job in jobs:
            result = self.matcher.match_job(resume_skills, job)
            total_skills = (
                len(result["matched_skills"]) + len(result["missing_skills"])
            )
            if total_skills < 3:
                continue
            if result["match_percentage"] < min_match:
                continue
            result["ats_tier"] = tier_label
            recommendations.append(result)

        recommendations.sort(key=lambda x: x["match_percentage"], reverse=True)
        return recommendations[:top_n]
