"""Figma Make 원본 React 화면을 팀 프로젝트 메뉴에 연결합니다."""
import os
import json
import streamlit as st


def render_prediction():
    backend=os.getenv('API_BASE_URL','http://127.0.0.1:8000').rstrip('/')
    url=os.getenv('PREDICTION_UI_URL') or backend+'/prediction'
    user=st.session_state.get('login_user')
    if user and not st.session_state.get('guest'):
        from src.backend.prediction.voting import issue_ticket
        from urllib.parse import quote
        url=url.split('#')[0]+'#vote_token='+quote(issue_ticket(user['user_id']))
    # iframe은 부모 화면을 직접 이동할 수 없으므로 검증된 메시지를 부모가 처리합니다.
    st.html('''<script>
    (() => {
      const expectedOrigin = new URL(URL_VALUE, window.location.href).origin;
      if (window.__predictionTeamHandler) window.removeEventListener('message', window.__predictionTeamHandler);
      window.__predictionTeamHandler = (event) => {
        if (event.origin !== expectedOrigin || event.data?.type !== 'prediction:team') return;
        const teamId = event.data.teamId;
        if (typeof teamId !== 'string' || !/^[a-zA-Z0-9_-]{1,100}$/.test(teamId)) return;
        window.location.assign('/team?team_id=' + encodeURIComponent(teamId));
      };
      window.addEventListener('message', window.__predictionTeamHandler);
    })();
    </script>'''.replace('URL_VALUE',json.dumps(url)),unsafe_allow_javascript=True)
    st.iframe(url,height=1250)
    st.link_button('승부 예측 화면 크게 열기',url)
