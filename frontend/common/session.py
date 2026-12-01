# 세션(비활동시간)만료 - 자동 로그아웃
import time
import streamlit as st


# 자동 로그아웃 기준 (초)
SESSION_TIMEOUT = 600

# 로그아웃 전 경고 기준 (초)
WARNING_TIME = 60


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
