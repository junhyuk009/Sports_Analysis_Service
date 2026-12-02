"""
AI 검색 Pydantic 스키마
"""
from datetime import datetime
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


# AI 질문 요청 스키마 (POST)
class AISearchRequest(BaseModel):
    question: str = Field(
        ...,
        min_length=1,
        max_length=200,
        description="사용자 자연어 질문 (최대 200자)",
        examples=["홀란드 이번 시즌 몇 골 넣었어?"]
    )
    team: Optional[str] = Field(
        None,
        description="선택한 EPL 팀명",
        examples=["맨시티"]
    )
    user_id: Optional[str] = Field(
        None,
        description="회원 식별자 UUID (로그인 회원인 경우 검색 기록 저장용)",
        examples=["550e8400-e29b-41d4-a716-446655440000"]
    )


# AI 질문 응답 스키마 (POST)
class AISearchResponse(BaseModel):
    success: bool = Field(True, description="요청 처리 성공 여부")
    intent: str = Field(default="AI_SEARCH", description="파악된 질문 의도 (SCORERS, SCHEDULE, PROFILE 등)")
    answer: str = Field(..., description="AI가 생성한 최종 한국어 답변")
    sources: Optional[List[Dict[str, Any]]] = Field(
        default_factory=list,
        description="답변의 근거가 된 Goal API / CSV 실제 데이터"
    )
    created_at: str = Field(
        default_factory=lambda: datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        description="응답 생성 일시"
    )


# 최근 검색 기록 단일 항목 스키마
class SearchHistoryItem(BaseModel):
    search_id: str = Field(..., description="검색 기록 고유 ID (UUID)")
    user_id: Optional[str] = Field(None, description="회원 고유 ID")
    question: str = Field(..., description="사용자 질문 내용")
    answer: str = Field(..., description="AI 답변 내용")
    created_at: Optional[str] = Field(None, description="질문 일시")


# 최근 검색 기록 목록 응답 스키마 (GET)
class SearchHistoryListResponse(BaseModel):
    success: bool = Field(True, description="조회 성공 여부")
    count: int = Field(0, description="조회된 기록 개수")
    history: List[SearchHistoryItem] = Field(default_factory=list, description="최근 검색 기록 목록 (최신순)")