-- 팀 선택 목록 조회
SELECT
    team_id,
    team_name_en,
    team_name_ko,
    image
FROM teams
ORDER BY team_name_ko;