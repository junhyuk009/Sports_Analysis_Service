"""
AI 검색 FastAPI 라우터
엔드포인트:
  - POST /ai/ask    : 자연어 질문 처리 및 답변 생성 (DB 기록 저장)
  - POST /ai/search : POST /ai/ask 와 동일한 호환용 엔드포인트
  - GET  /ai/history: 특정 회원의 최근 질문/답변 기록 조회 (최신순)
"""
import os
from pathlib import Path
from zoneinfo import ZoneInfo
from fastapi import APIRouter, HTTPException, Query, status

KST = ZoneInfo("Asia/Seoul")

try:
    import psycopg
except ImportError:
    psycopg = None

# 스키마 및 서비스 함수 임포트
from src.backend.schemas.ai_search_schema import (
    AISearchRequest,
    AISearchResponse,
    SearchHistoryItem,
    SearchHistoryListResponse
)
from src.backend.services.ai_search import process_ai_search, query_has_explicit_scope

# 라우터 생성
ai_search_router = APIRouter(
    prefix="/ai",
    tags=["AI Search"]
)

# SQL 파일 폴더 경로 (src/backend/database/sql)
SQL_DIR = Path(__file__).resolve().parents[1] / "database" / "sql"


def _get_database_url() -> str:
    return (os.getenv("DATABASE_URL") or "").strip()


def load_sql(filename: str) -> str:
    sql_path = SQL_DIR / filename
    if not sql_path.exists():
        raise FileNotFoundError(f"SQL 파일을 찾을 수 없습니다: {sql_path}")
    with open(sql_path, "r", encoding="utf-8") as file:
        return file.read()


# DB에 질의응답 기록 저장 (동일 질문 중복 방지 + insert_search_history.sql + delete_old_search_history.sql)
def save_search_history_to_db(user_id: str, question: str, answer: str) -> None:
    db_url = _get_database_url()
    if not psycopg or not db_url or not user_id:
        return
    try:
        insert_sql = load_sql("insert_search_history.sql")
        prune_sql = load_sql("delete_old_search_history.sql")
        with psycopg.connect(db_url) as conn:
            # 동일 질문 반복 시 9칸 제한이 다른 옛날 질문을 밀어내지 않도록 기존 동일 질문 먼저 제거
            conn.execute(
                "DELETE FROM search_history WHERE user_id = %s AND question = %s;",
                (user_id, question),
            )
            conn.execute(insert_sql, (user_id, question, answer))
            conn.execute(prune_sql, (user_id, user_id))
    except Exception as e:
        # DB 저장 중 오류가 발생해도 사용자 질문 답변에는 영향을 주지 않도록 로깅만 수행
        print(f"[search_history] DB 저장 실패: {e}")


# DB에서 회원의 검색 기록 전체 삭제 (delete_search_history.sql)
def delete_search_history_from_db(user_id: str) -> int:
    db_url = _get_database_url()
    if not psycopg or not db_url or not user_id:
        return 0
    try:
        sql = load_sql("delete_search_history.sql")
        with psycopg.connect(db_url) as conn:
            res = conn.execute(sql, (user_id,))
            return res.rowcount or 0
    except Exception as e:
        print(f"[search_history] DB 삭제 실패: {e}")
        return 0


# DB에서 최근 질문 기록 조회 (select_search_history.sql 사용, 동일 질문은 최신 1건만 표시)
def get_search_history_from_db(user_id: str, limit: int = 9) -> list:
    db_url = _get_database_url()
    if not psycopg or not db_url or not user_id:
        return []
    try:
        sql = load_sql("select_search_history.sql")
        fetch_limit = max(limit * 5, 50)

        with psycopg.connect(db_url) as conn:
            rows = conn.execute(sql, (user_id, fetch_limit)).fetchall()

        deduped = []
        seen_questions = set()
        for r in rows:
            q_key = " ".join(str(r[2] or "").strip().split())
            if q_key in seen_questions:
                continue
            seen_questions.add(q_key)
            ts = r[4]
            if ts is not None and getattr(ts, "tzinfo", None) is not None:
                ts = ts.astimezone(KST)
            deduped.append({
                "search_id": str(r[0]),
                "user_id": str(r[1]) if r[1] else None,
                "question": r[2],
                "answer": r[3],
                "created_at": ts.strftime("%Y-%m-%d %H:%M:%S") if ts else None
            })
            if len(deduped) >= limit:
                break
        return deduped
    except Exception as e:
        print(f"[search_history] DB 조회 실패: {e}")
        return []


# AI 질문 처리 (POST /ai/ask)
@ai_search_router.post(
    "/ask",
    response_model=AISearchResponse,
    status_code=status.HTTP_200_OK,
    summary="AI 챗봇 질의응답",
    description="자연어 질문을 분석하여 Goal API 및 로컬 선수 데이터를 기반으로 신뢰성 있는 답변을 생성합니다."
)
@ai_search_router.post("/search", response_model=AISearchResponse, include_in_schema=False)
def ask_ai(request: AISearchRequest):
    query_text = request.question.strip()
    if not query_text:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="질문 내용을 입력해주세요."
        )

    # 질문 안에 다른 구단명이나 리그 전체 키워드가 이미 명시돼 있으면 드롭다운 팀 컨텍스트로 덮어쓰지 않음
    team_clean = (request.team or "").strip()
    use_team_ctx = bool(team_clean) and not query_has_explicit_scope(query_text)
    effective_query = f"[{team_clean}] {query_text}" if use_team_ctx else query_text
    history_question = (
        f"[{team_clean}] {query_text}"
        if use_team_ctx and team_clean not in query_text
        else query_text
    )

    # AI 검색 엔진 실행
    try:
        result = process_ai_search(effective_query)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"AI 검색 엔진 처리 중 오류가 발생했습니다: {str(e)}"
        )

    answer_text = result.get("answer", "답변을 생성할 수 없습니다.")
    sources = result.get("sources", [])
    intent = result.get("intent", "AI_SEARCH")

    # 회원 ID(user_id)가 제공된 경우 DB에 질의응답 내역 저장
    if request.user_id:
        save_search_history_to_db(request.user_id, history_question, answer_text)

    return AISearchResponse(
        success=True,
        intent=intent,
        answer=answer_text,
        sources=sources
    )


# 최근 질문 기록 조회 (GET /ai/history)
@ai_search_router.get(
    "/history",
    response_model=SearchHistoryListResponse,
    status_code=status.HTTP_200_OK,
    summary="회원별 최근 AI 질문 기록 조회",
    description="특정 회원의 최근 질의응답 이력을 최신순으로 가져옵니다."
)
def get_history(
    user_id: str = Query(..., description="회원 고유 식별자 (UUID)"),
    limit: int = Query(9, ge=1, le=10, description="가져올 기록 수 (기본 9개, 최대 10개)")
):
    history_data = get_search_history_from_db(user_id=user_id, limit=limit)

    return SearchHistoryListResponse(
        success=True,
        count=len(history_data),
        history=history_data
    )


# 최근 질문 기록 전체 삭제 (DELETE /ai/history)
@ai_search_router.delete(
    "/history",
    status_code=status.HTTP_200_OK,
    summary="회원별 AI 질문 기록 전체 삭제",
    description="특정 회원의 질의응답 이력을 모두 삭제합니다."
)
def delete_history(
    user_id: str = Query(..., description="회원 고유 식별자 (UUID)")
):
    deleted_count = delete_search_history_from_db(user_id=user_id)
    return {
        "success": True,
        "deleted_count": deleted_count,
        "message": "질문 기록이 모두 삭제되었습니다."
    }