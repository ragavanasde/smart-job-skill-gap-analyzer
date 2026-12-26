"""Add legal employer tenants, memberships, and immutable organization evidence."""

from __future__ import annotations

from sqlalchemy import Connection, inspect, text

from app.db.migrations.runner_types import MigrationSafetyError


VERSION = "20261214_01_employer_organization_foundation"
DESCRIPTION = "Add employer organization identity and tenant integrity foundation"

_TABLES = (
    "organizations",
    "organization_legal_identifiers",
    "organization_memberships",
    "organization_invitations",
    "organization_verification_events",
    "organization_audit_events",
)
_LEGACY_TABLES = (
    "employer_organizations",
    "employer_memberships",
    "organization_members",
    "recruiter_organizations",
)
_OWNER_FUNCTION = "enforce_organization_active_owner"
_IMMUTABLE_FUNCTION = "enforce_organization_evidence_immutable"
_PRESERVE_FUNCTION = "enforce_organization_identity_preserved"


def _assessment() -> dict[str, int]:
    return {
        "incompatible_schema": 0,
        "existing_r9_objects": 0,
        "conflicting_r9_routines": 0,
        "unsupported_legacy_organization_artifacts": 0,
        "invalid_identity_rows": 0,
    }


def _required_schema(connection: Connection) -> bool:
    inspector = inspect(connection)
    tables = set(inspector.get_table_names())
    if not {"users", "companies", "jobs", "job_sources", "job_versions"} <= tables:
        return False
    user_columns = {item["name"] for item in inspector.get_columns("users")}
    return {"id", "role", "is_active", "security_version"} <= user_columns


def _routine_count(connection: Connection) -> int:
    return int(
        connection.execute(
            text(
                "SELECT COUNT(*) FROM pg_proc procedure "
                "JOIN pg_namespace namespace ON namespace.oid = procedure.pronamespace "
                "WHERE namespace.nspname = current_schema() "
                "AND procedure.proname IN "
                "(:owner_function, :immutable_function, :preserve_function)"
            ),
            {
                "owner_function": _OWNER_FUNCTION,
                "immutable_function": _IMMUTABLE_FUNCTION,
                "preserve_function": _PRESERVE_FUNCTION,
            },
        ).scalar_one()
    )


def preflight(connection: Connection) -> dict[str, int]:
    """Reject conflicting tenant artifacts without inferring any organization."""
    if connection.dialect.name != "postgresql":
        raise MigrationSafetyError("R9.1 organization migration requires PostgreSQL")
    result = _assessment()
    if not _required_schema(connection):
        result["incompatible_schema"] = 1
        return result

    tables = set(inspect(connection).get_table_names())
    result["existing_r9_objects"] = len(tables & set(_TABLES))
    result["conflicting_r9_routines"] = _routine_count(connection)
    result["unsupported_legacy_organization_artifacts"] = len(
        tables & set(_LEGACY_TABLES)
    )
    result["invalid_identity_rows"] = int(
        connection.execute(
            text(
                "SELECT COUNT(*) FROM users WHERE id <= 0 OR security_version < 0 "
                "OR role::text NOT IN ('ADMIN', 'USER')"
            )
        ).scalar_one()
    )
    return result


def _lock_and_assert_clean(connection: Connection) -> None:
    connection.execute(text("LOCK TABLE users IN SHARE ROW EXCLUSIVE MODE"))
    assessment = preflight(connection)
    if any(assessment.values()):
        categories = ", ".join(key for key, value in assessment.items() if value)
        raise MigrationSafetyError(
            f"R9.1 organization migration blocked after lock: {categories}"
        )


def upgrade(connection: Connection) -> None:
    if connection.dialect.name != "postgresql":
        raise MigrationSafetyError("R9.1 organization migration requires PostgreSQL")
    _lock_and_assert_clean(connection)

    statements = (
        """
        CREATE TABLE organizations (
            id BIGSERIAL PRIMARY KEY,
            public_id UUID NOT NULL,
            legal_name VARCHAR(200) NOT NULL,
            display_name VARCHAR(200) NOT NULL,
            jurisdiction VARCHAR(2) NOT NULL,
            entity_type VARCHAR(50) NOT NULL,
            lifecycle_status VARCHAR(20) NOT NULL DEFAULT 'DRAFT',
            verification_status VARCHAR(20) NOT NULL DEFAULT 'UNVERIFIED',
            created_by_user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
            lifecycle_changed_at TIMESTAMP WITH TIME ZONE NOT NULL,
            verification_changed_at TIMESTAMP WITH TIME ZONE NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            updated_at TIMESTAMP WITH TIME ZONE NOT NULL,
            CONSTRAINT uq_organizations_public_id UNIQUE (public_id),
            CONSTRAINT ck_r91_organizations_names CHECK (
                btrim(legal_name) <> '' AND legal_name = btrim(legal_name) AND
                btrim(display_name) <> '' AND display_name = btrim(display_name)
            ),
            CONSTRAINT ck_r91_organizations_jurisdiction CHECK (
                jurisdiction = upper(btrim(jurisdiction)) AND
                jurisdiction ~ '^[A-Z]{2}$'
            ),
            CONSTRAINT ck_r91_organizations_entity_type CHECK (
                entity_type = upper(btrim(entity_type)) AND
                entity_type ~ '^[A-Z][A-Z0-9_]{1,49}$'
            ),
            CONSTRAINT ck_r91_organizations_lifecycle CHECK (
                lifecycle_status IN ('DRAFT', 'ACTIVE', 'SUSPENDED', 'CLOSED')
            ),
            CONSTRAINT ck_r91_organizations_verification CHECK (
                verification_status IN
                ('UNVERIFIED', 'PENDING', 'VERIFIED', 'REJECTED', 'EXPIRED', 'REVOKED')
            ),
            CONSTRAINT ck_r91_organizations_time CHECK (
                updated_at >= created_at AND lifecycle_changed_at >= created_at AND
                verification_changed_at >= created_at
            )
        )
        """,
        """
        CREATE TABLE organization_legal_identifiers (
            id BIGSERIAL PRIMARY KEY,
            organization_id BIGINT NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
            jurisdiction VARCHAR(2) NOT NULL,
            identifier_type VARCHAR(40) NOT NULL,
            normalized_value VARCHAR(100) NOT NULL,
            masked_value VARCHAR(100) NOT NULL,
            is_primary BOOLEAN NOT NULL DEFAULT FALSE,
            created_by_user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            CONSTRAINT uq_org_legal_identifiers_exact UNIQUE
                (jurisdiction, identifier_type, normalized_value),
            CONSTRAINT uq_org_legal_identifiers_org_id UNIQUE (organization_id, id),
            CONSTRAINT ck_r91_org_legal_identifiers_jurisdiction CHECK (
                jurisdiction = upper(btrim(jurisdiction)) AND
                jurisdiction ~ '^[A-Z]{2}$'
            ),
            CONSTRAINT ck_r91_org_legal_identifiers_type CHECK (
                identifier_type = upper(btrim(identifier_type)) AND
                identifier_type ~ '^[A-Z][A-Z0-9_]{1,39}$'
            ),
            CONSTRAINT ck_r91_org_legal_identifiers_value CHECK (
                normalized_value = upper(btrim(normalized_value)) AND
                normalized_value ~ '^[A-Z0-9][A-Z0-9._/-]{1,99}$'
            ),
            CONSTRAINT ck_r91_org_legal_identifiers_masked CHECK (
                btrim(masked_value) <> '' AND masked_value = btrim(masked_value)
            )
        )
        """,
        """
        CREATE TABLE organization_memberships (
            id BIGSERIAL PRIMARY KEY,
            organization_id BIGINT NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
            role VARCHAR(20) NOT NULL,
            status VARCHAR(20) NOT NULL DEFAULT 'ACTIVE',
            created_by_user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
            joined_at TIMESTAMP WITH TIME ZONE NOT NULL,
            suspended_at TIMESTAMP WITH TIME ZONE,
            removed_at TIMESTAMP WITH TIME ZONE,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            updated_at TIMESTAMP WITH TIME ZONE NOT NULL,
            CONSTRAINT uq_org_memberships_org_user UNIQUE (organization_id, user_id),
            CONSTRAINT uq_org_memberships_org_id UNIQUE (organization_id, id),
            CONSTRAINT uq_org_memberships_org_id_user UNIQUE
                (organization_id, id, user_id),
            CONSTRAINT ck_r91_org_memberships_role CHECK (
                role IN ('OWNER', 'ADMIN', 'RECRUITER', 'VIEWER')
            ),
            CONSTRAINT ck_r91_org_memberships_status CHECK (
                status IN ('ACTIVE', 'SUSPENDED', 'REMOVED')
            ),
            CONSTRAINT ck_r91_org_memberships_lifecycle CHECK (
                (status = 'ACTIVE' AND suspended_at IS NULL AND removed_at IS NULL) OR
                (status = 'SUSPENDED' AND suspended_at IS NOT NULL AND removed_at IS NULL) OR
                (status = 'REMOVED' AND removed_at IS NOT NULL)
            ),
            CONSTRAINT ck_r91_org_memberships_time CHECK (
                updated_at >= created_at AND joined_at >= created_at AND
                (suspended_at IS NULL OR suspended_at >= joined_at) AND
                (removed_at IS NULL OR removed_at >= joined_at)
            )
        )
        """,
        """
        CREATE TABLE organization_invitations (
            id BIGSERIAL PRIMARY KEY,
            organization_id BIGINT NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
            normalized_email VARCHAR(254) NOT NULL,
            role VARCHAR(20) NOT NULL,
            token_digest VARCHAR(64) NOT NULL,
            invited_by_user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
            expires_at TIMESTAMP WITH TIME ZONE NOT NULL,
            accepted_at TIMESTAMP WITH TIME ZONE,
            accepted_by_user_id INTEGER,
            accepted_membership_id BIGINT,
            revoked_at TIMESTAMP WITH TIME ZONE,
            created_at TIMESTAMP WITH TIME ZONE NOT NULL,
            CONSTRAINT uq_org_invitations_token_digest UNIQUE (token_digest),
            CONSTRAINT fk_org_invitations_accepted_membership FOREIGN KEY
                (organization_id, accepted_membership_id, accepted_by_user_id)
                REFERENCES organization_memberships (organization_id, id, user_id)
                ON DELETE RESTRICT,
            CONSTRAINT ck_r91_org_invitations_email CHECK (
                normalized_email = lower(btrim(normalized_email)) AND
                position('@' in normalized_email) > 1
            ),
            CONSTRAINT ck_r91_org_invitations_role CHECK (
                role IN ('ADMIN', 'RECRUITER', 'VIEWER')
            ),
            CONSTRAINT ck_r91_org_invitations_digest CHECK (
                token_digest ~ '^[0-9a-f]{64}$'
            ),
            CONSTRAINT ck_r91_org_invitations_lifecycle CHECK (
                expires_at > created_at AND
                ((accepted_at IS NULL AND accepted_by_user_id IS NULL AND
                  accepted_membership_id IS NULL) OR
                 (accepted_at IS NOT NULL AND accepted_by_user_id IS NOT NULL AND
                  accepted_membership_id IS NOT NULL AND accepted_at >= created_at AND
                  accepted_at <= expires_at)) AND
                NOT (accepted_at IS NOT NULL AND revoked_at IS NOT NULL) AND
                (revoked_at IS NULL OR revoked_at >= created_at)
            )
        )
        """,
        """
        CREATE TABLE organization_verification_events (
            id BIGSERIAL PRIMARY KEY,
            organization_id BIGINT NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
            legal_identifier_id BIGINT,
            actor_user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
            event_type VARCHAR(20) NOT NULL,
            from_status VARCHAR(20) NOT NULL,
            to_status VARCHAR(20) NOT NULL,
            source_type VARCHAR(20) NOT NULL,
            reason_code VARCHAR(80),
            redacted_metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
            occurred_at TIMESTAMP WITH TIME ZONE NOT NULL,
            CONSTRAINT fk_org_verification_events_identifier FOREIGN KEY
                (organization_id, legal_identifier_id)
                REFERENCES organization_legal_identifiers (organization_id, id)
                ON DELETE RESTRICT,
            CONSTRAINT ck_r91_org_verification_events_type CHECK (
                event_type IN ('SUBMITTED', 'APPROVED', 'REJECTED', 'EXPIRED', 'REVOKED')
            ),
            CONSTRAINT ck_r91_org_verification_events_transition CHECK (
                from_status IN
                ('UNVERIFIED', 'PENDING', 'VERIFIED', 'REJECTED', 'EXPIRED', 'REVOKED') AND
                to_status IN
                ('UNVERIFIED', 'PENDING', 'VERIFIED', 'REJECTED', 'EXPIRED', 'REVOKED') AND
                from_status <> to_status
            ),
            CONSTRAINT ck_r91_org_verification_events_source CHECK (
                source_type IN ('MANUAL', 'PROVIDER', 'SYSTEM')
            ),
            CONSTRAINT ck_r91_org_verification_events_reason CHECK (
                reason_code IS NULL OR
                (btrim(reason_code) <> '' AND reason_code = btrim(reason_code))
            ),
            CONSTRAINT ck_r91_org_verification_events_metadata CHECK (
                jsonb_typeof(redacted_metadata) = 'object' AND
                octet_length(redacted_metadata::text) <= 8192
            )
        )
        """,
        """
        CREATE TABLE organization_audit_events (
            id BIGSERIAL PRIMARY KEY,
            organization_id BIGINT NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
            actor_user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
            subject_membership_id BIGINT,
            subject_user_id INTEGER,
            event_type VARCHAR(80) NOT NULL,
            outcome VARCHAR(20) NOT NULL,
            redacted_metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
            occurred_at TIMESTAMP WITH TIME ZONE NOT NULL,
            CONSTRAINT fk_org_audit_events_subject_membership FOREIGN KEY
                (organization_id, subject_membership_id, subject_user_id)
                REFERENCES organization_memberships (organization_id, id, user_id)
                ON DELETE RESTRICT,
            CONSTRAINT ck_r91_org_audit_events_type CHECK (
                btrim(event_type) <> '' AND event_type = btrim(event_type)
            ),
            CONSTRAINT ck_r91_org_audit_events_outcome CHECK (
                outcome IN ('SUCCESS', 'DENIED', 'FAILURE')
            ),
            CONSTRAINT ck_r91_org_audit_events_subject CHECK (
                (subject_membership_id IS NULL AND subject_user_id IS NULL) OR
                (subject_membership_id IS NOT NULL AND subject_user_id IS NOT NULL)
            ),
            CONSTRAINT ck_r91_org_audit_events_metadata CHECK (
                jsonb_typeof(redacted_metadata) = 'object' AND
                octet_length(redacted_metadata::text) <= 8192
            )
        )
        """,
    )
    for statement in statements:
        connection.execute(text(statement))

    indexes = (
        "CREATE INDEX ix_organizations_lifecycle_verification "
        "ON organizations (lifecycle_status, verification_status)",
        "CREATE INDEX ix_org_legal_identifiers_org "
        "ON organization_legal_identifiers (organization_id)",
        "CREATE UNIQUE INDEX uq_org_legal_identifiers_primary "
        "ON organization_legal_identifiers (organization_id) WHERE is_primary IS TRUE",
        "CREATE INDEX ix_org_memberships_user_status "
        "ON organization_memberships (user_id, status)",
        "CREATE INDEX ix_org_memberships_org_role_status "
        "ON organization_memberships (organization_id, role, status)",
        "CREATE INDEX ix_org_invitations_org_expires "
        "ON organization_invitations (organization_id, expires_at)",
        "CREATE UNIQUE INDEX uq_org_invitations_live_email "
        "ON organization_invitations (organization_id, normalized_email) "
        "WHERE accepted_at IS NULL AND revoked_at IS NULL",
        "CREATE INDEX ix_org_verification_events_org_time "
        "ON organization_verification_events (organization_id, occurred_at DESC)",
        "CREATE INDEX ix_org_audit_events_org_time "
        "ON organization_audit_events (organization_id, occurred_at DESC)",
    )
    for statement in indexes:
        connection.execute(text(statement))

    connection.execute(
        text(
            f"""
            CREATE FUNCTION {_OWNER_FUNCTION}() RETURNS trigger
            LANGUAGE plpgsql AS $$
            DECLARE
                organization_key BIGINT;
            BEGIN
                IF TG_TABLE_NAME = 'organizations' THEN
                    organization_key := NEW.id;
                ELSIF TG_OP = 'DELETE' THEN
                    organization_key := OLD.organization_id;
                ELSE
                    organization_key := NEW.organization_id;
                END IF;
                IF EXISTS (SELECT 1 FROM organizations WHERE id = organization_key)
                   AND NOT EXISTS (
                       SELECT 1 FROM organization_memberships
                       WHERE organization_id = organization_key
                         AND role = 'OWNER' AND status = 'ACTIVE'
                   ) THEN
                    RAISE EXCEPTION 'organization requires an active owner'
                        USING ERRCODE = '23514';
                END IF;
                IF TG_OP = 'DELETE' THEN
                    RETURN OLD;
                END IF;
                RETURN NEW;
            END;
            $$
            """
        )
    )
    connection.execute(
        text(
            "CREATE CONSTRAINT TRIGGER trg_organizations_require_active_owner "
            "AFTER INSERT OR UPDATE ON organizations DEFERRABLE INITIALLY DEFERRED "
            f"FOR EACH ROW EXECUTE FUNCTION {_OWNER_FUNCTION}()"
        )
    )
    connection.execute(
        text(
            "CREATE CONSTRAINT TRIGGER trg_org_memberships_require_active_owner "
            "AFTER INSERT OR UPDATE OR DELETE ON organization_memberships "
            "DEFERRABLE INITIALLY DEFERRED "
            f"FOR EACH ROW EXECUTE FUNCTION {_OWNER_FUNCTION}()"
        )
    )
    connection.execute(
        text(
            f"""
            CREATE FUNCTION {_IMMUTABLE_FUNCTION}() RETURNS trigger
            LANGUAGE plpgsql AS $$
            BEGIN
                RAISE EXCEPTION 'organization evidence rows are immutable'
                    USING ERRCODE = '55000';
            END;
            $$
            """
        )
    )
    connection.execute(
        text(
            f"""
            CREATE FUNCTION {_PRESERVE_FUNCTION}() RETURNS trigger
            LANGUAGE plpgsql AS $$
            BEGIN
                RAISE EXCEPTION 'organization identity history must be preserved'
                    USING ERRCODE = '55000';
            END;
            $$
            """
        )
    )
    for table_name, operations in (
        ("organizations", "DELETE"),
        ("organization_legal_identifiers", "UPDATE OR DELETE"),
        ("organization_memberships", "DELETE"),
    ):
        connection.execute(
            text(
                f"CREATE TRIGGER trg_{table_name}_preserve "
                f"BEFORE {operations} ON {table_name} FOR EACH ROW "
                f"EXECUTE FUNCTION {_PRESERVE_FUNCTION}()"
            )
        )
    for table_name in (
        "organization_verification_events",
        "organization_audit_events",
    ):
        connection.execute(
            text(
                f"CREATE TRIGGER trg_{table_name}_immutable "
                f"BEFORE UPDATE OR DELETE ON {table_name} FOR EACH ROW "
                f"EXECUTE FUNCTION {_IMMUTABLE_FUNCTION}()"
            )
        )


def downgrade(connection: Connection) -> None:
    if connection.dialect.name != "postgresql":
        raise MigrationSafetyError("R9.1 organization migration requires PostgreSQL")
    tables = set(inspect(connection).get_table_names())
    if not set(_TABLES) <= tables:
        raise MigrationSafetyError(
            "R9.1 downgrade blocked by incomplete organization schema"
        )
    connection.execute(text("LOCK TABLE organizations IN SHARE ROW EXCLUSIVE MODE"))
    populated = sum(
        int(connection.execute(text(f'SELECT COUNT(*) FROM "{table_name}"')).scalar_one())
        for table_name in _TABLES
    )
    if populated:
        raise MigrationSafetyError(
            "R9.1 downgrade blocked because organization tenant evidence exists"
        )

    connection.execute(text("DROP TABLE organization_audit_events"))
    connection.execute(text("DROP TABLE organization_verification_events"))
    connection.execute(text("DROP TABLE organization_invitations"))
    connection.execute(text("DROP TABLE organization_memberships"))
    connection.execute(text("DROP TABLE organization_legal_identifiers"))
    connection.execute(text("DROP TABLE organizations"))
    connection.execute(text(f"DROP FUNCTION {_IMMUTABLE_FUNCTION}()"))
    connection.execute(text(f"DROP FUNCTION {_PRESERVE_FUNCTION}()"))
    connection.execute(text(f"DROP FUNCTION {_OWNER_FUNCTION}()"))
