-- 선수 한 명의 상세 정보 조회
-- 파라미터: players.id (INTEGER)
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
    match_status,
    created_at,
    updated_at
FROM players
WHERE id = %s;
