-- 팀 응원 문구 및 대표색상 테이블
CREATE TABLE IF NOT EXISTS team_cheer_info (
    team_id VARCHAR(50) PRIMARY KEY,
    team_name_en VARCHAR(100) NOT NULL,
    cheer_message VARCHAR(200) NOT NULL,
    primary_color VARCHAR(7) NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT fk_team_cheer_info_team
        FOREIGN KEY (team_id)
        REFERENCES teams(team_id),

    CONSTRAINT chk_primary_color
        CHECK (primary_color ~ '^#[0-9A-Fa-f]{6}$')
);