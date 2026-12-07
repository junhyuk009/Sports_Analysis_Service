-- 댓글창 sql [12.07 추가]

CREATE TABLE IF NOT EXISTS comments (
    id BIGSERIAL PRIMARY KEY,

    user_id UUID NOT NULL
        REFERENCES users(user_id)
        ON DELETE CASCADE,

    target_type VARCHAR(10) NOT NULL
        CHECK (target_type IN ('match', 'team', 'league')),

    target_id TEXT NOT NULL,

    content VARCHAR(500) NOT NULL
        CHECK (LENGTH(TRIM(content)) > 0),

    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 경기·팀·리그별 댓글 조회 성능 개선
CREATE INDEX IF NOT EXISTS idx_comments_target
ON comments (target_type, target_id, created_at DESC, id DESC);

-- 사용자별 댓글 조회
CREATE INDEX IF NOT EXISTS idx_comments_user_id
ON comments (user_id);