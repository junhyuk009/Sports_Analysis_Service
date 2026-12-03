-- 사용자의 검색 기록 전체 삭제
DELETE FROM search_history
WHERE user_id = %s;