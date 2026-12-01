-- 전체 더빙 작업 목록 조회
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
ORDER BY created_at DESC;
