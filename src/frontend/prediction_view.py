"""Figma Make 원본 React 화면을 팀 프로젝트 메뉴에 연결합니다."""
import os
import streamlit as st


def render_prediction():
    backend=os.getenv('API_BASE_URL','http://127.0.0.1:8000').rstrip('/')
    url=os.getenv('PREDICTION_UI_URL') or backend+'/prediction'
    st.iframe(url,height=1250)
    st.link_button('승부 예측 화면 크게 열기',url)
