# 공통 스타일
import streamlit as st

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
