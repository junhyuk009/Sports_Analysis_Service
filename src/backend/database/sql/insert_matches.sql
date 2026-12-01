-- Goal API 경기 일정/결과를 matches 테이블에 저장
-- 이미 있는 경기(match_id 동일)는 점수/상태/결과/시간을 최신 값으로 갱신
-- (DO NOTHING 이면 '예정'으로 한 번 저장된 경기가 끝나도 결과가 반영되지 않아서 변경)
INSERT INTO matches (
    match_id,
    league_id,
    home_team_id,
    away_team_id,
    result,
    score,
    match_datetime,
    status
)
VALUES (
    %s, %s, %s, %s, %s, %s, %s, %s
)
ON CONFLICT (match_id)
DO UPDATE SET
    league_id      = EXCLUDED.league_id,
    home_team_id   = EXCLUDED.home_team_id,
    away_team_id   = EXCLUDED.away_team_id,
    result         = EXCLUDED.result,
    score          = EXCLUDED.score,
    match_datetime = EXCLUDED.match_datetime,
    status         = EXCLUDED.status;