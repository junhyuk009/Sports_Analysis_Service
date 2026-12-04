-- 특정 사용자의 포인트 지급 내역 조회
-- 파라미터: user_id (UUID)
SELECT
    point_id,
    prediction_id,
    amount,
    reason,
    created_at
FROM point_history
WHERE user_id = %s
ORDER BY created_at DESC;
