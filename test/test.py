import requests
import json
from pathlib import Path
import streamlit as st
from dotenv import load_dotenv


def _valid_project_seq(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        value = int(value)
        return value if value > 0 else None
    except (TypeError, ValueError):
        return None

print(_valid_project_seq(456319))



test ={
    'videos': [], 'selected': 0, 'selection': None,
    'project_seq': None, 'progress': None, 'result_url': None,
    'error': None, 'notice': None, 'response': None
}

test['project_seq'] = 438143

print(test['project_seq'])





















