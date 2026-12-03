-- 오래된 기록 자동 삭제
DELETE FROM search_history
WHERE user_id = %s
AND id NOT IN (
    SELECT id
    FROM search_history
    WHERE user_id = %s
    ORDER BY created_at DESC, id DESC
    LIMIT 5
);