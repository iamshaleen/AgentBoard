-- Run with an operator role and the intended Collective-only schema first in search_path.
-- Set login passwords through the operator's secret process. This script does not set secrets.
-- Stop application traffic before transferring an existing schema. Use a dedicated database
-- or schema and verify the backup and selected search_path before executing this file.
-- Configure the runtime and migrator logins to select the same schema as current_schema().
-- In a separate operator process, set COLLECTIVE_MIGRATION_DATABASE_URL to the migrator URL
-- and run python -m agents_collective.admin db-upgrade to grant the current runtime permissions.
-- Start the app with the runtime URL and COLLECTIVE_ENFORCE_DB_ROLES=true. Readiness should
-- report postgresql_restricted. The checkpoint and maintenance roles are reserved without access.
BEGIN;

DO $bootstrap$
DECLARE
    target_schema text := current_schema();
    item record;
BEGIN
    IF target_schema IS NULL OR target_schema IN ('information_schema', 'pg_catalog')
        OR target_schema LIKE 'pg\_%' ESCAPE '\' THEN
        RAISE EXCEPTION 'Select a dedicated Collective schema before running bootstrap';
    END IF;

    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'collective_owner') THEN
        CREATE ROLE collective_owner NOLOGIN;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'collective_migrator') THEN
        CREATE ROLE collective_migrator LOGIN NOINHERIT;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'collective_runtime') THEN
        CREATE ROLE collective_runtime LOGIN NOINHERIT;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'collective_checkpoint') THEN
        CREATE ROLE collective_checkpoint NOLOGIN NOINHERIT;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'collective_maintenance') THEN
        CREATE ROLE collective_maintenance NOLOGIN NOINHERIT;
    END IF;

    ALTER ROLE collective_owner NOLOGIN NOSUPERUSER NOCREATEROLE NOCREATEDB NOREPLICATION NOBYPASSRLS;
    ALTER ROLE collective_migrator LOGIN NOINHERIT NOSUPERUSER NOCREATEROLE NOCREATEDB NOREPLICATION NOBYPASSRLS;
    ALTER ROLE collective_runtime LOGIN NOINHERIT NOSUPERUSER NOCREATEROLE NOCREATEDB NOREPLICATION NOBYPASSRLS;
    ALTER ROLE collective_checkpoint NOLOGIN NOINHERIT NOSUPERUSER NOCREATEROLE NOCREATEDB NOREPLICATION NOBYPASSRLS;
    ALTER ROLE collective_maintenance NOLOGIN NOINHERIT NOSUPERUSER NOCREATEROLE NOCREATEDB NOREPLICATION NOBYPASSRLS;
    REVOKE collective_owner FROM collective_runtime, collective_checkpoint, collective_maintenance;
    REVOKE collective_owner FROM collective_migrator;
    GRANT collective_owner TO collective_migrator;
    EXECUTE format('ALTER SCHEMA %I OWNER TO collective_owner', target_schema);
    EXECUTE format(
        'REVOKE ALL ON SCHEMA %I FROM PUBLIC, collective_runtime, collective_migrator, collective_checkpoint, collective_maintenance',
        target_schema
    );
    EXECUTE format('GRANT USAGE ON SCHEMA %I TO collective_runtime, collective_migrator', target_schema);
    -- PostgreSQL enables PUBLIC EXECUTE by default for new routines.
    ALTER DEFAULT PRIVILEGES FOR ROLE collective_owner REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC;
    EXECUTE format(
        'ALTER DEFAULT PRIVILEGES FOR ROLE collective_owner IN SCHEMA %I REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC',
        target_schema
    );

    FOR item IN
        SELECT c.relname FROM pg_class c
        WHERE c.relnamespace = target_schema::regnamespace AND c.relkind = 'r'
          AND (left(c.relname, 3) = 'ac_' OR c.relname = 'alembic_version')
    LOOP
        EXECUTE format('ALTER TABLE %I.%I OWNER TO collective_owner', target_schema, item.relname);
        EXECUTE format(
            'REVOKE ALL ON TABLE %I.%I FROM PUBLIC, collective_runtime, collective_migrator, collective_checkpoint, collective_maintenance',
            target_schema, item.relname
        );
        IF item.relname IN ('ac_audit', 'alembic_version') THEN
            EXECUTE format(
                'REVOKE ALL (%s) ON TABLE %I.%I FROM PUBLIC, collective_runtime, collective_migrator, collective_checkpoint, collective_maintenance',
                (SELECT string_agg(quote_ident(attname), ', ' ORDER BY attnum)
                 FROM pg_attribute
                 WHERE attrelid = to_regclass(format('%I.%I', target_schema, item.relname))
                   AND attnum > 0 AND NOT attisdropped),
                target_schema, item.relname
            );
        END IF;
    END LOOP;
    FOR item IN
        SELECT c.relname FROM pg_class c
        WHERE c.relnamespace = target_schema::regnamespace AND c.relkind = 'S'
          AND left(c.relname, 3) = 'ac_'
    LOOP
        EXECUTE format('ALTER SEQUENCE %I.%I OWNER TO collective_owner', target_schema, item.relname);
        EXECUTE format(
            'REVOKE ALL ON SEQUENCE %I.%I FROM PUBLIC, collective_runtime, collective_migrator, collective_checkpoint, collective_maintenance',
            target_schema, item.relname
        );
    END LOOP;
    FOR item IN
        SELECT p.proname, pg_get_function_identity_arguments(p.oid) AS args
        FROM pg_proc p
        WHERE p.pronamespace = target_schema::regnamespace AND left(p.proname, 3) = 'ac_'
          AND p.prokind = 'f'
    LOOP
        EXECUTE format(
            'ALTER FUNCTION %I.%I(%s) OWNER TO collective_owner', target_schema, item.proname, item.args
        );
        EXECUTE format(
            'REVOKE ALL ON FUNCTION %I.%I(%s) FROM PUBLIC, collective_runtime, collective_migrator, collective_checkpoint, collective_maintenance',
            target_schema, item.proname, item.args
        );
    END LOOP;
END
$bootstrap$;
COMMIT;
