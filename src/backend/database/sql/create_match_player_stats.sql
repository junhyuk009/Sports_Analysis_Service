-- 경기별 선수 기록 (최근 출전 기록용)
-- 경기가 끝나면 스케줄러가 Goal API /fixtures/{id} + /fixtures/{id}/lineups 를 1번씩 받아
-- 그 경기에 명단에 오른 양 팀 선수 전원을 저장 → 선수 상세 페이지는 이 테이블만 읽음
CREATE TABLE IF NOT EXISTS match_player_stats (
    match_id VARCHAR(100) NOT NULL,        -- matches.match_id (Goal API 경기 ID)
    player_key VARCHAR(100) NOT NULL,      -- Goal API 선수 키 (= /players/{id} 의 apiId, 라인업 playerKey)
    api_player_id VARCHAR(100),            -- Goal API 선수 ID (= players.api_player_id)
    player_name VARCHAR(150),              -- 라인업 표기 이름
    team_id VARCHAR(100),                  -- 선수 소속팀 (teams.team_id)
    side VARCHAR(10),                      -- home / away
    role VARCHAR(20) NOT NULL,             -- start(선발) / sub_in(교체 투입) / bench(벤치)
    minutes INTEGER DEFAULT 0,             -- 출전 시간 (추정, 추가시간 제외)
    sub_in INTEGER,                        -- 교체 투입 시간(분)
    sub_out INTEGER,                       -- 교체 아웃 시간(분)
    goals INTEGER DEFAULT 0,
    assists INTEGER DEFAULT 0,
    yellow_cards INTEGER DEFAULT 0,
    red_cards INTEGER DEFAULT 0,
    created_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (match_id, player_key)
);

-- 경기별 수집 상태 (같은 경기를 다시 호출하지 않기 위해)
CREATE TABLE IF NOT EXISTS match_player_sync (
    match_id VARCHAR(100) PRIMARY KEY,     -- matches.match_id
    status VARCHAR(20) NOT NULL,           -- done / no_lineups / not_finished / failed
    attempts INTEGER DEFAULT 0,            -- 시도 횟수 (done 이 아닌 경기 재시도 제한용)
    message TEXT,                          -- 실패 사유
    synced_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_match_player_stats_api_player
ON match_player_stats (api_player_id);

CREATE INDEX IF NOT EXISTS idx_match_player_stats_team_match
ON match_player_stats (team_id, match_id);
