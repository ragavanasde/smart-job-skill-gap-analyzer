"""Create or safely adopt the active non-identity schema baseline."""

from __future__ import annotations

import re
from collections.abc import Iterable

from sqlalchemy import Connection, inspect, text

from app.db.migrations import MIGRATION_OWNED_TABLES
from app.db.migrations.runner_types import MigrationSafetyError


VERSION = "20261128_01_active_schema_baseline"
DESCRIPTION = "Create or adopt the migration-managed active schema baseline"

_STATE_TABLE = "active_schema_baseline_state"

_CREATE_TYPES = (
    """
    DO $$ BEGIN
        CREATE TYPE role AS ENUM ('ADMIN', 'USER');
    EXCEPTION WHEN duplicate_object THEN NULL;
    END $$
    """,
    """
    DO $$ BEGIN
        CREATE TYPE target_source_type AS ENUM ('SCRAPED', 'CUSTOM');
    EXCEPTION WHEN duplicate_object THEN NULL;
    END $$
    """,
)

# This is an immutable snapshot of the active pre-identity schema.  The users
# security_version column and resume object metadata are intentionally omitted:
# the existing immutable identity and resume migrations add them next.
_CREATE_TABLES = (
    """
    CREATE TABLE coding_assessments (
        id SERIAL NOT NULL, title VARCHAR(150) NOT NULL,
        difficulty VARCHAR(20) NOT NULL, time_limit_minutes INTEGER NOT NULL,
        question_count INTEGER NOT NULL, pass_percentage INTEGER NOT NULL,
        topics JSON NOT NULL, PRIMARY KEY (id)
    )
    """,
    """
    CREATE TABLE coding_questions (
        id SERIAL NOT NULL, title VARCHAR(200) NOT NULL,
        description TEXT NOT NULL, difficulty VARCHAR(20) NOT NULL,
        category VARCHAR(80) NOT NULL, topic VARCHAR(120) NOT NULL,
        skills JSON NOT NULL, input_format TEXT NOT NULL,
        output_format TEXT NOT NULL, constraints TEXT NOT NULL,
        examples JSON NOT NULL, explanation TEXT NOT NULL,
        expected_complexity VARCHAR(100) NOT NULL,
        expected_answer_keywords JSON NOT NULL,
        expected_space_complexity VARCHAR(100) NOT NULL,
        tags JSON NOT NULL, starter_code TEXT NOT NULL,
        function_signature VARCHAR(250) NOT NULL,
        execution_mode VARCHAR(30) NOT NULL, test_cases JSON NOT NULL,
        hidden_test_cases JSON NOT NULL, hints JSON NOT NULL,
        source_type VARCHAR(40) NOT NULL, source VARCHAR(250) NOT NULL,
        verified BOOLEAN NOT NULL, active BOOLEAN NOT NULL,
        created_at TIMESTAMP WITH TIME ZONE NOT NULL,
        updated_at TIMESTAMP WITH TIME ZONE NOT NULL,
        PRIMARY KEY (id), UNIQUE (title)
    )
    """,
    """
    CREATE TABLE companies (
        id SERIAL NOT NULL, name VARCHAR(150) NOT NULL,
        greenhouse_token VARCHAR(100) NOT NULL, career_url VARCHAR(500) NOT NULL,
        is_active BOOLEAN NOT NULL, last_scraped_at TIMESTAMP WITH TIME ZONE,
        created_at TIMESTAMP WITH TIME ZONE NOT NULL,
        updated_at TIMESTAMP WITH TIME ZONE NOT NULL,
        platform VARCHAR(50) NOT NULL, logo_url VARCHAR(500),
        industry VARCHAR(150), headquarters VARCHAR(150), country VARCHAR(120),
        founded_year INTEGER, company_size VARCHAR(100), website_url VARCHAR(500),
        public_email VARCHAR(255), linkedin_url VARCHAR(500), description TEXT,
        tech_stack TEXT, hiring_status VARCHAR(80),
        internship_available BOOLEAN NOT NULL, freshers_hiring BOOLEAN NOT NULL,
        office_locations TEXT, products TEXT, business_domains TEXT,
        remote_policy VARCHAR(150), culture_summary TEXT,
        data_source_url VARCHAR(500), last_verified_at TIMESTAMP WITH TIME ZONE,
        verification_status VARCHAR(30) NOT NULL, PRIMARY KEY (id),
        UNIQUE (name), UNIQUE (greenhouse_token)
    )
    """,
    """
    CREATE TABLE interview_questions (
        id SERIAL NOT NULL, question TEXT NOT NULL,
        category VARCHAR(50) NOT NULL, topic VARCHAR(120) NOT NULL,
        skill VARCHAR(120), difficulty VARCHAR(20) NOT NULL,
        sample_answer_guidance TEXT NOT NULL, source VARCHAR(250) NOT NULL,
        verified BOOLEAN NOT NULL, active BOOLEAN NOT NULL,
        created_at TIMESTAMP WITH TIME ZONE NOT NULL,
        updated_at TIMESTAMP WITH TIME ZONE NOT NULL,
        PRIMARY KEY (id), UNIQUE (question)
    )
    """,
    """
    CREATE TABLE jobs (
        id SERIAL NOT NULL, greenhouse_job_id VARCHAR(100) NOT NULL,
        title VARCHAR(255) NOT NULL, company VARCHAR(255) NOT NULL,
        location VARCHAR(255) NOT NULL, department VARCHAR(255),
        employment_type VARCHAR(100), description TEXT NOT NULL,
        url VARCHAR(500) NOT NULL, status VARCHAR(8) NOT NULL,
        inactive_at TIMESTAMP WITH TIME ZONE,
        created_at TIMESTAMP WITH TIME ZONE NOT NULL,
        PRIMARY KEY (id), UNIQUE (greenhouse_job_id)
    )
    """,
    """
    CREATE TABLE learning_resources (
        id SERIAL NOT NULL, title VARCHAR(200) NOT NULL,
        description TEXT NOT NULL, category VARCHAR(80) NOT NULL,
        topic VARCHAR(120) NOT NULL, skill VARCHAR(120) NOT NULL,
        resource_type VARCHAR(50) NOT NULL, url VARCHAR(500) NOT NULL,
        source VARCHAR(250) NOT NULL, verified BOOLEAN NOT NULL,
        active BOOLEAN NOT NULL, created_at TIMESTAMP WITH TIME ZONE NOT NULL,
        PRIMARY KEY (id), UNIQUE (title)
    )
    """,
    """
    CREATE TABLE startup_information (
        id SERIAL NOT NULL, name VARCHAR(150) NOT NULL,
        industry VARCHAR(150) NOT NULL, location VARCHAR(150) NOT NULL,
        funding_stage VARCHAR(50), latest_funding_amount VARCHAR(100),
        funding_date DATE, investors TEXT, founded_year INTEGER,
        employees VARCHAR(100), website_url VARCHAR(500), careers_url VARCHAR(500),
        public_email VARCHAR(255), open_positions INTEGER, tech_stack TEXT,
        description TEXT, founders TEXT, products TEXT, growth_stage VARCHAR(80),
        culture_summary TEXT, preparation_tips TEXT,
        last_updated TIMESTAMP WITH TIME ZONE NOT NULL, state VARCHAR(100),
        country VARCHAR(120), hiring_status VARCHAR(80), source_url VARCHAR(500),
        last_verified_at TIMESTAMP WITH TIME ZONE, slug VARCHAR(180),
        source_name VARCHAR(120), verification_status VARCHAR(20), PRIMARY KEY (id)
    )
    """,
    """
    CREATE TABLE unknown_skills (
        id SERIAL NOT NULL, skill_name VARCHAR(120) NOT NULL,
        normalized_name VARCHAR(120) NOT NULL, source VARCHAR(30) NOT NULL,
        status VARCHAR(20) NOT NULL, frequency INTEGER NOT NULL,
        auto_approved BOOLEAN NOT NULL,
        first_seen TIMESTAMP WITH TIME ZONE NOT NULL,
        last_seen TIMESTAMP WITH TIME ZONE NOT NULL,
        approved_at TIMESTAMP WITH TIME ZONE, PRIMARY KEY (id)
    )
    """,
    """
    CREATE TABLE users (
        id SERIAL NOT NULL, full_name VARCHAR(120) NOT NULL,
        email VARCHAR(254) NOT NULL, password_hash VARCHAR(255) NOT NULL,
        role role NOT NULL, is_active BOOLEAN NOT NULL,
        last_login TIMESTAMP WITH TIME ZONE,
        created_at TIMESTAMP WITH TIME ZONE NOT NULL,
        updated_at TIMESTAMP WITH TIME ZONE NOT NULL, PRIMARY KEY (id)
    )
    """,
    """
    CREATE TABLE achievements (
        id SERIAL NOT NULL, user_id INTEGER NOT NULL,
        achievement_key VARCHAR(80) NOT NULL, name VARCHAR(120) NOT NULL,
        description VARCHAR(255) NOT NULL,
        unlocked_at TIMESTAMP WITH TIME ZONE NOT NULL, PRIMARY KEY (id),
        CONSTRAINT uq_user_achievement UNIQUE (user_id, achievement_key),
        FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE admin_activity_logs (
        id SERIAL NOT NULL, admin_user_id INTEGER, action VARCHAR(40) NOT NULL,
        resource VARCHAR(80) NOT NULL, resource_id INTEGER, detail TEXT,
        metadata_json JSON, created_at TIMESTAMP WITH TIME ZONE NOT NULL,
        PRIMARY KEY (id),
        FOREIGN KEY(admin_user_id) REFERENCES users (id) ON DELETE SET NULL
    )
    """,
    """
    CREATE TABLE career_goals (
        id SERIAL NOT NULL, user_id INTEGER NOT NULL,
        goal_key VARCHAR(80) NOT NULL, goal_value TEXT NOT NULL,
        updated_at TIMESTAMP WITH TIME ZONE NOT NULL, PRIMARY KEY (id),
        CONSTRAINT uq_career_goal UNIQUE (user_id, goal_key),
        FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE career_progress (
        id SERIAL NOT NULL, user_id INTEGER NOT NULL,
        career_path VARCHAR(80) NOT NULL, goal_role VARCHAR(160),
        target_company VARCHAR(160), readiness_score INTEGER NOT NULL,
        company_readiness INTEGER NOT NULL, role_readiness INTEGER NOT NULL,
        estimated_learning_days INTEGER NOT NULL,
        updated_at TIMESTAMP WITH TIME ZONE NOT NULL, PRIMARY KEY (id),
        FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE coding_attempts (
        id SERIAL NOT NULL, user_id INTEGER NOT NULL,
        question_id INTEGER NOT NULL, language VARCHAR(20) NOT NULL,
        code TEXT NOT NULL, status VARCHAR(30) NOT NULL, runtime_ms INTEGER,
        passed_tests INTEGER NOT NULL, failed_tests INTEGER NOT NULL,
        total_tests INTEGER NOT NULL, output TEXT, error_message TEXT,
        is_submission BOOLEAN NOT NULL,
        submitted_at TIMESTAMP WITH TIME ZONE NOT NULL, PRIMARY KEY (id),
        FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE,
        FOREIGN KEY(question_id) REFERENCES coding_questions (id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE company_insights (
        id SERIAL NOT NULL, company_id INTEGER NOT NULL,
        average_hiring_time VARCHAR(100), interview_difficulty VARCHAR(30),
        hiring_frequency VARCHAR(100), remote_jobs BOOLEAN NOT NULL,
        hybrid_jobs BOOLEAN NOT NULL, office_jobs BOOLEAN NOT NULL,
        graduate_hiring BOOLEAN NOT NULL, internship_available BOOLEAN NOT NULL,
        last_updated TIMESTAMP WITH TIME ZONE NOT NULL, PRIMARY KEY (id),
        UNIQUE (company_id),
        FOREIGN KEY(company_id) REFERENCES companies (id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE company_locations (
        id SERIAL NOT NULL, company_id INTEGER NOT NULL,
        city VARCHAR(120) NOT NULL, state VARCHAR(120),
        country VARCHAR(120) NOT NULL, is_tamil_nadu BOOLEAN NOT NULL,
        PRIMARY KEY (id),
        FOREIGN KEY(company_id) REFERENCES companies (id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE company_roles (
        id SERIAL NOT NULL, company_id INTEGER NOT NULL,
        title VARCHAR(150) NOT NULL, description TEXT,
        is_open BOOLEAN NOT NULL, required_skills TEXT, PRIMARY KEY (id),
        FOREIGN KEY(company_id) REFERENCES companies (id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE company_skills (
        id SERIAL NOT NULL, company_id INTEGER NOT NULL,
        skill VARCHAR(120) NOT NULL, importance VARCHAR(30) NOT NULL,
        PRIMARY KEY (id),
        FOREIGN KEY(company_id) REFERENCES companies (id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE gamification_events (
        id SERIAL NOT NULL, user_id INTEGER NOT NULL,
        event_key VARCHAR(255) NOT NULL, event_type VARCHAR(40) NOT NULL,
        xp INTEGER NOT NULL, created_at TIMESTAMP WITH TIME ZONE NOT NULL,
        PRIMARY KEY (id),
        CONSTRAINT uq_user_gamification_event UNIQUE (user_id, event_key),
        FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE job_skills (
        id SERIAL NOT NULL, job_id INTEGER NOT NULL,
        skill_name VARCHAR(120) NOT NULL,
        created_at TIMESTAMP WITH TIME ZONE NOT NULL, PRIMARY KEY (id),
        CONSTRAINT uq_job_skills_job_skill UNIQUE (job_id, skill_name),
        FOREIGN KEY(job_id) REFERENCES jobs (id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE learning_progress (
        id SERIAL NOT NULL, user_id INTEGER NOT NULL,
        roadmap_id VARCHAR(64) NOT NULL, skill_key VARCHAR(120) NOT NULL,
        item_type VARCHAR(20) NOT NULL, item_key VARCHAR(180) NOT NULL,
        status VARCHAR(20) NOT NULL, xp_earned INTEGER NOT NULL,
        updated_at TIMESTAMP WITH TIME ZONE NOT NULL, PRIMARY KEY (id),
        CONSTRAINT uq_learning_progress_item
            UNIQUE (user_id, roadmap_id, skill_key, item_type, item_key),
        FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE password_reset_tokens (
        id SERIAL NOT NULL, user_id INTEGER NOT NULL,
        token_hash VARCHAR(64) NOT NULL,
        expires_at TIMESTAMP WITH TIME ZONE NOT NULL,
        used_at TIMESTAMP WITH TIME ZONE,
        created_at TIMESTAMP WITH TIME ZONE NOT NULL, PRIMARY KEY (id),
        FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE,
        UNIQUE (token_hash)
    )
    """,
    """
    CREATE TABLE refresh_tokens (
        id SERIAL NOT NULL, user_id INTEGER NOT NULL,
        token_hash VARCHAR(64) NOT NULL,
        expires_at TIMESTAMP WITH TIME ZONE NOT NULL,
        revoked_at TIMESTAMP WITH TIME ZONE,
        created_at TIMESTAMP WITH TIME ZONE NOT NULL, PRIMARY KEY (id),
        FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE,
        UNIQUE (token_hash)
    )
    """,
    """
    CREATE TABLE resume_history (
        id SERIAL NOT NULL, user_id INTEGER, content_hash VARCHAR(64),
        ats_analysis JSON, storage_path VARCHAR(500),
        filename VARCHAR(255) NOT NULL, extracted_skills VARCHAR(2000) NOT NULL,
        recommended_jobs INTEGER NOT NULL,
        uploaded_at TIMESTAMP WITH TIME ZONE NOT NULL, PRIMARY KEY (id),
        FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE startup_funding (
        id SERIAL NOT NULL, startup_id INTEGER NOT NULL,
        round_name VARCHAR(80) NOT NULL, amount VARCHAR(100), investors TEXT,
        announced_at DATE, source_url VARCHAR(500) NOT NULL, PRIMARY KEY (id),
        FOREIGN KEY(startup_id) REFERENCES startup_information (id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE startup_roles (
        id SERIAL NOT NULL, startup_id INTEGER NOT NULL,
        title VARCHAR(200) NOT NULL, is_open BOOLEAN NOT NULL, PRIMARY KEY (id),
        FOREIGN KEY(startup_id) REFERENCES startup_information (id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE system_settings (
        key VARCHAR(120) NOT NULL, value TEXT, updated_by INTEGER,
        updated_at TIMESTAMP WITH TIME ZONE NOT NULL, PRIMARY KEY (key),
        FOREIGN KEY(updated_by) REFERENCES users (id) ON DELETE SET NULL
    )
    """,
    """
    CREATE TABLE user_badges (
        id SERIAL NOT NULL, user_id INTEGER NOT NULL,
        badge_key VARCHAR(80) NOT NULL, name VARCHAR(120) NOT NULL,
        description VARCHAR(255) NOT NULL,
        unlocked_at TIMESTAMP WITH TIME ZONE NOT NULL, PRIMARY KEY (id),
        CONSTRAINT uq_user_badge UNIQUE (user_id, badge_key),
        FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE user_gamification (
        id SERIAL NOT NULL, user_id INTEGER NOT NULL,
        total_xp INTEGER NOT NULL, level INTEGER NOT NULL,
        current_streak INTEGER NOT NULL, longest_streak INTEGER NOT NULL,
        last_activity_date DATE, daily_goal_target INTEGER NOT NULL,
        daily_goal_progress INTEGER NOT NULL, daily_goal_date DATE,
        weekly_goal_target INTEGER NOT NULL, weekly_goal_progress INTEGER NOT NULL,
        weekly_goal_week_start DATE,
        updated_at TIMESTAMP WITH TIME ZONE NOT NULL, PRIMARY KEY (id),
        FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE assessment_attempts (
        id SERIAL NOT NULL, user_id INTEGER NOT NULL,
        assessment_id INTEGER NOT NULL, company_id INTEGER,
        company_role_id INTEGER, status VARCHAR(20) NOT NULL,
        started_at TIMESTAMP WITH TIME ZONE NOT NULL,
        completed_at TIMESTAMP WITH TIME ZONE, answers JSON, score INTEGER,
        passed BOOLEAN, percentage INTEGER, PRIMARY KEY (id),
        FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE,
        FOREIGN KEY(assessment_id) REFERENCES coding_assessments (id) ON DELETE CASCADE,
        FOREIGN KEY(company_id) REFERENCES companies (id) ON DELETE SET NULL,
        FOREIGN KEY(company_role_id) REFERENCES company_roles (id) ON DELETE SET NULL
    )
    """,
    """
    CREATE TABLE company_interview_questions (
        id SERIAL NOT NULL, company_role_id INTEGER NOT NULL,
        category VARCHAR(50) NOT NULL, question TEXT NOT NULL,
        difficulty VARCHAR(30), preparation_tip TEXT, PRIMARY KEY (id),
        FOREIGN KEY(company_role_id) REFERENCES company_roles (id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE company_preparation (
        id SERIAL NOT NULL, company_role_id INTEGER,
        topic VARCHAR(200) NOT NULL, category VARCHAR(80) NOT NULL,
        learning_order INTEGER NOT NULL, resource_url VARCHAR(500),
        source_url VARCHAR(500), PRIMARY KEY (id),
        FOREIGN KEY(company_role_id) REFERENCES company_roles (id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE company_resources (
        id SERIAL NOT NULL, company_role_id INTEGER NOT NULL,
        title VARCHAR(200) NOT NULL, url VARCHAR(500) NOT NULL,
        resource_type VARCHAR(50) NOT NULL, PRIMARY KEY (id),
        FOREIGN KEY(company_role_id) REFERENCES company_roles (id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE company_selection_process (
        id SERIAL NOT NULL, company_role_id INTEGER NOT NULL,
        round_number INTEGER NOT NULL, title VARCHAR(150) NOT NULL,
        description TEXT, expected_duration VARCHAR(100), difficulty VARCHAR(30),
        interview_mode VARCHAR(30), freshers_eligible BOOLEAN NOT NULL,
        purpose TEXT, preparation_topics TEXT, source_url VARCHAR(500),
        last_verified_at TIMESTAMP WITH TIME ZONE,
        verification_status VARCHAR(30) NOT NULL, PRIMARY KEY (id),
        FOREIGN KEY(company_role_id) REFERENCES company_roles (id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE job_applications (
        id SERIAL NOT NULL, user_id INTEGER, job_id INTEGER,
        status VARCHAR(30) NOT NULL, source_type VARCHAR(20) NOT NULL,
        company_id INTEGER, company_role_id INTEGER,
        current_selection_round VARCHAR(150), current_round_number INTEGER,
        interview_date TIMESTAMP WITH TIME ZONE,
        custom_company_name VARCHAR(255), custom_job_title VARCHAR(255),
        custom_location VARCHAR(255), custom_job_url VARCHAR(500), notes TEXT,
        applied_at TIMESTAMP WITH TIME ZONE NOT NULL,
        updated_at TIMESTAMP WITH TIME ZONE NOT NULL, PRIMARY KEY (id),
        FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE,
        FOREIGN KEY(job_id) REFERENCES jobs (id) ON DELETE CASCADE,
        FOREIGN KEY(company_id) REFERENCES companies (id) ON DELETE SET NULL,
        FOREIGN KEY(company_role_id) REFERENCES company_roles (id) ON DELETE SET NULL
    )
    """,
    """
    CREATE TABLE mock_interviews (
        id SERIAL NOT NULL, user_id INTEGER NOT NULL, company_id INTEGER,
        company_role_id INTEGER, company_name VARCHAR(150), role_title VARCHAR(150),
        interview_type VARCHAR(40) NOT NULL, experience_level VARCHAR(30) NOT NULL,
        status VARCHAR(20) NOT NULL,
        started_at TIMESTAMP WITH TIME ZONE NOT NULL,
        completed_at TIMESTAMP WITH TIME ZONE, duration_seconds INTEGER,
        overall_score INTEGER, technical_score INTEGER, communication_score INTEGER,
        problem_solving_score INTEGER, confidence_score INTEGER, hr_score INTEGER,
        strengths JSON, weaknesses JSON, recommended_skills JSON, next_steps JSON,
        feedback TEXT, PRIMARY KEY (id),
        FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE,
        FOREIGN KEY(company_id) REFERENCES companies (id) ON DELETE SET NULL,
        FOREIGN KEY(company_role_id) REFERENCES company_roles (id) ON DELETE SET NULL
    )
    """,
    """
    CREATE TABLE user_targets (
        id SERIAL NOT NULL, user_id INTEGER NOT NULL,
        source_type target_source_type NOT NULL, job_id INTEGER,
        company_id INTEGER, company_role_id INTEGER,
        company VARCHAR(255) NOT NULL, role_title VARCHAR(255) NOT NULL,
        location VARCHAR(255), job_description TEXT,
        match_percentage FLOAT NOT NULL, matched_skills JSON NOT NULL,
        missing_skills JSON NOT NULL, roadmap_id VARCHAR(64),
        is_active BOOLEAN NOT NULL,
        created_at TIMESTAMP WITH TIME ZONE NOT NULL,
        updated_at TIMESTAMP WITH TIME ZONE NOT NULL, PRIMARY KEY (id),
        FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE,
        FOREIGN KEY(job_id) REFERENCES jobs (id) ON DELETE SET NULL,
        FOREIGN KEY(company_id) REFERENCES companies (id) ON DELETE SET NULL,
        FOREIGN KEY(company_role_id) REFERENCES company_roles (id) ON DELETE SET NULL
    )
    """,
    """
    CREATE TABLE application_stage_history (
        id SERIAL NOT NULL, application_id INTEGER NOT NULL,
        previous_stage VARCHAR(30), new_stage VARCHAR(30) NOT NULL,
        changed_by_user_id INTEGER NOT NULL, notes TEXT,
        changed_at TIMESTAMP WITH TIME ZONE NOT NULL, PRIMARY KEY (id),
        FOREIGN KEY(application_id) REFERENCES job_applications (id) ON DELETE CASCADE,
        FOREIGN KEY(changed_by_user_id) REFERENCES users (id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE application_timeline (
        id SERIAL NOT NULL, application_id INTEGER NOT NULL,
        status VARCHAR(30) NOT NULL, notes TEXT,
        progress_percentage INTEGER NOT NULL,
        updated_at TIMESTAMP WITH TIME ZONE NOT NULL, PRIMARY KEY (id),
        FOREIGN KEY(application_id) REFERENCES job_applications (id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE mock_interview_questions (
        id SERIAL NOT NULL, interview_id INTEGER NOT NULL,
        source_question_id INTEGER, sequence INTEGER NOT NULL,
        category VARCHAR(50) NOT NULL, topic VARCHAR(120), difficulty VARCHAR(20),
        skill VARCHAR(120), question TEXT NOT NULL,
        source_type VARCHAR(30) NOT NULL, recommendation_reason TEXT,
        answer TEXT, score INTEGER, feedback TEXT, PRIMARY KEY (id),
        FOREIGN KEY(interview_id) REFERENCES mock_interviews (id) ON DELETE CASCADE,
        FOREIGN KEY(source_question_id) REFERENCES company_interview_questions (id)
            ON DELETE SET NULL
    )
    """,
)


def _table_name(statement: str) -> str:
    return re.search(r"CREATE TABLE\s+(\w+)", statement, re.IGNORECASE).group(1)  # type: ignore[union-attr]


BASELINE_TABLES = tuple(_table_name(statement) for statement in _CREATE_TABLES)

# These are the only legacy column additions previously supported by runtime
# compatibility DDL.  They remain additive and never rewrite existing values.
_SAFE_ADDITIONS: dict[str, dict[str, str]] = {
    "resume_history": {
        "user_id": "INTEGER REFERENCES users(id) ON DELETE CASCADE",
        "content_hash": "VARCHAR(64)",
        "ats_analysis": "JSONB",
        "storage_path": "VARCHAR(500)",
    },
    "jobs": {
        "status": "VARCHAR(8) NOT NULL DEFAULT 'ACTIVE'",
        "inactive_at": "TIMESTAMP WITH TIME ZONE",
    },
    "companies": {
        "logo_url": "VARCHAR(500)", "industry": "VARCHAR(150)",
        "headquarters": "VARCHAR(150)", "founded_year": "INTEGER",
        "country": "VARCHAR(120)", "company_size": "VARCHAR(100)",
        "website_url": "VARCHAR(500)", "public_email": "VARCHAR(255)",
        "linkedin_url": "VARCHAR(500)", "description": "TEXT",
        "tech_stack": "TEXT", "hiring_status": "VARCHAR(80)",
        "internship_available": "BOOLEAN DEFAULT FALSE",
        "freshers_hiring": "BOOLEAN DEFAULT FALSE", "office_locations": "TEXT",
        "products": "TEXT", "business_domains": "TEXT",
        "remote_policy": "VARCHAR(150)", "culture_summary": "TEXT",
        "data_source_url": "VARCHAR(500)",
        "last_verified_at": "TIMESTAMP WITH TIME ZONE",
        "verification_status": "VARCHAR(30) NOT NULL DEFAULT 'Unverified'",
    },
    "job_applications": {
        "source_type": "VARCHAR(20) NOT NULL DEFAULT 'scraped'",
        "company_id": "INTEGER REFERENCES companies(id) ON DELETE SET NULL",
        "company_role_id": "INTEGER REFERENCES company_roles(id) ON DELETE SET NULL",
        "current_selection_round": "VARCHAR(150)",
        "current_round_number": "INTEGER",
        "interview_date": "TIMESTAMP WITH TIME ZONE",
        "custom_company_name": "VARCHAR(255)",
        "custom_job_title": "VARCHAR(255)", "custom_location": "VARCHAR(255)",
        "custom_job_url": "VARCHAR(500)",
    },
    "user_targets": {
        "company_id": "INTEGER REFERENCES companies(id) ON DELETE SET NULL",
        "company_role_id": "INTEGER REFERENCES company_roles(id) ON DELETE SET NULL",
    },
    "company_roles": {"required_skills": "TEXT"},
    "company_selection_process": {
        "purpose": "TEXT", "preparation_topics": "TEXT",
        "source_url": "VARCHAR(500)",
        "last_verified_at": "TIMESTAMP WITH TIME ZONE",
        "verification_status": "VARCHAR(30) NOT NULL DEFAULT 'Unverified'",
    },
    "startup_information": {
        "state": "VARCHAR(100)", "country": "VARCHAR(120)", "founders": "TEXT",
        "products": "TEXT", "growth_stage": "VARCHAR(80)",
        "culture_summary": "TEXT", "preparation_tips": "TEXT",
        "hiring_status": "VARCHAR(80)", "source_url": "VARCHAR(500)",
        "last_verified_at": "TIMESTAMP WITH TIME ZONE", "slug": "VARCHAR(180)",
        "source_name": "VARCHAR(120)", "verification_status": "VARCHAR(20)",
    },
    "assessment_attempts": {"percentage": "INTEGER"},
    "coding_questions": {
        "expected_answer_keywords": "JSON", "expected_space_complexity": "VARCHAR(100)",
        "tags": "JSON", "starter_code": "TEXT", "function_signature": "VARCHAR(250)",
        "execution_mode": "VARCHAR(30)", "test_cases": "JSON",
        "hidden_test_cases": "JSON", "hints": "JSON", "source_type": "VARCHAR(40)",
    },
    "interview_questions": {"topic": "VARCHAR(120)", "skill": "VARCHAR(120)"},
    "mock_interview_questions": {
        "source_question_id": "INTEGER REFERENCES company_interview_questions(id) ON DELETE SET NULL",
        "topic": "VARCHAR(120)", "difficulty": "VARCHAR(20)",
        "skill": "VARCHAR(120)", "source_type": "VARCHAR(30)",
        "recommendation_reason": "TEXT",
    },
}

_INDEX_STATEMENTS = tuple(
    f"CREATE INDEX IF NOT EXISTS {name} ON {table} ({columns})"
    for name, table, columns in (
        ("ix_coding_assessments_id", "coding_assessments", "id"),
        ("ix_coding_assessments_difficulty", "coding_assessments", "difficulty"),
        ("ix_coding_questions_verified", "coding_questions", "verified"),
        ("ix_coding_questions_topic", "coding_questions", "topic"),
        ("ix_coding_questions_id", "coding_questions", "id"),
        ("ix_coding_questions_active", "coding_questions", "active"),
        ("ix_coding_questions_difficulty", "coding_questions", "difficulty"),
        ("ix_coding_questions_category", "coding_questions", "category"),
        ("ix_companies_headquarters", "companies", "headquarters"),
        ("ix_companies_country", "companies", "country"),
        ("ix_companies_industry", "companies", "industry"),
        ("ix_companies_id", "companies", "id"),
        ("ix_interview_questions_verified", "interview_questions", "verified"),
        ("ix_interview_questions_topic", "interview_questions", "topic"),
        ("ix_interview_questions_active", "interview_questions", "active"),
        ("ix_interview_questions_skill", "interview_questions", "skill"),
        ("ix_interview_questions_id", "interview_questions", "id"),
        ("ix_interview_questions_category", "interview_questions", "category"),
        ("ix_jobs_title", "jobs", "title"), ("ix_jobs_status", "jobs", "status"),
        ("ix_jobs_id", "jobs", "id"), ("ix_jobs_company", "jobs", "company"),
        ("ix_jobs_created_at", "jobs", "created_at"),
        ("ix_learning_resources_id", "learning_resources", "id"),
        ("ix_learning_resources_category", "learning_resources", "category"),
        ("ix_learning_resources_verified", "learning_resources", "verified"),
        ("ix_learning_resources_topic", "learning_resources", "topic"),
        ("ix_learning_resources_skill", "learning_resources", "skill"),
        ("ix_learning_resources_active", "learning_resources", "active"),
        ("ix_startup_information_industry", "startup_information", "industry"),
        ("ix_startup_information_location", "startup_information", "location"),
        ("ix_startup_information_slug", "startup_information", "slug"),
        ("ix_startup_information_state", "startup_information", "state"),
        ("ix_startup_information_country", "startup_information", "country"),
        ("ix_startup_information_verification_status", "startup_information", "verification_status"),
        ("ix_unknown_skills_status", "unknown_skills", "status"),
        ("ix_admin_activity_logs_resource", "admin_activity_logs", "resource"),
        ("ix_admin_activity_logs_admin_user_id", "admin_activity_logs", "admin_user_id"),
        ("ix_admin_activity_logs_created_at", "admin_activity_logs", "created_at"),
        ("ix_admin_activity_logs_id", "admin_activity_logs", "id"),
        ("ix_admin_activity_logs_action", "admin_activity_logs", "action"),
        ("ix_achievements_user_id", "achievements", "user_id"),
        ("ix_career_goals_user_id", "career_goals", "user_id"),
        ("ix_coding_attempts_is_submission", "coding_attempts", "is_submission"),
        ("ix_coding_attempts_status", "coding_attempts", "status"),
        ("ix_coding_attempts_question_id", "coding_attempts", "question_id"),
        ("ix_coding_attempts_id", "coding_attempts", "id"),
        ("ix_coding_attempts_user_id", "coding_attempts", "user_id"),
        ("ix_coding_attempts_submitted_at", "coding_attempts", "submitted_at"),
        ("ix_company_locations_state", "company_locations", "state"),
        ("ix_company_locations_city", "company_locations", "city"),
        ("ix_company_locations_company_id", "company_locations", "company_id"),
        ("ix_company_roles_title", "company_roles", "title"),
        ("ix_company_roles_company_id", "company_roles", "company_id"),
        ("ix_company_skills_company_id", "company_skills", "company_id"),
        ("ix_company_skills_skill", "company_skills", "skill"),
        ("ix_gamification_events_user_id", "gamification_events", "user_id"),
        ("ix_job_skills_job_id", "job_skills", "job_id"),
        ("ix_job_skills_skill_name", "job_skills", "skill_name"),
        ("ix_learning_progress_skill_key", "learning_progress", "skill_key"),
        ("ix_learning_progress_id", "learning_progress", "id"),
        ("ix_learning_progress_user_id", "learning_progress", "user_id"),
        ("ix_learning_progress_roadmap_id", "learning_progress", "roadmap_id"),
        ("ix_password_reset_tokens_user_id", "password_reset_tokens", "user_id"),
        ("ix_refresh_tokens_user_id", "refresh_tokens", "user_id"),
        ("ix_resume_history_id", "resume_history", "id"),
        ("ix_resume_history_content_hash", "resume_history", "content_hash"),
        ("ix_resume_history_user_id", "resume_history", "user_id"),
        ("ix_startup_funding_startup_id", "startup_funding", "startup_id"),
        ("ix_startup_roles_startup_id", "startup_roles", "startup_id"),
        ("ix_startup_roles_title", "startup_roles", "title"),
        ("ix_user_badges_user_id", "user_badges", "user_id"),
        ("ix_assessment_attempts_assessment_id", "assessment_attempts", "assessment_id"),
        ("ix_assessment_attempts_id", "assessment_attempts", "id"),
        ("ix_assessment_attempts_user_id", "assessment_attempts", "user_id"),
        ("ix_company_interview_questions_company_role_id", "company_interview_questions", "company_role_id"),
        ("ix_company_preparation_company_role_id", "company_preparation", "company_role_id"),
        ("ix_company_resources_company_role_id", "company_resources", "company_role_id"),
        ("ix_company_selection_process_company_role_id", "company_selection_process", "company_role_id"),
        ("ix_job_applications_user_id", "job_applications", "user_id"),
        ("ix_job_applications_company_role_id", "job_applications", "company_role_id"),
        ("ix_job_applications_status", "job_applications", "status"),
        ("ix_job_applications_job_id", "job_applications", "job_id"),
        ("ix_job_applications_id", "job_applications", "id"),
        ("ix_job_applications_applied_at", "job_applications", "applied_at"),
        ("ix_job_applications_company_id", "job_applications", "company_id"),
        ("ix_job_applications_source_type", "job_applications", "source_type"),
        ("ix_mock_interviews_user_id", "mock_interviews", "user_id"),
        ("ix_mock_interviews_interview_type", "mock_interviews", "interview_type"),
        ("ix_mock_interviews_company_role_id", "mock_interviews", "company_role_id"),
        ("ix_mock_interviews_id", "mock_interviews", "id"),
        ("ix_mock_interviews_company_id", "mock_interviews", "company_id"),
        ("ix_mock_interviews_status", "mock_interviews", "status"),
        ("ix_user_targets_company_role_id", "user_targets", "company_role_id"),
        ("ix_user_targets_roadmap_id", "user_targets", "roadmap_id"),
        ("ix_user_targets_is_active", "user_targets", "is_active"),
        ("ix_user_targets_company_id", "user_targets", "company_id"),
        ("ix_user_targets_user_id", "user_targets", "user_id"),
        ("ix_user_targets_job_id", "user_targets", "job_id"),
        ("ix_application_stage_history_id", "application_stage_history", "id"),
        ("ix_application_stage_history_changed_by_user_id", "application_stage_history", "changed_by_user_id"),
        ("ix_application_stage_history_application_id", "application_stage_history", "application_id"),
        ("ix_application_timeline_application_id", "application_timeline", "application_id"),
        ("ix_application_timeline_id", "application_timeline", "id"),
        ("ix_mock_interview_questions_skill", "mock_interview_questions", "skill"),
        ("ix_mock_interview_questions_interview_id", "mock_interview_questions", "interview_id"),
        ("ix_mock_interview_questions_id", "mock_interview_questions", "id"),
        ("ix_mock_interview_questions_topic", "mock_interview_questions", "topic"),
    )
)

_FRESH_UNIQUE_INDEXES = (
    "CREATE UNIQUE INDEX ix_users_email ON users (email)",
    "CREATE UNIQUE INDEX ix_startup_information_name ON startup_information (name)",
    "CREATE UNIQUE INDEX ix_unknown_skills_normalized_name ON unknown_skills (normalized_name)",
    "CREATE UNIQUE INDEX ix_career_progress_user_id ON career_progress (user_id)",
    "CREATE UNIQUE INDEX ix_user_gamification_user_id ON user_gamification (user_id)",
)

_OWNERSHIP_TABLES = (
    "achievements", "career_goals", "career_progress", "coding_attempts",
    "gamification_events", "job_applications", "learning_progress",
    "password_reset_tokens", "refresh_tokens", "resume_history", "user_badges",
    "user_gamification", "assessment_attempts", "mock_interviews", "user_targets",
)


def _definition_parts(statement: str) -> list[str]:
    """Split table DDL on top-level commas, not VARCHAR/constraint commas."""
    body = statement[statement.index("(") + 1 : statement.rindex(")")]
    parts: list[str] = []
    start = 0
    depth = 0
    for position, character in enumerate(body):
        if character == "(":
            depth += 1
        elif character == ")":
            depth -= 1
        elif character == "," and depth == 0:
            parts.append(body[start:position].strip())
            start = position + 1
    parts.append(body[start:].strip())
    return [part for part in parts if part]


def _column_manifest(
    statement: str,
) -> tuple[dict[str, str], set[str], set[str]]:
    columns: dict[str, str] = {}
    nonnull: set[str] = set()
    primary_key: set[str] = set()
    for line in _definition_parts(statement):
        upper = line.upper()
        if upper.startswith("PRIMARY KEY"):
            primary_key.update(re.findall(r"\w+", line[line.index("(") + 1 : line.index(")")]))
            continue
        if upper.startswith(("CONSTRAINT ", "FOREIGN KEY", "UNIQUE ", "CHECK ")):
            continue
        name, definition = line.split(None, 1)
        columns[name] = definition
        if " NOT NULL" in upper:
            nonnull.add(name)
    return columns, nonnull, primary_key


_MANIFEST = {
    _table_name(statement): _column_manifest(statement) for statement in _CREATE_TABLES
}


def _empty_assessment() -> dict[str, int]:
    return {
        "incompatible_legacy_schema_shapes": 0,
        "orphan_records": 0,
        "null_ownership": 0,
        "duplicate_records": 0,
        "inconsistent_references": 0,
    }


def _has_columns(connection: Connection, table: str, columns: Iterable[str]) -> bool:
    available = {column["name"] for column in inspect(connection).get_columns(table)}
    return set(columns) <= available


def _duplicate_groups(connection: Connection, query: str) -> int:
    return int(connection.execute(text(f"SELECT COUNT(*) FROM ({query}) AS duplicate_groups")).scalar_one())


def _type_is_compatible(expected_definition: str, actual_type: object) -> bool:
    expected = expected_definition.upper()
    actual = str(actual_type).upper()
    if expected.startswith(("SERIAL", "INTEGER")):
        return actual in {"INTEGER", "BIGINT", "SMALLINT"}
    if expected.startswith("VARCHAR"):
        match = re.match(r"VARCHAR\((\d+)\)", expected)
        actual_length = getattr(actual_type, "length", None)
        return actual.startswith("VARCHAR") and (
            match is None or actual_length is None or actual_length >= int(match.group(1))
        )
    if expected.startswith("TIMESTAMP WITH TIME ZONE"):
        return actual.startswith("TIMESTAMP") and bool(getattr(actual_type, "timezone", False))
    if expected.startswith("JSON"):
        return actual in {"JSON", "JSONB"}
    if expected.startswith("FLOAT"):
        return actual.startswith(("FLOAT", "DOUBLE PRECISION", "REAL", "NUMERIC"))
    if expected.startswith("TEXT"):
        return actual == "TEXT"
    if expected.startswith("BOOLEAN"):
        return actual == "BOOLEAN"
    if expected.startswith("DATE"):
        return actual == "DATE"
    if expected.startswith("ROLE"):
        return (
            getattr(actual_type, "name", None) == "role"
            and list(getattr(actual_type, "enums", ())) == ["ADMIN", "USER"]
        )
    if expected.startswith("TARGET_SOURCE_TYPE"):
        return (
            getattr(actual_type, "name", None) == "target_source_type"
            and list(getattr(actual_type, "enums", ())) == ["SCRAPED", "CUSTOM"]
        )
    return actual == expected.split(" NOT NULL", 1)[0].split(" DEFAULT", 1)[0]


def _count_incompatible_indexes(connection: Connection, tables: set[str]) -> int:
    inspector = inspect(connection)
    count = 0
    for statement in _INDEX_STATEMENTS:
        match = re.search(r"INDEX IF NOT EXISTS (\w+) ON (\w+) \(([^)]+)\)", statement)
        if match is None:
            continue
        index_name, table_name, column_list = match.groups()
        if table_name not in tables:
            continue
        expected_columns = [item.strip() for item in column_list.split(",")]
        existing = {
            item["name"]: list(item.get("column_names") or ())
            for item in inspector.get_indexes(table_name)
        }
        if index_name in existing:
            count += int(existing[index_name] != expected_columns)
    return count


def _count_schema_incompatibilities(connection: Connection, tables: set[str]) -> int:
    inspector = inspect(connection)
    count = int(_STATE_TABLE in tables)
    for table_name, (expected, expected_nonnull, expected_pk) in _MANIFEST.items():
        if table_name not in tables:
            continue
        actual_columns = {column["name"]: column for column in inspector.get_columns(table_name)}
        safely_addable = set(_SAFE_ADDITIONS.get(table_name, {}))
        count += len((set(expected) - set(actual_columns)) - safely_addable)
        actual_pk = set(inspector.get_pk_constraint(table_name).get("constrained_columns") or ())
        count += int(actual_pk != expected_pk)
        for column_name in (expected_nonnull & set(actual_columns)) - safely_addable:
            count += int(bool(actual_columns[column_name].get("nullable")))
        for column_name in set(expected) & set(actual_columns):
            count += int(
                not _type_is_compatible(
                    expected[column_name], actual_columns[column_name]["type"]
                )
            )
    return count + _count_incompatible_indexes(connection, tables)


def _count_orphans(connection: Connection, tables: set[str]) -> int:
    count = 0
    for statement in _CREATE_TABLES:
        child_table = _table_name(statement)
        if child_table not in tables:
            continue
        for child_column, parent_table, parent_column in re.findall(
            r"FOREIGN KEY\((\w+)\) REFERENCES (\w+) \((\w+)\)", statement
        ):
            if parent_table not in tables or not _has_columns(connection, child_table, (child_column,)):
                continue
            count += int(
                connection.execute(
                    text(
                        f'SELECT COUNT(*) FROM "{child_table}" child '
                        f'LEFT JOIN "{parent_table}" parent '
                        f'ON parent."{parent_column}" = child."{child_column}" '
                        f'WHERE child."{child_column}" IS NOT NULL '
                        f'AND parent."{parent_column}" IS NULL'
                    )
                ).scalar_one()
            )
    return count


def _count_null_ownership(connection: Connection, tables: set[str]) -> int:
    count = 0
    for table_name in _OWNERSHIP_TABLES:
        if table_name in tables and _has_columns(connection, table_name, ("user_id",)):
            count += int(
                connection.execute(
                    text(f'SELECT COUNT(*) FROM "{table_name}" WHERE user_id IS NULL')
                ).scalar_one()
            )
    return count


def _count_duplicates(connection: Connection, tables: set[str]) -> int:
    checks = (
        ("users", ("email",), "SELECT email FROM users GROUP BY email HAVING COUNT(*) > 1"),
        ("companies", ("name",), "SELECT lower(btrim(name)) FROM companies GROUP BY lower(btrim(name)) HAVING COUNT(*) > 1"),
        ("startup_information", ("name",), "SELECT lower(btrim(name)) FROM startup_information GROUP BY lower(btrim(name)) HAVING COUNT(*) > 1"),
        ("jobs", ("greenhouse_job_id",), "SELECT greenhouse_job_id FROM jobs GROUP BY greenhouse_job_id HAVING COUNT(*) > 1"),
        ("company_roles", ("company_id", "title"), "SELECT company_id, lower(btrim(title)) FROM company_roles GROUP BY company_id, lower(btrim(title)) HAVING COUNT(*) > 1"),
        ("company_selection_process", ("company_role_id", "round_number"), "SELECT company_role_id, round_number FROM company_selection_process GROUP BY company_role_id, round_number HAVING COUNT(*) > 1"),
        ("job_applications", ("user_id", "job_id", "source_type"), "SELECT user_id, job_id FROM job_applications WHERE user_id IS NOT NULL AND job_id IS NOT NULL AND lower(source_type) = 'scraped' GROUP BY user_id, job_id HAVING COUNT(*) > 1"),
        ("user_targets", ("user_id", "is_active"), "SELECT user_id FROM user_targets WHERE is_active IS TRUE GROUP BY user_id HAVING COUNT(*) > 1"),
    )
    return sum(
        _duplicate_groups(connection, query)
        for table_name, columns, query in checks
        if table_name in tables and _has_columns(connection, table_name, columns)
    )


def _count_inconsistent_references(connection: Connection, tables: set[str]) -> int:
    count = 0
    if "company_roles" in tables and _has_columns(connection, "company_roles", ("id", "company_id")):
        for table_name in ("job_applications", "user_targets", "mock_interviews", "assessment_attempts"):
            if table_name not in tables or not _has_columns(connection, table_name, ("company_id", "company_role_id")):
                continue
            count += int(
                connection.execute(
                    text(
                        f'SELECT COUNT(*) FROM "{table_name}" child '
                        'JOIN company_roles role ON role.id = child.company_role_id '
                        'WHERE child.company_role_id IS NOT NULL '
                        'AND (child.company_id IS NULL OR child.company_id <> role.company_id)'
                    )
                ).scalar_one()
            )
    if "job_applications" in tables and _has_columns(
        connection,
        "job_applications",
        ("source_type", "job_id", "custom_company_name", "custom_job_title"),
    ):
        count += int(
            connection.execute(
                text(
                    "SELECT COUNT(*) FROM job_applications WHERE "
                    "(lower(source_type) = 'scraped' AND job_id IS NULL) OR "
                    "(lower(source_type) = 'custom' AND "
                    "(job_id IS NOT NULL OR custom_company_name IS NULL "
                    "OR custom_job_title IS NULL)) OR "
                    "lower(source_type) NOT IN ('scraped', 'custom')"
                )
            ).scalar_one()
        )
    if "user_targets" in tables and _has_columns(connection, "user_targets", ("source_type", "job_id")):
        count += int(
            connection.execute(
                text(
                    "SELECT COUNT(*) FROM user_targets WHERE "
                    "(upper(source_type::text) = 'SCRAPED' AND job_id IS NULL) OR "
                    "(upper(source_type::text) = 'CUSTOM' AND job_id IS NOT NULL) OR "
                    "upper(source_type::text) NOT IN ('SCRAPED', 'CUSTOM')"
                )
            ).scalar_one()
        )
    return count


def preflight(connection: Connection) -> dict[str, int]:
    """Read only; report unsafe legacy shape/data without repairing anything."""
    if connection.dialect.name != "postgresql":
        raise MigrationSafetyError("Active schema baseline requires PostgreSQL")
    tables = set(inspect(connection).get_table_names())
    assessment = _empty_assessment()
    assessment["incompatible_legacy_schema_shapes"] = _count_schema_incompatibilities(connection, tables)
    if assessment["incompatible_legacy_schema_shapes"]:
        return assessment
    assessment["orphan_records"] = _count_orphans(connection, tables)
    assessment["null_ownership"] = _count_null_ownership(connection, tables)
    assessment["duplicate_records"] = _count_duplicates(connection, tables)
    assessment["inconsistent_references"] = _count_inconsistent_references(connection, tables)
    return assessment


def upgrade(connection: Connection) -> None:
    if connection.dialect.name != "postgresql":
        raise MigrationSafetyError("Active schema baseline requires PostgreSQL")
    before = set(inspect(connection).get_table_names())
    if _STATE_TABLE in before:
        raise MigrationSafetyError("Unledgered active schema baseline state exists")

    for statement in _CREATE_TYPES:
        connection.execute(text(statement))
    for statement in _CREATE_TABLES:
        connection.execute(text(re.sub(r"CREATE TABLE", "CREATE TABLE IF NOT EXISTS", statement, count=1)))

    inspector = inspect(connection)
    for table_name, additions in _SAFE_ADDITIONS.items():
        columns = {column["name"] for column in inspector.get_columns(table_name)}
        for column_name, definition in additions.items():
            if column_name not in columns:
                connection.execute(
                    text(f'ALTER TABLE "{table_name}" ADD COLUMN "{column_name}" {definition}')
                )
        inspector.clear_cache()

    connection.execute(text("ALTER TABLE job_applications ALTER COLUMN job_id DROP NOT NULL"))
    connection.execute(text("ALTER TABLE startup_information ALTER COLUMN open_positions DROP NOT NULL"))
    for statement in _INDEX_STATEMENTS:
        connection.execute(text(statement))

    fresh_tables = set(BASELINE_TABLES) - before
    for statement in _FRESH_UNIQUE_INDEXES:
        table_name = re.search(r" ON (\w+)", statement).group(1)  # type: ignore[union-attr]
        if table_name in fresh_tables:
            connection.execute(text(statement))

    connection.execute(
        text(
            f"""
            CREATE TABLE {_STATE_TABLE} (
                singleton BOOLEAN PRIMARY KEY DEFAULT TRUE CHECK (singleton),
                adopted_existing_schema BOOLEAN NOT NULL,
                preexisting_table_count INTEGER NOT NULL CHECK (preexisting_table_count >= 0),
                created_at TIMESTAMP WITH TIME ZONE NOT NULL
            )
            """
        )
    )
    preexisting_count = len(set(BASELINE_TABLES) & before)
    connection.execute(
        text(
            f"INSERT INTO {_STATE_TABLE} "
            "(singleton, adopted_existing_schema, preexisting_table_count, created_at) "
            "VALUES (TRUE, :adopted, :count, CURRENT_TIMESTAMP)"
        ),
        {"adopted": preexisting_count > 0, "count": preexisting_count},
    )


def downgrade(connection: Connection) -> None:
    tables = set(inspect(connection).get_table_names())
    if _STATE_TABLE not in tables:
        return
    adopted = bool(
        connection.execute(
            text(f"SELECT adopted_existing_schema FROM {_STATE_TABLE} WHERE singleton IS TRUE")
        ).scalar_one()
    )
    if adopted:
        raise MigrationSafetyError(
            "Baseline downgrade blocked because the migration adopted an existing schema"
        )
    if MIGRATION_OWNED_TABLES & tables:
        raise MigrationSafetyError(
            "Baseline downgrade blocked while dependent identity migrations remain"
        )
    populated = [
        table_name
        for table_name in BASELINE_TABLES
        if table_name in tables
        and int(connection.execute(text(f'SELECT COUNT(*) FROM "{table_name}"')).scalar_one())
    ]
    if populated:
        raise MigrationSafetyError(
            "Baseline downgrade blocked because active schema tables contain data"
        )
    connection.execute(text(f"DROP TABLE {_STATE_TABLE}"))
    for table_name in reversed(BASELINE_TABLES):
        if table_name in tables:
            connection.execute(text(f'DROP TABLE "{table_name}"'))
    connection.execute(text("DROP TYPE IF EXISTS target_source_type"))
    connection.execute(text("DROP TYPE IF EXISTS role"))
