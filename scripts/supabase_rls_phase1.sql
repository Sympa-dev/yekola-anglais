-- ==============================================================================
-- YE KOLA-ANGLAIS — Phase 1 Supabase Auth Link & Row Level Security (RLS)
-- ==============================================================================
-- Run this SQL in your Supabase SQL Editor (or via psql against Supabase PG)
-- AFTER running Alembic migration 20261225_0001.
--
-- IMPORTANT SECURITY NOTE:
-- When FastAPI connects with a privileged PostgreSQL role (e.g. `postgres` or
-- Supabase `service_role`), RLS is BYPASSED by PostgreSQL. FastAPI MUST enforce
-- RBAC and resource ownership checks in every service/endpoint. RLS protects
-- direct client/PostgREST access (anon/authenticated roles).
-- ==============================================================================

-- 1. Link profiles.id to auth.users(id) ON DELETE CASCADE (idempotent)
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM pg_constraint
        WHERE conname = 'fk_profiles_auth_users'
    ) THEN
        ALTER TABLE public.profiles
            ADD CONSTRAINT fk_profiles_auth_users
            FOREIGN KEY (id) REFERENCES auth.users(id)
            ON DELETE CASCADE;
    END IF;
END $$;

-- 2. Optional trigger: auto-create profile row when a new Supabase user signs up
CREATE OR REPLACE FUNCTION public.handle_new_auth_user()
RETURNS TRIGGER
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
BEGIN
    INSERT INTO public.profiles (
        id,
        email,
        first_name,
        last_name,
        display_name,
        email_verified,
        preferred_language,
        notification_preferences,
        account_status,
        is_seller_verified,
        created_at,
        updated_at
    )
    VALUES (
        NEW.id,
        NEW.email,
        NEW.raw_user_meta_data ->> 'first_name',
        NEW.raw_user_meta_data ->> 'last_name',
        COALESCE(NEW.raw_user_meta_data ->> 'full_name', NEW.raw_user_meta_data ->> 'display_name'),
        (NEW.email_confirmed_at IS NOT NULL),
        COALESCE(NEW.raw_user_meta_data ->> 'preferred_language', 'fr'),
        '{"email_enabled": true, "marketing_enabled": false}'::jsonb,
        'ACTIVE',
        false,
        NOW(),
        NOW()
    )
    ON CONFLICT (id) DO NOTHING;

    -- Assign default LEARNER role if present
    INSERT INTO public.user_roles (id, user_id, role_id, created_at)
    SELECT gen_random_uuid(), NEW.id, r.id, NOW()
    FROM public.roles r
    WHERE r.code = 'LEARNER'
    ON CONFLICT (user_id, role_id) DO NOTHING;

    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS on_auth_user_created ON auth.users;
CREATE TRIGGER on_auth_user_created
    AFTER INSERT ON auth.users
    FOR EACH ROW EXECUTE FUNCTION public.handle_new_auth_user();

-- 3. Enable RLS on all Phase 1 tables
ALTER TABLE public.profiles ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.roles ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.permissions ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.role_permissions ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.user_roles ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.login_history ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.audit_logs ENABLE ROW LEVEL SECURITY;

-- 4. Helper function: check whether current authenticated user has a given role
CREATE OR REPLACE FUNCTION public.has_role(required_role TEXT)
RETURNS BOOLEAN
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = public
AS $$
    SELECT EXISTS (
        SELECT 1
        FROM public.user_roles ur
        JOIN public.roles r ON r.id = ur.role_id
        WHERE ur.user_id = auth.uid()
          AND r.code = required_role
    );
$$;

-- 5. Profiles policies
DROP POLICY IF EXISTS "profiles_select_own" ON public.profiles;
CREATE POLICY "profiles_select_own"
    ON public.profiles
    FOR SELECT
    TO authenticated
    USING (id = auth.uid() OR public.has_role('ADMIN') OR public.has_role('SUPER_ADMIN'));

DROP POLICY IF EXISTS "profiles_update_own" ON public.profiles;
CREATE POLICY "profiles_update_own"
    ON public.profiles
    FOR UPDATE
    TO authenticated
    USING (id = auth.uid())
    WITH CHECK (
        id = auth.uid()
        -- Prevent self-modification of protected flags via PostgREST
        AND account_status = (SELECT p.account_status FROM public.profiles p WHERE p.id = auth.uid())
        AND is_seller_verified = (SELECT p.is_seller_verified FROM public.profiles p WHERE p.id = auth.uid())
    );

-- 6. Roles & permissions catalog: read-only for authenticated users; writes denied
DROP POLICY IF EXISTS "roles_select_authenticated" ON public.roles;
CREATE POLICY "roles_select_authenticated"
    ON public.roles FOR SELECT TO authenticated USING (true);

DROP POLICY IF EXISTS "permissions_select_authenticated" ON public.permissions;
CREATE POLICY "permissions_select_authenticated"
    ON public.permissions FOR SELECT TO authenticated USING (true);

DROP POLICY IF EXISTS "role_permissions_select_authenticated" ON public.role_permissions;
CREATE POLICY "role_permissions_select_authenticated"
    ON public.role_permissions FOR SELECT TO authenticated USING (true);

-- 7. User roles: users can ONLY read their own roles; cannot self-assign or modify
DROP POLICY IF EXISTS "user_roles_select_own" ON public.user_roles;
CREATE POLICY "user_roles_select_own"
    ON public.user_roles
    FOR SELECT
    TO authenticated
    USING (user_id = auth.uid() OR public.has_role('ADMIN') OR public.has_role('SUPER_ADMIN'));

-- 8. Login history: users can read ONLY their own login history
DROP POLICY IF EXISTS "login_history_select_own" ON public.login_history;
CREATE POLICY "login_history_select_own"
    ON public.login_history
    FOR SELECT
    TO authenticated
    USING (user_id = auth.uid() OR public.has_role('ADMIN') OR public.has_role('SUPER_ADMIN'));

-- 9. Audit logs: strictly ADMIN / SUPER_ADMIN read-only; no client writes
DROP POLICY IF EXISTS "audit_logs_select_admin" ON public.audit_logs;
CREATE POLICY "audit_logs_select_admin"
    ON public.audit_logs
    FOR SELECT
    TO authenticated
    USING (public.has_role('ADMIN') OR public.has_role('SUPER_ADMIN'));

