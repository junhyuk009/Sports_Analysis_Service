-- 경기별 선수 기록 저장 (같은 경기·선수는 최신 값으로 갱신)
INSERT INTO match_player_stats (
    match_id, player_key, api_player_id, player_name, team_id, side,
    role, minutes, sub_in, sub_out, goals, assists, yellow_cards, red_cards
)
VALUES (
    %(match_id)s, %(player_key)s, %(api_player_id)s, %(player_name)s, %(team_id)s, %(side)s,
    %(role)s, %(minutes)s, %(sub_in)s, %(sub_out)s, %(goals)s, %(assists)s, %(yellow_cards)s, %(red_cards)s
)
ON CONFLICT (match_id, player_key)
DO UPDATE SET
    api_player_id = COALESCE(EXCLUDED.api_player_id, match_player_stats.api_player_id),
    player_name   = EXCLUDED.player_name,
    team_id       = EXCLUDED.team_id,
    side          = EXCLUDED.side,
    role          = EXCLUDED.role,
    minutes       = EXCLUDED.minutes,
    sub_in        = EXCLUDED.sub_in,
    sub_out       = EXCLUDED.sub_out,
    goals         = EXCLUDED.goals,
    assists       = EXCLUDED.assists,
    yellow_cards  = EXCLUDED.yellow_cards,
    red_cards     = EXCLUDED.red_cards,
    updated_at    = CURRENT_TIMESTAMP;
