# highlight_dubbing.py
# python -m streamlit run src/frontend/pages/highlight_dubbing.py

import streamlit as st
import requests
import yt_dlp
# from common.header import show_header
# from common.style import hide_sidebar

API_BASE = "http://127.0.0.1:8000"

# show_header() # 상단 바
# hide_sidebar() # 사이드바 숨김

st.set_page_config(
    page_title='하이라이트 더빙',
    layout='wide'
)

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


def show_highlight_dubbing(team_name, team_id):
    st.subheader(f"{team_name} 하이라이트")

    # 팀별 세션 상태 구분
    prefix = f"highlight_{team_id}"

    videos_key = f"{prefix}_videos"
    selected_key = f"{prefix}_selected"
    selection_key = f"{prefix}_selection"
    project_key = f"{prefix}_project"
    progress_key = f"{prefix}_progress"
    result_key = f"{prefix}_result"
    existing_key = f"{prefix}_existing"
    checked_key = f"{prefix}_checked"

    # 세션 초기화
    defaults = {
        videos_key: [],
        selected_key: 0,
        selection_key: None,
        project_key: None,
        progress_key: None,
        result_key: None,
        existing_key: None,
        checked_key: False,
    }

    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value

    # 화면 좌우 분할
    left, mid,right = st.columns([7, 0.1, 3], gap="large")

    # =========================================
    # 왼쪽: 하이라이트 영상 영역
    # =========================================
    with left:
        title_col, search_col = st.columns([4, 1])

        with title_col:
            st.markdown("**최근 경기 하이라이트**")

        with search_col:
            search_clicked = st.button(
                "영상 검색",
                key=f"{prefix}_search",
                use_container_width=True
            )

        # 1. 하이라이트 검색
        if search_clicked:
            with st.spinner("하이라이트 검색 중..."):
                try:
                    videos = search_team_highlights(
                        team_name,
                        count=3
                    )

                    st.session_state[videos_key] = videos
                    st.session_state[selected_key] = 0
                    st.session_state[selection_key] = None
                    st.session_state[project_key] = None
                    st.session_state[progress_key] = None
                    st.session_state[result_key] = None
                    st.session_state[existing_key] = None
                    st.session_state[checked_key] = False

                    if not videos:
                        st.warning("검색된 하이라이트 영상이 없습니다.")

                except Exception as e:
                    st.error(f"영상 검색 실패: {e}")

        videos = st.session_state[videos_key]

        if not videos:
            st.info("영상 검색 버튼을 눌러주세요.")
            return

        # 2. 영상 카드 3개 출력
        video_cols = st.columns(3, gap="small")

        for i, video in enumerate(videos):
            with video_cols[i % 3]:
                with st.container(border=True):

                    # YouTube 썸네일
                    video_id = video["url"].split("v=")[-1].split("&")[0]

                    st.image(
                        f"https://img.youtube.com/vi/{video_id}/hqdefault.jpg",
                        use_container_width=True
                    )

                    st.caption(video["title"])

                    if st.button(
                        "선택" if st.session_state[selected_key] != i
                        else "✓ 선택됨",
                        key=f"{prefix}_video_{i}",
                        use_container_width=True
                    ):
                        st.session_state[selected_key] = i

        # 3. 선택된 영상
        selected_index = st.session_state[selected_key]

        if selected_index >= len(videos):
            selected_index = 0
            st.session_state[selected_key] = 0

        selected_video = videos[selected_index]

        st.divider()

        # 오른쪽에서 확인된 더빙 결과가 있으면
        # 완료 영상으로 플레이어 전환
        result_url = st.session_state[result_key]

        if result_url:
            st.video(result_url)
            st.success("더빙 완료 영상 재생 중")

        else:
            st.video(selected_video["url"])

    with mid:
        st.html(
            '''
            <div style=
            "border-left: 1px solid rgba(255, 255, 255, 1); 
            height: 1000px; margin: auto;">
            </div>
            '''
        )

    # =========================================
    # 오른쪽: 더빙 설정 영역
    # =========================================
    with right:
        st.markdown("**더빙 설정**")

        # 4. 더빙 언어 선택
        language_name = st.selectbox(
            "더빙 언어",
            options=list(LANGUAGES.keys()),
            key=f"{prefix}_language"
        )

        target_language = LANGUAGES[language_name]

        current_selection = (
            selected_video["url"],
            target_language
        )

        # 영상 또는 언어 변경 시 상태 초기화
        if st.session_state[selection_key] != current_selection:
            st.session_state[selection_key] = current_selection
            st.session_state[project_key] = None
            st.session_state[progress_key] = None
            st.session_state[result_key] = None
            st.session_state[existing_key] = None
            st.session_state[checked_key] = False

            # 체크박스 초기화
            st.session_state[f"{prefix}_dubbing_check"] = False

        # 더빙 요청 확인 체크박스
        dubbing_checked = st.checkbox(
            "선택한 영상을 더빙하겠습니다.",
            key=f"{prefix}_dubbing_check"
        )

        # 5. DB에서 기존 완료 더빙 조회
        # 같은 선택에 대해 매번 API를 호출하지 않음
        if not st.session_state[checked_key]:
            existing, error = send_request(
                requests.get,
                "/api/v1/dubbing/existing",
                params={
                    "source_url": selected_video["url"],
                    "target_language": target_language
                }
            )

            if error:
                st.error(f"DB 조회 실패: {error}")
            else:
                st.session_state[checked_key] = True
                st.session_state[existing_key] = existing

                if existing and existing.get("found"):
                    st.session_state[result_key] = existing.get("videoUrl")
                    st.session_state[project_key] = existing.get("projectSeq")

        # 저장된 기존 영상 확인
        existing = st.session_state[existing_key]

        if existing and existing.get("found"):
            st.success("이미 더빙한 영상입니다.")

        # 6. 신규 더빙 요청
        elif st.session_state[checked_key]:

            if st.button(
                    "더빙하기",
                    key=f"{prefix}_dubbing",
                    use_container_width=True,
                    disabled=(
                            not dubbing_checked
                            or st.session_state[project_key] is not None
                    )
            ):
                with st.spinner("더빙 요청 중..."):
                    result, error = request_dubbing(
                        selected_video["url"],
                        target_language
                    )

                if error:
                    st.error(f"더빙 요청 실패: {error}")

                elif result and result.get("projectSeq") is not None:
                    st.session_state[project_key] = result["projectSeq"]
                    st.session_state[progress_key] = {
                        "progress": 0,
                        "progressReason": "Requested",
                        "hasFailed": False
                    }

                    st.success("더빙 요청 완료!")

                else:
                    st.error("projectSeq를 확인할 수 없습니다.")

        # 7. 진행 상황 표시
        project_seq = st.session_state[project_key]

        if project_seq is not None and not st.session_state[result_key]:
            st.divider()

            st.markdown("**더빙 진행 상황**")

            # 진행 상황 조회
            if st.button(
                    "진행 상황 확인",
                    key=f"{prefix}_check",
                    use_container_width=True
            ):
                progress, error = get_dubbing_progress(project_seq)

                if error:
                    st.error(error)
                else:
                    st.session_state[progress_key] = progress

            progress = st.session_state[progress_key]

            if progress:
                percent = max(
                    0,
                    min(100, int(progress.get("progress") or 0))
                )

                status = progress.get(
                    "progressReason",
                    "진행 중"
                )

                st.progress(
                    percent,
                    text=f"진행률 {percent}%"
                )

                # 실패
                if progress.get("hasFailed"):
                    failure = (
                        progress.get("failureReason")
                        or (progress.get("engineErrorMessage") or {}).get("errorMessage")
                        or "알 수 없는 오류"
                    )

                    st.error(f"더빙 실패: {failure}")

                    if st.button(
                        "다시 요청",
                        key=f"{prefix}_retry",
                        use_container_width=True
                    ):
                        st.session_state[project_key] = None
                        st.session_state[progress_key] = None
                        st.rerun()

                # 완료
                elif status == "Completed":
                    st.success("더빙 작업 완료!")

                else:
                    st.info(f"현재 상태: {status}")

            # 8. 더빙 결과 가져오기
            if not progress or not progress.get("hasFailed"):
                if st.button(
                    "더빙 결과 확인",
                    key=f"{prefix}_result_check",
                    use_container_width=True
                ):
                    result, error = get_dubbing_result(project_seq)

                    if error:
                        st.error(error)

                    elif result and result.get("videoUrl"):
                        st.session_state[result_key] = result["videoUrl"]
                        st.success("더빙 영상 조회 완료!")
                        st.rerun()

                    else:
                        st.info(
                            f"현재 상태: "
                            f"{result.get('status', '진행 중') if result else '확인 불가'}"
                        )

        # 9. 완료된 더빙 영상
        if st.session_state[result_key]:
            st.divider()

            st.success("✓ 더빙 영상 준비 완료")

            st.caption(
                "왼쪽 플레이어에서 더빙 영상을 재생할 수 있습니다."
            )
