import streamlit as st
from src.frontend.prediction_view import render_prediction

st.set_page_config(page_title='AI 승부 예측',page_icon='⚽',layout='wide')
render_prediction()
