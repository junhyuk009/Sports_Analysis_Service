# 선수 상세 정보 페이지 >> 팀 상세정보 페이지
import streamlit as st
import psycopg
from pathlib import Path
from common.header import show_header
from src.backend.database.db import DATABASE_URL, SQL_DIR
from common.style import hide_sidebar

show_header() # 상단 바
hide_sidebar() # 사이드바 숨김

st.title("Player Information")