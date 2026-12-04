-- 여러 경기의 한 팀 선수 기록 (선수 찾기는 파이썬에서: api_player_id → 이름 순)
-- 파라미터: match_ids(list), team_id
SELECT
    match_id, player_key, api_player_id, player_name, team_id, side,
    role, minutes, sub_in, sub_out, goals, assists, yellow_cards, red_cards
FROM match_player_stats
WHERE match_id = ANY(%(match_ids)s)
  AND team_id = %(team_id)s;
