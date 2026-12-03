-- 투표 시 저장한 점수만 사용합니다. 모델을 다시 호출하지 않습니다.
WITH settled AS (
    UPDATE predictions AS p
    SET actual_result = m.result,
        is_correct = (p.predicted_result = m.result),
        points_earned = CASE WHEN p.predicted_result = m.result
                             THEN p.points_earned ELSE 0 END,
        is_settled = TRUE,
        settled_at = CURRENT_TIMESTAMP
    FROM matches AS m
    WHERE p.match_external_id = m.match_id
      AND m.status = 'FINISHED'
      AND m.result IN ('HOME_WIN', 'DRAW', 'AWAY_WIN')
      AND p.is_settled = FALSE
      AND p.points_earned > 0
    RETURNING p.prediction_id, p.user_id, p.points_earned
)
INSERT INTO point_history (user_id, prediction_id, amount, reason)
SELECT user_id, prediction_id, points_earned, '경기 예측 정답'
FROM settled
WHERE points_earned > 0
ON CONFLICT (prediction_id) DO NOTHING;
