import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]  # 프로젝트 루트

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import streamlit as st
from src.frontend.common.prediction_view import render_prediction

st.set_page_config(page_title='AI 승부 예측',page_icon='⚽',layout='wide')
render_prediction()
git add -A