# 공통 스타일
import streamlit as st
from pathlib import Path

def hide_sidebar():
    """Streamlit 기본 사이드바 숨기기"""

    st.markdown("""
        <style>
            [data-testid="stSidebar"] {
                display: none;
            }

            [data-testid="collapsedControl"] {
                display: none;
            }
        </style>
    """, unsafe_allow_html=True)

STYLE_DIR = Path(__file__).resolve().parents[1] / "styles"

def load_css(filename):
    path = STYLE_DIR / filename

    if not path.is_file():
        st.error(f"CSS 파일 없음: {path}")
        return

    st.html(path)
