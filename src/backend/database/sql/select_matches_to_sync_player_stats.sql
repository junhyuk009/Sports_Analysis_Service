-- 선수 기록을 아직 수집하지 않은 경기 (스케줄러용)
-- 킥오프 2시간 30분이 지난 경기 중
--   - 한 번도 수집 안 했거나
--   - done 이 아니고, 재시도 횟수가 남았고, 마지막 시도 후 30분 이상 지난 경기
-- 파라미터: lookback_days, max_attempts, limit
SELECT m.match_id
FROM matches m
LEFT JOIN match_player_sync s ON s.match_id = m.match_id
WHERE m.match_datetime < NOW() - INTERVAL '150 minutes'
  AND m.match_datetime >= NOW() - (%(lookback_days)s * INTERVAL '1 day')
  AND COALESCE(m.status, '') NOT IN ('POSTPONED', 'CANCELLED')
  AND (
        s.match_id IS NULL
        OR (
            s.status <> 'done'
            AND s.attempts < %(max_attempts)s
            AND s.synced_at < NOW() - INTERVAL '30 minutes'
        )
  )
ORDER BY m.match_datetime DESC
LIMIT %(limit)s;
