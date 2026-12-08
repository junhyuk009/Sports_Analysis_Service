# 세션(비활동시간)만료 - 자동 로그아웃
import json
import time
import secrets
import os
import streamlit as st


# 자동 로그아웃 기준 (초)
SESSION_TIMEOUT = 600

# 로그아웃 전 경고 기준 (초)
WARNING_TIME = 60


@st.cache_resource
def login_server_instance():
    """A fresh UI process must not restore cookies from a previous run."""
    # Resource-cache invalidation / code reload is not a server restart.
    # Keep the identifier stable for this OS process even if Streamlit clears
    # its caches. A newly launched process receives a fresh identifier.
    from urllib.parse import urlparse
    host = urlparse(st.context.url).hostname
    if os.getenv('RENDER') or host not in ('localhost', '127.0.0.1', '::1'):
        return 'hosted-v1'
    return os.environ.setdefault(
        f'FOOTBALL_UI_INSTANCE_{os.getpid()}', secrets.token_urlsafe(24)
    )

def clear_login_cookie():
    st.html(
        """<script>
        try {
          sessionStorage.removeItem('football_login_ticket');
          sessionStorage.removeItem('football_guest_instance');
          sessionStorage.removeItem('football_restore_attempt');
        } catch (_) {}
        try {
          localStorage.removeItem('football_login_ticket');
          localStorage.removeItem('football_guest_instance');
        } catch (_) {}
        try {
          window.__tlStorageSent = {};
        } catch (_) {}
        try {
          const tail = location.protocol === 'https:' ? '; SameSite=None; Secure' : '; SameSite=Lax';
          document.cookie = 'football_login=; Path=/; Max-Age=0; SameSite=Lax';
          document.cookie = 'football_login=; Path=/; Max-Age=0' + tail;
          document.cookie = 'football_guest=; Path=/; Max-Age=0; SameSite=Lax';
          document.cookie = 'football_guest=; Path=/; Max-Age=0' + tail;
        } catch (_) {}
        </script>""",
        unsafe_allow_javascript=True,
    )


def reset_previous_server_session():
    instance = login_server_instance()
    previous = st.session_state.get('_ui_server_instance')
    st.session_state['_ui_server_instance'] = instance
    if previous is not None and previous != instance:
        st.session_state.clear()
        st.session_state['_ui_server_instance'] = instance
        st.session_state['_explicit_logout'] = True
        clear_login_cookie()


def redirect_to_login():
    st.session_state.clear()
    st.session_state['_explicit_logout'] = True
    clear_login_cookie()
    st.switch_page('app.py')


login_storage_component = st.components.v2.component(
    name='football_login_storage',
    html='<span aria-hidden="true"></span>',
    js="""export default function(component) {
      let ticket = '';
      let guest = '';
      let error = '';
      const isHttps = location.protocol === 'https:';
      const cookieAttrs = isHttps
        ? '; Path=/; Max-Age=600; SameSite=None; Secure'
        : '; Path=/; Max-Age=600; SameSite=Lax';

      const readCookie = (name) => {
        const prefix = name + '=';
        const item = document.cookie.split(';').map(x => x.trim()).find(x => x.startsWith(prefix));
        return item ? decodeURIComponent(item.slice(prefix.length)) : '';
      };

      const mode = component.data?.mode || 'read';
      const wantTicket = component.data?.ticket || '';
      const wantGuest = component.data?.guest || '';

      try {
        if (wantTicket) {
          document.cookie = 'football_login=' + encodeURIComponent(wantTicket) + cookieAttrs;
        }
        if (wantGuest) {
          document.cookie = 'football_guest=' + encodeURIComponent(wantGuest) + cookieAttrs;
        }
        ticket = readCookie('football_login');
        guest = readCookie('football_guest');
      } catch (_) {}

      try {
        if (wantTicket) {
          sessionStorage.setItem('football_login_ticket', wantTicket);
          if (!ticket) ticket = sessionStorage.getItem('football_login_ticket') || '';
        } else if (!ticket) {
          ticket = sessionStorage.getItem('football_login_ticket') || '';
        }
        if (wantGuest) {
          sessionStorage.setItem('football_guest_instance', wantGuest);
          if (!guest) guest = sessionStorage.getItem('football_guest_instance') || '';
        } else if (!guest) {
          guest = sessionStorage.getItem('football_guest_instance') || '';
        }
      } catch (_) {}

      try {
        if (wantTicket) {
          localStorage.setItem('football_login_ticket', wantTicket);
          if (!ticket) ticket = localStorage.getItem('football_login_ticket') || '';
        } else if (!ticket) {
          ticket = localStorage.getItem('football_login_ticket') || '';
        }
        if (wantGuest) {
          localStorage.setItem('football_guest_instance', wantGuest);
          if (!guest) guest = localStorage.getItem('football_guest_instance') || '';
        } else if (!guest) {
          guest = localStorage.getItem('football_guest_instance') || '';
        }
      } catch (_) {}

      if (wantTicket && ticket !== wantTicket) {
        error = 'storage_blocked';
      }
      const payload = JSON.stringify({ ticket, guest, error });
      const sentKey = mode + '|' + wantTicket + '|' + wantGuest;
      window.__tlStorageSent = window.__tlStorageSent || {};
      if (window.__tlStorageSent[sentKey] === payload) {
        return;
      }
      window.__tlStorageSent[sentKey] = payload;
      component.setStateValue('payload', payload);
    }""",
)


def _parse_storage_payload(raw):
    if raw is None:
        return None
    if isinstance(raw, dict):
        return raw
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else {}
    except Exception:
        return {}


def watch_server_restart():
    from urllib.parse import urlparse
    if urlparse(st.context.url).hostname not in ('localhost','127.0.0.1','::1'):
        return
    import json
    instance = json.dumps(login_server_instance())
    st.html('''<script>
    try {
      const current = INSTANCE;
      const previous = sessionStorage.getItem('football_server_instance');
      sessionStorage.setItem('football_server_instance', current);
      if (previous && previous !== current) {
        sessionStorage.removeItem('football_login_ticket');
        sessionStorage.removeItem('football_restore_attempt');
        document.cookie='football_login=; Path=/; Max-Age=0; SameSite=Lax';
        document.cookie='football_guest=; Path=/; Max-Age=0; SameSite=Lax';
        window.location.replace('/?restart=1');
      }
    } catch (_) {}
    </script>'''.replace('INSTANCE', instance), unsafe_allow_javascript=True)


def restore_login():
    if st.session_state.get('_explicit_logout'):
        clear_login_cookie()
        return False
    if st.session_state.get('login_user'):
        return False
    from urllib.parse import unquote
    token=unquote(st.context.cookies.get('football_login') or '')
    if not token:
        stored = login_storage_component(
            data={'mode': 'read'},
            default={'payload': None},
            key='login_storage_read',
            on_payload_change=lambda: None,
        )
        payload = _parse_storage_payload(getattr(stored, 'payload', None))
        if payload is None:
            st.stop()  # Wait for browser storage before deciding the user is logged out.
        token = payload.get('ticket') or ''
        if not token:
            if payload.get('guest') == login_server_instance():
                st.session_state.guest = True
                st.session_state['_persisted_guest'] = login_server_instance()
            return False
    instance, separator, token = token.partition(':')
    if not separator or instance != login_server_instance():
        clear_login_cookie()
        return False
    from src.backend.core.vote_token import identify
    from src.backend.database.db import _get_database_url
    from fastapi import HTTPException
    import psycopg
    try:
        user_id=identify('Bearer '+token)
        with psycopg.connect(_get_database_url(),connect_timeout=10) as conn:
            user=conn.execute('SELECT user_id,username,nickname,my_team_external_id FROM users WHERE user_id=%s',(user_id,)).fetchone()
        if not user:return False
    except HTTPException:
        clear_login_cookie();return False
    except psycopg.Error:
        return False
    full_ticket=instance+':'+token
    st.session_state['_login_ticket']=full_ticket
    st.session_state['_persisted_ticket']=full_ticket
    st.session_state.login_user={'user_id':str(user[0]),'username':user[1],'nickname':user[2]}
    st.session_state.nickname=user[2]
    st.session_state.my_team_external_id=user[3]
    st.session_state.guest=False
    st.session_state.last_activity=time.time()
    return True

def persist_login():
    watch_server_restart()
    reset_previous_server_session()
    restore_login()
    if not st.session_state.get('login_user'):
        instance = login_server_instance()
        if st.context.cookies.get('football_guest') == instance:
            st.session_state.guest = True
            st.session_state['_persisted_guest'] = instance
        if st.session_state.get('guest') and st.session_state.get('_persisted_guest') != instance:
            stored = login_storage_component(
                data={'mode': 'write_guest', 'guest': instance},
                default={'payload': None},
                key='guest_storage_write',
                on_payload_change=lambda: None,
            )
            payload = _parse_storage_payload(getattr(stored, 'payload', None))
            if payload and payload.get('guest') == instance:
                st.session_state['_persisted_guest'] = instance
    user=st.session_state.get('login_user')
    if not user:return
    from src.backend.core.vote_token import issue_ticket
    ticket=st.session_state.get('_login_ticket')
    if not ticket:
        ticket=login_server_instance()+':'+issue_ticket(user['user_id'])
        st.session_state['_login_ticket']=ticket
    if st.session_state.get('_persisted_ticket') == ticket:
        return
    stored=login_storage_component(
        data={'mode': 'write', 'ticket': ticket},
        default={'payload': None},
        key='login_storage_write',
        on_payload_change=lambda: None,
    )
    payload = _parse_storage_payload(getattr(stored, 'payload', None))
    if payload is None:
        st.stop()
    if payload.get('error'):
        st.error('브라우저 쿠키 및 저장소를 사용할 수 없습니다. 사이트 쿠키/저장소 허용 후 다시 시도해주세요.')
        st.stop()
    if payload.get('ticket') != ticket:
        st.stop()
    st.session_state['_persisted_ticket'] = ticket



def init_session_timer():
    """로그인 성공 시 타이머 초기화"""

    st.session_state.last_activity = time.time()


def update_activity():
    """사용자 활동 시간 갱신"""

    st.session_state.last_activity = time.time()

def get_remaining_time():
    """남은 자동 로그아웃 시간 계산"""

    last_activity = st.session_state.get("last_activity")

    if last_activity is None:
        return 0

    elapsed = time.time() - last_activity

    remaining = SESSION_TIMEOUT - elapsed

    return max(0, int(remaining))


def logout_user():
    """로그아웃 및 세션 초기화"""

    st.session_state.pop('_login_ticket', None)
    st.session_state.pop('_persisted_ticket', None)
    st.session_state.pop('_persisted_guest', None)
    st.session_state['_explicit_logout']=True
    clear_login_cookie()
    st.session_state.login_user = None
    st.session_state.nickname = None
    st.session_state.my_team_external_id = None
    st.session_state.guest = False
    st.session_state.change_my_team = False

    st.session_state.pop("last_activity", None)

    st.switch_page("app.py")


def check_session_timeout():
    """자동 로그아웃 검사"""

    # 비회원은 자동 로그아웃 타이머 적용 제외
    if not st.session_state.get("login_user"):
        return

    remaining = get_remaining_time()

    if remaining <= 0:
        logout_user()


ACTIVITY_HTML = """
<div id="session-timer" style="
    display: inline-flex;
    align-items: center;
    gap: 6px;
    padding: 6px 10px;
    border-radius: 6px;
    background: var(--secondary-background-color);
    color: var(--text-color);
    font-size: 14px;
    font-weight: 600;
    white-space: nowrap;
">
    <span>◷</span>
    <span id="timer-text">10:00</span>
</div>
"""

ACTIVITY_JS = """
export default function(component) {
    const { data, setStateValue, setTriggerValue } = component;

    let lastActivity = Date.now();
    let lastReported = 0;
    let expired = false;

    const timeout = data.timeout * 1000;
    const timer = component.parentElement.querySelector("#timer-text");
    const timerBox = component.parentElement.querySelector("#session-timer");

    function reportActivity() {
        const now = Date.now();

        lastActivity = now;

        // Python에 너무 자주 전달하지 않도록 3초 간격 제한
        if (now - lastReported >= 3000) {
            lastReported = now;
            setStateValue("activity", now);
        }
    }

    function handleActivity() {
        if (expired) return;
        reportActivity();
    }

    const events = [
        "mousemove",
        "mousedown",
        "click",
        "keydown",
        "scroll",
        "touchstart",
        "pointerdown"
    ];

    events.forEach(event => {
        document.addEventListener(event, handleActivity, {
            passive: true
        });
    });

    function updateTimer() {
        const elapsed = Date.now() - lastActivity;
        const remaining = Math.max(0, timeout - elapsed);

        const seconds = Math.ceil(remaining / 1000);
        const minutes = Math.floor(seconds / 60);
        const restSeconds = seconds % 60;

        timer.textContent =
            String(minutes).padStart(2, "0") + ":" +
            String(restSeconds).padStart(2, "0");

        if (remaining <= 60000) {
            timerBox.style.color = "#E05252";
        }

        if (remaining <= 0 && !expired) {
            expired = true;
            setTriggerValue("expired", true);
        }
    }

    updateTimer();

    const interval = setInterval(updateTimer, 1000);

    return () => {
        events.forEach(event => {
            document.removeEventListener(event, handleActivity);
        });

        clearInterval(interval);
    };
}
"""


activity_component = st.components.v2.component(
    name="session_activity_monitor",
    html=ACTIVITY_HTML,
    js=ACTIVITY_JS
)

@st.fragment          # [추가] 활동 감지 rerun 이 타이머 부분만 다시 실행 (페이지 전체 X)
def show_activity_monitor():
    """로그인 회원의 활동 감지 및 타이머 표시"""

    if not st.session_state.get("login_user"):
        return

    activity_component(
        data={
            "timeout": SESSION_TIMEOUT
        },
        default={
            "activity": 0
        },
        key="session_activity_monitor",
        on_activity_change=update_activity,
        on_expired_change=logout_user
    )
