-- Run by the owner of the database, never by the app. It can be run again at any time.
-- The app signs in as "proofapply_app", which can only see one student's rows at a time.

CREATE TABLE IF NOT EXISTS students (
    id uuid PRIMARY KEY,  -- A scrambled form of the GitHub ID, so we never keep the ID itself.
    login text NOT NULL,
    name text NOT NULL,
    emails text[] NOT NULL,
    repositories text[] NOT NULL
);

-- Not a part of "students": who deletes the account and comes back still has the same day.
CREATE TABLE IF NOT EXISTS days (
    student uuid PRIMARY KEY,
    today date NOT NULL DEFAULT current_date,
    runs integer NOT NULL DEFAULT 0,
    pictures integer NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS sessions (
    token bytea PRIMARY KEY,  -- Scrambled too. Reading this table does not let anyone in.
    student uuid NOT NULL REFERENCES students ON DELETE CASCADE,
    expires timestamptz NOT NULL
);

-- Kept after a student deletes their account, or they could start again with 3 more.
CREATE TABLE IF NOT EXISTS invites (
    code bytea PRIMARY KEY,  -- Scrambled.
    student uuid UNIQUE,
    remaining integer NOT NULL DEFAULT 3 CHECK (remaining BETWEEN 0 AND 3)
);

-- One row. All amounts are in millionths of a dollar.
CREATE TABLE IF NOT EXISTS purse (
    single boolean PRIMARY KEY DEFAULT true CHECK (single),
    most bigint NOT NULL,
    spent bigint NOT NULL DEFAULT 0 CHECK (spent >= 0)
);
INSERT INTO purse (most) VALUES (10000000) ON CONFLICT DO NOTHING;

CREATE TABLE IF NOT EXISTS applications (
    id text PRIMARY KEY,
    student uuid NOT NULL REFERENCES students ON DELETE CASCADE,
    created timestamptz NOT NULL DEFAULT now(),
    stage text NOT NULL,
    own_key boolean NOT NULL,
    counted boolean NOT NULL DEFAULT false,  -- One free application is deducted for it.
    reserved bigint NOT NULL DEFAULT 0
);
ALTER TABLE applications ADD COLUMN IF NOT EXISTS
    rewrites integer NOT NULL DEFAULT 0 CHECK (rewrites BETWEEN 0 AND 2);
CREATE INDEX IF NOT EXISTS applications_student ON applications (student, created);

-- Results of web searches about companies. They say nothing about who asked.
CREATE TABLE IF NOT EXISTS searches (
    query text PRIMARY KEY,
    saved timestamptz NOT NULL DEFAULT now(),
    pages text NOT NULL
);

CREATE OR REPLACE FUNCTION this_student() RETURNS uuid LANGUAGE sql STABLE
    RETURN nullif(current_setting('app.student', true), '')::uuid;

DO $$
DECLARE
    name text;
BEGIN
    FOREACH name IN ARRAY ARRAY['students', 'applications', 'checkpoints', 'checkpoint_blobs',
                                'checkpoint_writes']
    LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', name);
        EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', name);
        EXECUTE format('DROP POLICY IF EXISTS own_rows ON %I', name);
    END LOOP;
    CREATE POLICY own_rows ON students USING (id = this_student());
    CREATE POLICY own_rows ON applications USING (student = this_student());
    -- The rule for applications also counts inside these three.
    FOREACH name IN ARRAY ARRAY['checkpoints', 'checkpoint_blobs', 'checkpoint_writes']
    LOOP
        EXECUTE format('CREATE POLICY own_rows ON %I USING'
                       ' (thread_id IN (SELECT id FROM applications))', name);
        -- Whoever deletes a student or an application also deletes the work saved for it.
        EXECUTE format('ALTER TABLE %I DROP CONSTRAINT IF EXISTS of_application', name);
        EXECUTE format('ALTER TABLE %I ADD CONSTRAINT of_application FOREIGN KEY (thread_id)'
                       ' REFERENCES applications ON DELETE CASCADE', name);
    END LOOP;

    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'proofapply_app') THEN
        CREATE ROLE proofapply_app NOLOGIN;
    END IF;
END $$;

GRANT USAGE ON SCHEMA public TO proofapply_app;
GRANT SELECT, INSERT, UPDATE, DELETE
    ON students, applications, checkpoints, checkpoint_blobs, checkpoint_writes, searches
    TO proofapply_app;
GRANT SELECT, INSERT, DELETE ON sessions TO proofapply_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON days TO proofapply_app;
-- The app can use up invites and money, but never add any.
GRANT SELECT, UPDATE (student, remaining) ON invites TO proofapply_app;
GRANT SELECT, UPDATE (spent) ON purse TO proofapply_app;
