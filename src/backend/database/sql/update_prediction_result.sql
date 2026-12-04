-- predictions: 경기 종료 후 실제 결과 및 예측 정산 정보 저장
-- 파라미터 순서: (actual_result, prediction_id). 저장된 점수를 재계산하지 않습니다.
-- 포인트 적립 이력은 별도의 insert_point_history.sql로 처리합니다.

UPDATE predictions
SET
    actual_result = outcome.result,
    is_correct = (predicted_result = outcome.result),
    points_earned = CASE WHEN predicted_result = outcome.result THEN points_earned ELSE 0 END,
    is_settled = TRUE,
    settled_at = CURRENT_TIMESTAMP
FROM (SELECT %s::varchar AS result) AS outcome
WHERE prediction_id = %s
  AND is_settled = FALSE
  AND points_earned > 0
  AND outcome.result IN ('HOME_WIN', 'DRAW', 'AWAY_WIN');
