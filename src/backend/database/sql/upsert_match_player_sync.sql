-- 경기 수집 상태 기록 (시도할 때마다 attempts + 1)
-- 파라미터: match_id, status, message
INSERT INTO match_player_sync (match_id, status, attempts, message, synced_at)
VALUES (%s, %s, 1, %s, CURRENT_TIMESTAMP)
ON CONFLICT (match_id)
DO UPDATE SET
    status    = EXCLUDED.status,
    attempts  = match_player_sync.attempts + 1,
    message   = EXCLUDED.message,
    synced_at = CURRENT_TIMESTAMP;
