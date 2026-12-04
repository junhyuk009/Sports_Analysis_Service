"""Figma Make 원본 React 화면을 팀 프로젝트 메뉴에 연결합니다."""
import os
import json
import streamlit as st


def render_prediction():
    backend=os.getenv('API_BASE_URL','http://127.0.0.1:8000').rstrip('/')
    url=os.getenv('PREDICTION_UI_URL') or backend+'/prediction'
    user=st.session_state.get('login_user')
    if user and not st.session_state.get('guest'):
        from src.backend.core.vote_token import issue_ticket
        from urllib.parse import quote
        url=url.split('#')[0]+'#vote_token='+quote(issue_ticket(user['user_id']))
    # iframe은 부모 화면을 직접 이동할 수 없으므로 검증된 메시지를 부모가 처리합니다.
    st.html('''<style>
    [data-testid="stElementContainer"]:has(iframe[title="AI prediction"]) { margin-top: -0.5cm; }
    </style><script>
    (() => {
      const expectedOrigin = new URL(URL_VALUE, window.location.href).origin;
      if (window.__predictionTeamHandler) window.removeEventListener('message', window.__predictionTeamHandler);
      window.__predictionTeamHandler = (event) => {
        if (event.origin !== expectedOrigin) return;
        if (event.data?.type === 'prediction:height') {
          const height = Number(event.data.height);
          if (!Number.isFinite(height) || height < 300 || height > 20000) return;
          for (const frame of document.querySelectorAll('iframe')) {
            if (frame.contentWindow !== event.source) continue;
            frame.style.height = Math.ceil(height) + 'px';
            frame.height = String(Math.ceil(height));
            const container = frame.closest('[data-testid="stElementContainer"]');
            if (container) container.style.height = 'auto';
          }
          return;
        }
        if (event.data?.type !== 'prediction:team') return;
        if (![...document.querySelectorAll('iframe')].some(frame => frame.contentWindow === event.source)) return;
        const teamId = event.data.teamId;
        if (typeof teamId !== 'string' || !/^[a-zA-Z0-9_-]{1,100}$/.test(teamId)) return;
        window.location.assign('/team?team_id=' + encodeURIComponent(teamId));
      };
      window.addEventListener('message', window.__predictionTeamHandler);
    })();
    </script>'''.replace('URL_VALUE',json.dumps(url)),unsafe_allow_javascript=True)
    st.iframe(url,height=1250,alt='AI prediction')
