-- 특정 사용자의 전체 예측 기록 조회
-- 파라미터: user_id (UUID)
SELECT
    prediction_id,
    user_id,
    match_external_id,
    league_external_id,
    home_team_name,
    away_team_name,
    match_datetime,
    season,
    predicted_result,
    actual_result,
    is_correct,
    points_earned,
    CASE WHEN is_settled THEN '획득 포인트' ELSE '예상 포인트' END AS points_label,
    is_settled,
    settled_at,
    created_at
FROM predictions
WHERE user_id = %s
ORDER BY created_at DESC;
