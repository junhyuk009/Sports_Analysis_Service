-- 특정 회원의 최근 AI 검색 기록 조회 (최신순)
SELECT
    search_id,
    user_id,
    question,
    answer,
    created_at
FROM search_history
WHERE user_id = %s
ORDER BY created_at DESC
LIMIT %s;