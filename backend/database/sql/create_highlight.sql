CREATE TABLE IF NOT EXISTS highlight (
    highlight_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    org_highlight_URL VARCHAR(100), -- 원본 하이라이트 영상 url

)
