-- 오래된 기록 자동 삭제
DELETE FROM search_history
WHERE user_id = %s
AND search_id NOT IN (
    SELECT search_id
    FROM search_history
    WHERE user_id = %s
    ORDER BY created_at DESC, search_id DESC
    LIMIT 9
);