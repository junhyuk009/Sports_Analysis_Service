import streamlit as st
from common.header import show_header
from common.style import hide_sidebar
from common.prediction_view import render_prediction

st.set_page_config(layout='wide',initial_sidebar_state='collapsed')
show_header()
hide_sidebar()
render_prediction()
