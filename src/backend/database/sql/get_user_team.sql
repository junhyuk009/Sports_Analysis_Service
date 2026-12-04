-- 팀 ID users 테이블에 저장 sql / MY TEAM
SELECT
    u.my_team_external_id,
    t.team_name_en,
    t.team_name_ko
FROM users u
LEFT JOIN teams t
    ON u.my_team_external_id = t.team_id
WHERE u.user_id = %s;