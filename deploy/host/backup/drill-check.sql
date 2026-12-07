DO $$
DECLARE bodies text[];
BEGIN
  SELECT array_agg(r.body ORDER BY r.id) INTO bodies
    FROM backup_drill.revision r
    JOIN backup_drill.draft d ON d.id = r.draft_id
    JOIN backup_drill.author a ON a.id = d.author_id
   WHERE d.id = 7 AND a.id = 42;
  IF bodies IS DISTINCT FROM ARRAY['first draft','edited draft'] THEN
    RAISE EXCEPTION 'Draft, revision history or author link failed restore validation';
  END IF;
END $$;
