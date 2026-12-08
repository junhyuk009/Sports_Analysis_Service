import os
from urllib.parse import parse_qs, urlparse
import requests
import streamlit as st
import yt_dlp


API_BASE = os.getenv('API_BASE_URL', 'http://127.0.0.1:8000').rstrip('/')
LANGUAGES = {
    '한국어': 'ko',
    '중국어': 'zh',
    '일본어': 'ja',
    '스페인어': 'es'
}

def send_request(method, path, **kwargs):
    """모든 HTTP 함수는 (응답 JSON, 오류 문자열 또는 None)을 반환합니다."""
    timeout = kwargs.pop('timeout', (3, 15))
    try:
        response = method(f'{API_BASE}{path}', timeout=timeout, **kwargs)
        response.raise_for_status()
        return response.json(), None
    except requests.RequestException as exc:
        response = getattr(exc, 'response', None)
        if response is not None:
            return None, f'HTTP {response.status_code}: {response.text[:300]}'
        return None, str(exc)
    except ValueError:
        return None, '서버 응답을 JSON으로 읽지 못했습니다.'

@st.cache_data(ttl=3600)
def get_current_pl_teams():
    result, error = send_request(requests.get, '/api/v1/team')
    if error:
        raise RuntimeError(error)
    return result

@st.cache_data(ttl=900, show_spinner=False)
def search_team_highlights(team_name, count=3):
    options = {
        'quiet': True,
        'no_warnings': True,
        'extract_flat': True,
        'skip_download': True,
        'noplaylist': True,
        'ignoreerrors': True,
        'socket_timeout': 15,
    }
    query = f'ytsearch{count}:{team_name} Premier League highlights'
    with yt_dlp.YoutubeDL(options) as ydl:
        result = ydl.extract_info(query, download=False)
    return [
        {'title': v.get('title') or '제목 없음',
         'url': f"https://www.youtube.com/watch?v={v['id']}"}
        for v in (result or {}).get('entries', [])
        if isinstance(v, dict) and v.get('id')
    ]

def request_dubbing(video_url, target_language):
    return send_request(
        requests.post, '/api/v1/dubbing',
        json={'url': video_url, 'target_language': target_language},
        timeout=(3, 600),
    )

def _valid_project_seq(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        value = int(value)
        return value if value > 0 else None
    except (TypeError, ValueError):
        return None

def get_dubbing_progress(project_seq):
    seq = _valid_project_seq(project_seq)
    if seq is None:
        return None, '유효한 projectSeq가 없습니다.'
    return send_request(requests.get, f'/api/v1/dubbing/{seq}/progress')

def get_dubbing_result(project_seq):
    seq = _valid_project_seq(project_seq)
    if seq is None:
        return None, '유효한 projectSeq가 없습니다.'
    return send_request(requests.get, f'/api/v1/dubbing/{seq}/results')

def get_existing_dubbing(video_url, target_language):
    return send_request(
        requests.get, '/api/v1/dubbing/existing',
        params={'source_url': video_url, 'target_language': target_language},
    )

def _youtube_id(url):
    parsed = urlparse(url)
    if parsed.hostname in ('youtu.be', 'www.youtu.be'):
        return parsed.path.strip('/')
    return parse_qs(parsed.query).get('v', [None])[0]

def _failure_message(progress):
    detail = progress.get('engineErrorMessage')
    if isinstance(detail, dict):
        detail = detail.get('errorMessage')
    return progress.get('failureReason') or detail or '상세 오류 정보가 없습니다.'


def show_highlight_dubbing(team_name, team_id):
    prefix = f'highlight_{team_id}'
    state_key = f'{prefix}_state'
    checkbox_key = f'{prefix}_dubbing_check'

    if state_key not in st.session_state:
        st.session_state[state_key] = {
            'videos': [], 'selected': 0, 'selection': None,
            'project_seq': None, 'progress': None, 'result_url': None,
            'error': None, 'notice': None, 'response': None
        }
    state = st.session_state[state_key]

    st.subheader(f'{team_name} 하이라이트')
    left, right = st.columns([7, 3], gap='large')

    with left:
        heading, search_col = st.columns([4, 1])
        with heading:
            st.markdown('**최근 경기 하이라이트**')
        with search_col:
            search_clicked = st.button('영상 검색', key=f'{prefix}_search', use_container_width=True)

        if search_clicked:
            try:
                with st.spinner('유튜브 영상 검색 중...', show_time=True):
                    state['videos'] = search_team_highlights(team_name, count=3)
                state['selected'] = 0
                state['selection'] = None
                state['error'] = None
            except Exception as exc:
                state['error'] = f'영상 검색 실패: {exc}'

        videos = state['videos']
        if not videos:
            st.info('영상 검색 버튼을 눌러주세요.')
            if state['error']:
                st.error(state['error'])
            return

        cards = st.columns(3, gap='small')
        for i, video in enumerate(videos):
            with cards[i % 3]:
                with st.container(border=True):
                    video_id = _youtube_id(video['url'])
                    if video_id:
                        st.image(f'https://img.youtube.com/vi/{video_id}/hqdefault.jpg', use_container_width=True)
                    st.caption(video['title'])
                    if st.button('✓ 선택됨' if state['selected'] == i else '선택',
                                 key=f'{prefix}_video_{i}',
                                 disabled=state['selected'] == i, use_container_width=True):
                        state['selected'] = i

        state['selected'] = min(state['selected'], len(videos) - 1)
        selected_video = videos[state['selected']]
        st.divider()
        player = st.empty()

    with right:
        st.markdown('**더빙 설정**')
        language_name = st.selectbox(
            "더빙 언어",
            options=list(LANGUAGES.keys()),
            key=f"{prefix}_language"
        )
        target_language = LANGUAGES[language_name]
        selection = (selected_video['url'], target_language)

        # 위젯을 만들기 전에 상태 초기화
        if state['selection'] != selection:
            state.update({
                'selection': selection,
                'project_seq': None,
                'progress': None,
                'result_url': None,
                'error': None,
                'notice': None,
            })
            st.session_state[checkbox_key] = False

        checked = st.checkbox(
            f'선택한 영상을 {language_name}로 더빙하겠습니다.',
            key=checkbox_key
        )

        # 영상 선택마다 DB를 호출하지 않고, 더빙 요청 시 한 번만 조회합니다.
        if state['project_seq'] is None and not state['result_url']:
            if st.button('더빙하기', type='primary', key=f'{prefix}_request',
                         disabled=not checked, use_container_width=True):
                state['error'] = None
                state['notice'] = None

                with st.spinner('기존 더빙 확인 중...'):
                    existing, error = get_existing_dubbing(*selection)

                if error:
                    # 조회가 실패한 경우 중복 더빙 위험이 있어 새 프로젝트를 만들지 않습니다.
                    state['error'] = f'기존 더빙 조회 실패: {error}'
                elif not isinstance(existing, dict):
                    state['error'] = '기존 더빙 조회 응답 형식이 올바르지 않습니다.'
                elif existing.get('found'):
                    state['result_url'] = existing.get('videoUrl')
                    state['project_seq'] = _valid_project_seq(existing.get('projectSeq'))
                    state['notice'] = '기존 더빙 기록을 사용합니다.'
                    if not state['result_url'] and state['project_seq'] is None:
                        state['error'] = '기존 더빙 기록에 영상 URL이나 프로젝트 번호가 없습니다.'
                else:
                    with st.spinner('더빙 요청 중... ', show_time=True):
                        result, error = request_dubbing(*selection)
                    state['response'] = result
                    if error:
                        state['error'] = f'더빙 요청 실패: {error}'
                    elif isinstance(result, dict):
                        seq = _valid_project_seq(result.get('projectSeq'))

                        if seq is not None:
                            state['project_seq'] = seq
                            state['progress'] = None
                            state['notice'] = f'더빙 요청 접수 완료 · {seq}'
                        else:
                            state['error'] = 'projectSeq가 없습니다.'
                    else:
                        state['error'] = '더빙 요청 응답 형식 오류'

        seq = _valid_project_seq(state['project_seq'])
        st.divider()
        st.markdown('**더빙 진행 상황**')

        if st.button('진행 상황 확인', key=f'{prefix}_progress', use_container_width=True):
            progress, error = get_dubbing_progress(seq)
            if error:
                state['error'] = f'진행률 조회 실패: {error}'
                state['progress'] = None
            elif isinstance(progress, dict):
                state['progress'] = progress
                state['error'] = None
                state['notice'] = '진행 상황 조회 완료'

            else:
                state['error'] = '진행률 응답 형식이 올바르지 않습니다.'

        progress = state['progress']
        failed = False
        if isinstance(progress, dict):
            try:
                percent = max(0, min(100, float(progress.get('progress') or 0)))
            except (ValueError, TypeError):
                percent = 0
            st.progress(int(percent), text=f'더빙 진행률: {percent:g}%')
            failed = bool(progress.get('hasFailed'))
            if failed:
                st.error(f'더빙 실패: {_failure_message(progress)}')
            elif progress.get('progressReason') == 'Completed':
                st.success('더빙 처리 완료')
            else:
                st.info(f"현재 상태: {progress.get('progressReason') or '진행 중'}")
        else:
            st.caption('진행 상황 확인 버튼을 누르면 최신 상태를 조회합니다.')

        if not failed and st.button(
                '더빙 결과 확인',
                key=f'{prefix}_result',
                use_container_width=True,
                disabled=seq is None
        ):
            result, error = get_dubbing_result(seq)
            if error:
                state['error'] = f'결과 조회 실패: {error}'
            elif isinstance(result, dict) and result.get('videoUrl'):
                state['result_url'] = result['videoUrl']
                state['notice'] = '더빙 영상 준비 완료'
                state['error'] = None
            else:
                state['notice'] = '아직 결과 영상이 준비되지 않았습니다.'

        if state['error']:
            st.error(state['error'])
        if state['notice']:
            st.success(state['notice'])
        if state['result_url']:
            st.success('더빙 영상 준비 완료 · 왼쪽에서 재생할 수 있습니다.')

    with player.container():
        st.video(state['result_url'] or selected_video['url'])





