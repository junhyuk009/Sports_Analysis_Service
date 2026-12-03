-- 득점/도움 순위에 한글 이름·사진·팀을 붙이기 위한 선수 조회
-- (Goal API 선수 ID 또는 영문 이름으로 매칭)
SELECT
    api_player_id,
    api_player_name,
    player_en,
    player_ko,
    team,
    team_id,
    team_ko,
    position,
    image_url
FROM players;
