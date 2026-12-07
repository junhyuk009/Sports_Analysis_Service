SELECT COUNT(*) AS total
FROM comments
WHERE target_type = %s AND target_id = %s;
