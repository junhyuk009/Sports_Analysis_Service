-- 특정 사용자의 AI 검색 기록 조회
-- 파라미터: user_id (UUID)
SELECT
    search_id,
    user_id,
    question,
    answer,
    created_at
FROM search_history
WHERE user_id = %s
ORDER BY created_at DESC;
