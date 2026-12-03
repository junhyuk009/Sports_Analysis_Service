-- 기존 예측은 그대로 유지하고, 투표 시 확정된 예상 포인트를 저장합니다.
ALTER TABLE predictions ADD COLUMN IF NOT EXISTS expected_points INTEGER
    CHECK (expected_points IS NULL OR expected_points > 0);
