-- 특정 사용자의 미정산 예측 조회
-- 파라미터: user_id (UUID)
SELECT
    prediction_id,
    match_external_id,
    league_external_id,
    home_team_name,
    away_team_name,
    match_datetime,
    season,
    predicted_result,
    points_earned,
    created_at
FROM predictions
WHERE user_id = %s
  AND is_settled = FALSE
ORDER BY match_datetime ASC;
