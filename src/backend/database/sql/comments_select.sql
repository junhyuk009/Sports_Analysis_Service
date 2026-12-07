SELECT
    c.id AS comment_id,
    c.user_id,
    u.nickname,
    t.image AS team_image,
    c.content,
    c.created_at
FROM comments AS c
JOIN users AS u ON u.user_id = c.user_id
LEFT JOIN teams AS t
    ON u.my_team_external_id = t.team_id
WHERE c.target_type = %s
  AND c.target_id = %s
ORDER BY c.created_at DESC, c.id DESC
LIMIT %s OFFSET %s;
