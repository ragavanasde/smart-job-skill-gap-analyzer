-- Phase 03-A2 privacy-safe identity preflight.
--
-- This file is intentionally guarded for the approved disposable PostgreSQL
-- identity only. It is read-only, returns counts/schema metadata, and never
-- returns emails, names, password hashes, token hashes, or credentials.
-- Production or historical-database execution requires separate approval and
-- a separately reviewed operational copy of these queries.

\set ON_ERROR_STOP on

BEGIN;
SET TRANSACTION READ ONLY;
SET LOCAL statement_timeout = '15s';
SET LOCAL lock_timeout = '2s';

-- Fail before assessment if this is not the approved disposable identity.
SELECT 1 / (
    (current_database() = 'sjsg_test_db' AND current_user = 'sjsg_test')::integer
) AS disposable_identity_guard;

-- Current core identity schema. No row values are selected.
SELECT table_name, column_name, data_type, udt_name, is_nullable,
       character_maximum_length
FROM information_schema.columns
WHERE table_schema = 'public'
  AND table_name IN (
      'users', 'refresh_tokens', 'password_reset_tokens',
      'admin_activity_logs', 'system_settings'
  )
ORDER BY table_name, ordinal_position;

SELECT tc.table_name, tc.constraint_name, tc.constraint_type,
       string_agg(kcu.column_name, ',' ORDER BY kcu.ordinal_position) AS columns
FROM information_schema.table_constraints AS tc
LEFT JOIN information_schema.key_column_usage AS kcu
  ON kcu.constraint_schema = tc.constraint_schema
 AND kcu.constraint_name = tc.constraint_name
 AND kcu.table_name = tc.table_name
WHERE tc.table_schema = 'public'
  AND tc.table_name IN (
      'users', 'refresh_tokens', 'password_reset_tokens',
      'admin_activity_logs', 'system_settings'
  )
GROUP BY tc.table_name, tc.constraint_name, tc.constraint_type
ORDER BY tc.table_name, tc.constraint_type, tc.constraint_name;

SELECT tablename, indexname, indexdef
FROM pg_indexes
WHERE schemaname = 'public'
  AND tablename IN (
      'users', 'refresh_tokens', 'password_reset_tokens',
      'admin_activity_logs', 'system_settings'
  )
ORDER BY tablename, indexname;

-- Email and account compatibility counts. PostgreSQL lower()/trim checks are a
-- screening approximation; A3 must use one reviewed application normalizer.
SELECT 'users_total' AS check_name, count(*)::bigint AS finding_count
FROM users
UNION ALL
SELECT 'nonpositive_user_ids', count(*) FROM users WHERE id <= 0
UNION ALL
SELECT 'blank_or_null_email', count(*)
FROM users WHERE email IS NULL OR btrim(email) = ''
UNION ALL
SELECT 'email_over_254_characters', count(*)
FROM users WHERE char_length(email) > 254
UNION ALL
SELECT 'email_edge_whitespace', count(*)
FROM users WHERE email ~ '(^[[:space:]])|([[:space:]]$)'
UNION ALL
SELECT 'email_not_current_shape', count(*)
FROM users
WHERE email !~ '^[^[:space:]@]+@[^[:space:]@]+\.[^[:space:]@]+$'
UNION ALL
SELECT 'incompatible_password_hashes', count(*)
FROM users
WHERE password_hash IS NULL
   OR password_hash !~ '^\$2[aby]\$(0[4-9]|[12][0-9]|3[01])\$[./A-Za-z0-9]{53}$'
UNION ALL
SELECT 'unexpected_role_values', count(*)
FROM users WHERE role::text NOT IN ('ADMIN', 'USER')
UNION ALL
SELECT 'null_required_account_timestamps', count(*)
FROM users WHERE created_at IS NULL OR updated_at IS NULL;

SELECT 'exact_email_duplicate_groups' AS check_name,
       count(*)::bigint AS group_count,
       coalesce(sum(group_size), 0)::bigint AS affected_rows
FROM (
    SELECT email, count(*) AS group_size
    FROM users
    GROUP BY email
    HAVING count(*) > 1
) AS groups
UNION ALL
SELECT 'case_insensitive_email_collision_groups', count(*),
       coalesce(sum(group_size), 0)::bigint
FROM (
    SELECT lower(email) AS comparison_key, count(*) AS group_size
    FROM users
    GROUP BY lower(email)
    HAVING count(*) > 1 AND count(DISTINCT email) > 1
) AS groups
UNION ALL
SELECT 'trim_lower_email_collision_groups', count(*),
       coalesce(sum(group_size), 0)::bigint
FROM (
    SELECT lower(btrim(email)) AS comparison_key, count(*) AS group_size
    FROM users
    GROUP BY lower(btrim(email))
    HAVING count(*) > 1 AND count(DISTINCT email) > 1
) AS groups;

SELECT role::text AS role_value, count(*)::bigint AS account_count
FROM users
GROUP BY role::text
ORDER BY role::text;

-- Refresh and recovery integrity. Digests are never selected.
SELECT 'refresh_duplicate_hash_groups' AS check_name, count(*)::bigint AS finding_count
FROM (
    SELECT token_hash FROM refresh_tokens GROUP BY token_hash HAVING count(*) > 1
) AS groups
UNION ALL
SELECT 'refresh_invalid_hash_shape', count(*)
FROM refresh_tokens
WHERE token_hash IS NULL OR token_hash !~ '^[0-9a-f]{64}$'
UNION ALL
SELECT 'refresh_invalid_lifetime', count(*)
FROM refresh_tokens WHERE expires_at <= created_at
UNION ALL
SELECT 'refresh_revoked_before_creation', count(*)
FROM refresh_tokens WHERE revoked_at IS NOT NULL AND revoked_at < created_at
UNION ALL
SELECT 'refresh_expired_but_not_revoked', count(*)
FROM refresh_tokens WHERE expires_at <= now() AND revoked_at IS NULL
UNION ALL
SELECT 'reset_duplicate_hash_groups', count(*)
FROM (
    SELECT token_hash FROM password_reset_tokens
    GROUP BY token_hash HAVING count(*) > 1
) AS groups
UNION ALL
SELECT 'reset_invalid_hash_shape', count(*)
FROM password_reset_tokens
WHERE token_hash IS NULL OR token_hash !~ '^[0-9a-f]{64}$'
UNION ALL
SELECT 'reset_invalid_lifetime', count(*)
FROM password_reset_tokens WHERE expires_at <= created_at
UNION ALL
SELECT 'reset_used_before_creation', count(*)
FROM password_reset_tokens WHERE used_at IS NOT NULL AND used_at < created_at
UNION ALL
SELECT 'multiple_live_reset_users', count(*)
FROM (
    SELECT user_id
    FROM password_reset_tokens
    WHERE used_at IS NULL AND expires_at > now()
    GROUP BY user_id
    HAVING count(*) > 1
) AS groups
UNION ALL
SELECT 'cross_type_digest_collisions', count(*)
FROM refresh_tokens AS r
JOIN password_reset_tokens AS p ON p.token_hash = r.token_hash;

-- Orphan checks cover every model-defined users.id foreign key. Nullable
-- ownership is reported separately where it may represent legacy data.
SELECT 'refresh_tokens.user_id' AS relationship, count(*)::bigint AS orphan_count
FROM refresh_tokens AS c LEFT JOIN users AS u ON u.id = c.user_id
WHERE u.id IS NULL
UNION ALL
SELECT 'password_reset_tokens.user_id', count(*)
FROM password_reset_tokens AS c LEFT JOIN users AS u ON u.id = c.user_id
WHERE u.id IS NULL
UNION ALL
SELECT 'admin_activity_logs.admin_user_id', count(*)
FROM admin_activity_logs AS c LEFT JOIN users AS u ON u.id = c.admin_user_id
WHERE c.admin_user_id IS NOT NULL AND u.id IS NULL
UNION ALL
SELECT 'system_settings.updated_by', count(*)
FROM system_settings AS c LEFT JOIN users AS u ON u.id = c.updated_by
WHERE c.updated_by IS NOT NULL AND u.id IS NULL
UNION ALL
SELECT 'career_progress.user_id', count(*)
FROM career_progress AS c LEFT JOIN users AS u ON u.id = c.user_id
WHERE u.id IS NULL
UNION ALL
SELECT 'career_goals.user_id', count(*)
FROM career_goals AS c LEFT JOIN users AS u ON u.id = c.user_id
WHERE u.id IS NULL
UNION ALL
SELECT 'user_gamification.user_id', count(*)
FROM user_gamification AS c LEFT JOIN users AS u ON u.id = c.user_id
WHERE u.id IS NULL
UNION ALL
SELECT 'user_badges.user_id', count(*)
FROM user_badges AS c LEFT JOIN users AS u ON u.id = c.user_id
WHERE u.id IS NULL
UNION ALL
SELECT 'achievements.user_id', count(*)
FROM achievements AS c LEFT JOIN users AS u ON u.id = c.user_id
WHERE u.id IS NULL
UNION ALL
SELECT 'gamification_events.user_id', count(*)
FROM gamification_events AS c LEFT JOIN users AS u ON u.id = c.user_id
WHERE u.id IS NULL
UNION ALL
SELECT 'job_applications.user_id', count(*)
FROM job_applications AS c LEFT JOIN users AS u ON u.id = c.user_id
WHERE c.user_id IS NOT NULL AND u.id IS NULL
UNION ALL
SELECT 'application_stage_history.changed_by_user_id', count(*)
FROM application_stage_history AS c
LEFT JOIN users AS u ON u.id = c.changed_by_user_id
WHERE u.id IS NULL
UNION ALL
SELECT 'learning_progress.user_id', count(*)
FROM learning_progress AS c LEFT JOIN users AS u ON u.id = c.user_id
WHERE u.id IS NULL
UNION ALL
SELECT 'mock_interviews.user_id', count(*)
FROM mock_interviews AS c LEFT JOIN users AS u ON u.id = c.user_id
WHERE u.id IS NULL
UNION ALL
SELECT 'assessment_attempts.user_id', count(*)
FROM assessment_attempts AS c LEFT JOIN users AS u ON u.id = c.user_id
WHERE u.id IS NULL
UNION ALL
SELECT 'coding_attempts.user_id', count(*)
FROM coding_attempts AS c LEFT JOIN users AS u ON u.id = c.user_id
WHERE u.id IS NULL
UNION ALL
SELECT 'resume_history.user_id', count(*)
FROM resume_history AS c LEFT JOIN users AS u ON u.id = c.user_id
WHERE c.user_id IS NOT NULL AND u.id IS NULL
UNION ALL
SELECT 'user_targets.user_id', count(*)
FROM user_targets AS c LEFT JOIN users AS u ON u.id = c.user_id
WHERE u.id IS NULL
ORDER BY relationship;

SELECT 'job_applications_without_owner' AS check_name,
       count(*)::bigint AS finding_count
FROM job_applications WHERE user_id IS NULL
UNION ALL
SELECT 'resume_history_without_owner', count(*)
FROM resume_history WHERE user_id IS NULL
UNION ALL
SELECT 'admin_logs_without_actor', count(*)
FROM admin_activity_logs WHERE admin_user_id IS NULL
UNION ALL
SELECT 'settings_without_updater', count(*)
FROM system_settings WHERE updated_by IS NULL;

-- Known legacy identity remnants are reported by name only. Their presence is
-- a migration blocker requiring review, never permission to drop them.
SELECT 'legacy_table' AS object_kind, table_name AS object_name
FROM information_schema.tables
WHERE table_schema = 'public'
  AND table_name IN ('email_verification_tokens', 'audit_logs')
UNION ALL
SELECT 'legacy_users_column', column_name
FROM information_schema.columns
WHERE table_schema = 'public'
  AND table_name = 'users'
  AND column_name IN (
      'provider', 'provider_id', 'avatar_url', 'email_verified', 'is_verified',
      'failed_login_attempts', 'locked_until'
  )
ORDER BY object_kind, object_name;

-- Broader name-only inventory catches unmodelled identity remnants without
-- selecting their contents. Current core token tables will appear by design.
SELECT 'candidate_identity_table' AS object_kind, table_name AS object_name
FROM information_schema.tables
WHERE table_schema = 'public'
  AND lower(table_name) ~ '(auth|identity|oauth|verification|mfa|session|token)'
UNION ALL
SELECT 'candidate_identity_column', table_name || '.' || column_name
FROM information_schema.columns
WHERE table_schema = 'public'
  AND lower(column_name) ~ '(oauth|provider|verified|verification|mfa|session|lockout|failed_login)'
ORDER BY object_kind, object_name;

ROLLBACK;
