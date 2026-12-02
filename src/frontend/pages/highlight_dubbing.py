# highlight_dubbing.py
# python -m streamlit run src/frontend/pages/highlight_dubbing.py

import streamlit as st
import requests
import yt_dlp

from common.api import API_BASE_URL as API_BASE

LANGUAGES = {
    "한국어": "ko",
    "영어": "en",
    "일본어": "ja",
    "스페인어": "es"
}

# FastAPI 공통 요청 함수
def send_request(method, path, **kwargs):
    timeout = kwargs.pop("timeout", (3, 15))

    try:
        response = method(
            API_BASE + path,
            timeout=timeout,
            **kwargs
        )
        response.raise_for_status()
        return response.json(), None

    except requests.Timeout:
        return None, "요청 시간 초과"

    except requests.ConnectionError:
        return None, "Router 서버 연결 실패"

    except requests.HTTPError as e:
        return None, (
            f"HTTP {e.response.status_code}: "
            f"{e.response.text[:200]}"
        )

    except ValueError:
        return None, "JSON 응답 해석 실패"

# 팀 불러오기
@st.cache_data(ttl=3600)
def get_current_pl_teams():
    teams, error = send_request(requests.get, "/api/v1/team")

    if error:
        raise RuntimeError(error)

    return teams


# 선택한 EPL 팀의 유튜브 하이라이트 검색
def search_team_highlights(team_name, count=5):
    query = f"{team_name} Premier League highlights"

    options = {
        "quiet": True,
        "no_warnings": True,
        "extract_flat": True,
        "skip_download": True,
        "noplaylist": True
    }

    with yt_dlp.YoutubeDL(options) as ydl:
        result = ydl.extract_info(
            f"ytsearch{count}:{query}",
            download=False
        )

    videos = []

    for video in (result or {}).get("entries", []):
        if not video:
            continue

        video_id = video.get("id")

        if not video_id:
            continue

        videos.append({
            "title": video.get("title", "제목 없음"),
            "url": f"https://www.youtube.com/watch?v={video_id}"
        })

    return videos


# 더빙 요청
def request_dubbing(video_url, target_language):
    return send_request(
        requests.post,
        "/api/v1/dubbing",
        json={
            "url": video_url,
            "target_language": target_language
        },
        timeout=(3, 600)
    )


# 더빙 진행 상황 조회
def get_dubbing_progress(project_seq):
    return send_request(
        requests.get,
        f"/api/v1/dubbing/{project_seq}/progress"
    )

# 더빙 자동 풀링
@st.fragment(run_every="5s")
def show_dubbing_progress(project_seq):
    progress, error = get_dubbing_progress(project_seq)

    if error:
        st.error(error)
        return

    percent = progress.get("progress", 0)
    status = progress.get("progressReason", "진행 중")

    st.progress(
        percent,
        text=f"더빙 진행률: {percent}%"
    )

    if progress.get("hasFailed"):
        st.error("더빙 작업 실패")

    elif status == "Completed":
        st.success("더빙 완료!")

# 더빙 결과 조회
def get_dubbing_result(project_seq):
    return send_request(
        requests.get,
        f"/api/v1/dubbing/{project_seq}/results"
    )

# DB에 저장된 더빙 영상 조회
def get_existing_dubbing(video_url, target_language):
    return send_request(
        requests.get,
        "/api/v1/dubbing/existing",
        params={
            "source_url": video_url,
            "target_language": target_language
        }
    )

# Streamlit 세션 초기화
if "highlight_team" not in st.session_state:
    st.session_state.highlight_team = None

if "highlight_videos" not in st.session_state:
    st.session_state.highlight_videos = []

if "dubbing_project_seq" not in st.session_state:
    st.session_state.dubbing_project_seq = None

if "dubbing_video_key" not in st.session_state:
    st.session_state.dubbing_video_key = None

if "dubbing_target_language" not in st.session_state:
    st.session_state.dubbing_target_language = None

try:
    teams = get_current_pl_teams()
except RuntimeError as e:
    st.error(f'팀 목록 조회 실패: {e}')
    teams = []


selected_team = st.selectbox(
    '프리미어리그 팀 선택',
    options=teams,
    format_func=lambda team: team["name"],
    index=None,
    placeholder='영상을 보고싶은 팀을 선택하세요'
)

if selected_team is None:
    st.info('하이라이트 영상을 보고싶은 팀을 선택하세요')
    st.stop()

selected_team = selected_team['name']

st.subheader(f"{selected_team} 하이라이트")

# 선택한 팀이 변경되면 이전 검색 결과 초기화
if st.session_state.highlight_team != selected_team:
    st.session_state.highlight_team = selected_team
    st.session_state.highlight_videos = []
    st.session_state.dubbing_project_seq = None
    st.session_state.dubbing_video_key = None
    st.session_state.dubbing_target_language = None


# 1. 선택한 팀의 영상 검색
if st.button("하이라이트 검색"):
    with st.spinner("하이라이트 검색 중..."):
        try:
            videos = search_team_highlights(selected_team)

            st.session_state.highlight_videos = videos
            st.session_state.dubbing_project_seq = None
            st.session_state.dubbing_video_key = None

            if not videos:
                st.warning("검색된 하이라이트 영상이 없습니다.")

        except Exception as e:
            st.error(f"유튜브 검색 실패: {e}")

# 2. 검색 결과에서 영상 선택
videos = st.session_state.highlight_videos

if videos:
    selected_index = st.selectbox(
        "더빙할 하이라이트 영상 선택",
        options=range(len(videos)),
        format_func=lambda i: videos[i]["title"]
    )

    selected_video = videos[selected_index]

    st.video(selected_video["url"])

    st.write("영상 제목:", selected_video["title"])

    # 3. 더빙 언어 선택
    language_name = st.selectbox(
        "더빙할 언어 선택",
        options=list(LANGUAGES.keys())
    )

    target_language = LANGUAGES[language_name]

    # 이전에 요청한 프로젝트와 현재 선택 비교
    current_video_key = selected_video["url"]

    if (
        st.session_state.dubbing_video_key != current_video_key
        or st.session_state.dubbing_target_language != target_language
    ):
        st.session_state.dubbing_project_seq = None


    # 4. DB에 이미 더빙된 영상이 있으면 더빙영상 반환
    existing, error = get_existing_dubbing(
        selected_video["url"],
        target_language
    )

    existing_found = False

    if error:
        st.error(f"DB 조회 오류: {error}")

    elif existing and existing.get("found"):
        existing_found = True

        st.success("이미 더빙한 영상입니다.")

        st.divider()
        st.subheader('더빙 영상')

        st.video(existing["videoUrl"])

    else:
        if st.button("더빙 요청", type="primary"):
            with st.spinner("더빙 요청 중..."):
                result, error = request_dubbing(
                    selected_video["url"],
                    target_language
                )

            if error:
                st.error(error)

            elif result and result.get("projectSeq") is not None:
                project_seq = result["projectSeq"]

                st.session_state.dubbing_project_seq = project_seq
                st.session_state.dubbing_video_key = current_video_key
                st.session_state.dubbing_target_language = target_language

                st.success("더빙 요청 완료!")

            else:
                st.error("더빙 요청 응답에 projectSeq가 없습니다.")


# 5. 더빙 진행 상황 및 결과 조회
project_seq = st.session_state.dubbing_project_seq

if project_seq is not None and not existing_found:
    st.divider()
    st.subheader("더빙 진행 상황")

    progress, error = get_dubbing_progress(project_seq)

    if error:
        st.error(error)
    else:
        show_dubbing_progress(project_seq)

    st.divider()
    st.subheader('더빙 결과')

    if st.button("더빙 결과 확인"):
        result, error = get_dubbing_result(project_seq)

        if error:
            st.error(error)

        elif result and result.get("videoUrl"):
            st.success("더빙 완료!")
            st.video(result["videoUrl"])

        else:
            st.info(
                f"현재 상태: {result.get('status', '진행 중') if result else '확인 불가'}"
            )
