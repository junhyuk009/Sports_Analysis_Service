-- 더빙 작업 한 건의 상세 정보 조회
-- 파라미터: dubbing_id (UUID)
SELECT
    dubbing_id,
    project_seq,
    media_seq,
    source_url,
    result_url,
    language,
    target_language,
    status,
    created_at
FROM dubbing
WHERE project_seq = %s;
