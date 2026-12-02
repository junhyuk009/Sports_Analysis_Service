SELECT
    team_id,
    team_name_en,
    cheer_message,
    primary_color,
    created_at,
    updated_at
FROM team_cheer_info
WHERE team_id = %s;