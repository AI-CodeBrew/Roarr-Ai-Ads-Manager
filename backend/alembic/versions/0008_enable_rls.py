"""Enable RLS and revoke Supabase anon/authenticated table access.

Roarr talks to Postgres with the DB owner (pooler), which bypasses RLS.
PostgREST roles (anon / authenticated) must not read or write app tables.
No permissive policies are added — API access stays denied.

Revision ID: 0008
Revises: 0007
Create Date: 2026-11-14
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Enable RLS on every public table (app + LangGraph). No policies → deny for non-owners.
    op.execute(
        """
        DO $$
        DECLARE r record;
        BEGIN
          FOR r IN
            SELECT c.relname AS tablename
            FROM pg_class c
            JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE n.nspname = 'public' AND c.relkind = 'r' AND NOT c.relrowsecurity
          LOOP
            EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY', r.tablename);
          END LOOP;
        END $$;
        """
    )
    # Strip default Supabase grants that expose tables through the Data API.
    op.execute(
        """
        DO $$
        DECLARE r record;
        BEGIN
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon')
             AND EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
            FOR r IN SELECT tablename FROM pg_tables WHERE schemaname = 'public'
            LOOP
              EXECUTE format(
                'REVOKE ALL ON TABLE public.%I FROM anon, authenticated',
                r.tablename
              );
            END LOOP;
            FOR r IN
              SELECT sequence_name FROM information_schema.sequences
              WHERE sequence_schema = 'public'
            LOOP
              EXECUTE format(
                'REVOKE ALL ON SEQUENCE public.%I FROM anon, authenticated',
                r.sequence_name
              );
            END LOOP;
          END IF;
        END $$;
        """
    )


def downgrade() -> None:
    op.execute(
        """
        DO $$
        DECLARE r record;
        BEGIN
          FOR r IN
            SELECT c.relname AS tablename
            FROM pg_class c
            JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE n.nspname = 'public' AND c.relkind = 'r' AND c.relrowsecurity
          LOOP
            EXECUTE format('ALTER TABLE public.%I DISABLE ROW LEVEL SECURITY', r.tablename);
          END LOOP;
        END $$;
        """
    )
