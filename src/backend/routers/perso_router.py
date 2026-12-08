# perso_router.py

import requests
from typing import Literal
from fastapi import APIRouter, HTTPException,  FastAPI
from pydantic import BaseModel, HttpUrl
from src.backend.services import perso_service
from src.backend.repositories import repository as rep

PREFIX = '/video-translator/api/v1'

# 451858

perso_router = APIRouter(
    prefix='/api/v1',
    tags=['perso']
)

class DubbingRequest(BaseModel):
    url: HttpUrl
    # [추가]
    target_language: Literal["ko", "zh", "ja", "es"] = "ko"

# 더빙 등록
@perso_router.post('/dubbing', status_code=201)
async def create_dubbing(request: DubbingRequest):
    try:
        result = await perso_service.create_dubbing(
            str(request.url),
            request.target_language
        )
    except ValueError:
        raise HTTPException(422, "영상 유효성 검사 실패")

    await rep.save_dubbing(
        project_seq = result['projectSeq'],
        media_seq = result['mediaSeq'],
        source_url = str(request.url),
        target_language = request.target_language
    )

    return result

# 더빙 진행 상황
@perso_router.get('/dubbing/{project_seq}/progress')
async def get_dubbing(project_seq: int):
    try:
        return await perso_service.get_progress(project_seq)
    except (requests.exceptions.RequestException, ValueError):
        raise HTTPException(404, '해당 프로젝트를 찾을 수 없습니다')

# 더빙 결과 url
@perso_router.get('/dubbing/{project_seq}/results')
async def dubbing_result(project_seq: int):
    try:
        progress = await perso_service.get_progress(project_seq)
        if progress.get('progressReason') != 'Completed':
            return {
                'projectSeq': project_seq,
                'status': progress.get('progressReason'),
                'videoUrl': None
            }

        video_url = await perso_service.get_result_url(project_seq)
        if video_url:
            await rep.dubbing_result(
                project_seq=project_seq,
                result_url=video_url
            )
        return {
            'projectSeq': project_seq,
            'status': progress.get('progressReason'),
            'videoUrl': video_url
        }
    except (requests.exceptions.RequestException, ValueError):
        raise HTTPException(404, '해당 프로젝트를 찾을 수 없습니다')

# 더빙 내역이 있는지 조회
@perso_router.get('/dubbing/existing')
async def get_existing_dubbing(
    source_url: str,
    target_language: Literal['ko', 'zh', 'ja', 'es'] = 'ko'
):
    result = await rep.get_existing_dubbing(
        source_url=source_url,
        target_language=target_language
    )

    if result is None:
        return {
            'found': False,
            'videoUrl': None
        }

    return {
        'found': True,
        'projectSeq': result['project_seq'],
        'videoUrl': result['result_url'],
        'targetLanguage': result['target_language']
    }

# test
@perso_router.get('/perso/spaces/{space_seq}/projects/{project_seq}/files')
async def files(
    space_seq: int,
    project_seq: int
):
    return await perso_service.perso_call(
        'GET',
        f'{PREFIX}/projects/{project_seq}/spaces/{space_seq}/download-info'
    )
