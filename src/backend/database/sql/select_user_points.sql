-- 특정 사용자의 누적 포인트 조회
-- point_history에 기록된 지급 포인트 합계
-- 파라미터: user_id (UUID)
SELECT
    COALESCE(SUM(amount), 0) AS total_points
FROM point_history
WHERE user_id = %s;
