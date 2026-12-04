"""승부 예측 API 요청 스키마."""
from datetime import date as MatchDate
from typing import Literal
from pydantic import BaseModel, Field


# 모델 직접 예측 (/api/model/predict, /api/v1/model/predict)
class Match(BaseModel):
    home_team: str = Field(min_length=1, examples=['Arsenal'])
    away_team: str = Field(min_length=1, examples=['Chelsea'])
    date: MatchDate = Field(description='학습 데이터 마지막 경기일 이후 날짜')
    player_context: dict[str, int | str | None] | None = Field(default=None, description='home/away_injured_count, suspended_count, missing_regular_starters, returning_starters 및 known_at')


# 팀 백엔드 연동 예측 (/api/v1/prediction/calculate)
class MatchId(BaseModel):
    match_external_id:str=Field(min_length=1,max_length=100)


# 사용자 승부 예측 투표 (/api/ui/votes)
class Vote(BaseModel):
    match_id:str
    result:Literal['HOME_WIN','DRAW','AWAY_WIN']


class VoteBatch(BaseModel):
    votes:list[Vote]=Field(min_length=1,max_length=100)
