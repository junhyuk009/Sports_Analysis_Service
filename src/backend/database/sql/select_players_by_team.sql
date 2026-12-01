-- 특정 팀의 선수 목록 조회
-- 파라미터: team_id
SELECT
    id,
    team,
    team_ko,
    player_en,
    player_ko,
    birth_year,
    age,
    country,
    height_cm,
    number,
    position,
    team_id,
    api_player_id,
    api_player_name,
    goals,
    assists,
    image_url,
    match_status
FROM players
WHERE team_id = %s
ORDER BY number NULLS LAST, player_en;
