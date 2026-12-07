-- Schema checkpoint for the current staging release. Extend when CMS content lands.
DO $$
BEGIN
  IF NOT EXISTS (SELECT FROM django_migrations WHERE app = 'users' AND name = '0005_customuser_users_customuser_valid_role') THEN
    RAISE EXCEPTION 'Expected users migration is missing';
  END IF;
  PERFORM 1 FROM public.users LIMIT 1;
END $$;
