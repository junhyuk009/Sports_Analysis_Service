-- 팀의 최근 종료 경기 + 선수 기록 수집 상태
-- 파라미터: team_id, limit
SELECT
    m.match_id,
    m.match_datetime,
    m.home_team_id,
    m.away_team_id,
    m.score,            -- '홈-원정' 예) '1-1'
    m.result,           -- HOME_WIN / AWAY_WIN / DRAW
    s.status AS sync_status,
    s.attempts AS sync_attempts
FROM matches m
LEFT JOIN match_player_sync s ON s.match_id = m.match_id
WHERE (m.home_team_id = %(team_id)s OR m.away_team_id = %(team_id)s)
  AND m.match_datetime < NOW()
  AND (m.status = 'FINISHED' OR s.status = 'done')
ORDER BY m.match_datetime DESC
LIMIT %(limit)s;
