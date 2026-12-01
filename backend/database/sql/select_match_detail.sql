-- 외부 경기 ID로 경기 상세 정보 조회
-- 파라미터: matches.match_id (VARCHAR)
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
WHERE match_id = %s;
