-- 현재 시각 이후 예정된 경기 조회
SELECT
    id,
    match_id,
    league_id,
    home_team_id,
    away_team_id,
    result,
    score,
    match_datetime,
    status,
    created_at
FROM matches
WHERE match_datetime >= CURRENT_TIMESTAMP
ORDER BY match_datetime ASC;
