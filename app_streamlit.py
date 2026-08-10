import os
import sys
import threading
import time
import urllib.request
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE_DIR))

import streamlit as st

st.set_page_config(
    page_title="OS - Clínica do Reparo",
    page_icon="🛠️",
    layout="wide",
    initial_sidebar_state="collapsed"
)

SERVER_PORT = int(os.environ.get("OS_SERVER_PORT", "8502"))
SERVER_URL = f"http://localhost:{SERVER_PORT}"

def _start_wsgi_server():
    try:
        from waitress import serve
        from wsgi import app
        serve(app, host="127.0.0.1", port=SERVER_PORT, threads=8)
    except Exception:
        try:
            from app import app, init_db
            with app.app_context():
                init_db()
            app.run(host="127.0.0.1", port=SERVER_PORT, debug=False, use_reloader=False)
        except Exception as e:
            st.error(f"Falha ao iniciar servidor Flask: {e}")

def _health_check(max_attempts=30, wait_sec=1.2):
    for _ in range(max_attempts):
        try:
            req = urllib.request.Request(SERVER_URL, method="HEAD")
            with urllib.request.urlopen(req, timeout=2) as resp:
                if 200 <= resp.status < 500:
                    return True
        except Exception:
            pass
        time.sleep(wait_sec)
    return False

SERVER_KEY = "os_flask_server_started_v1"

if SERVER_KEY not in st.session_state:
    st.session_state[SERVER_KEY] = False

if not st.session_state[SERVER_KEY]:
    with st.spinner("Iniciando sistema... (primeiro acesso demora ~30s)"):
        t = threading.Thread(target=_start_wsgi_server, daemon=True)
        t.start()
        ok = _health_check()
        if ok:
            st.session_state[SERVER_KEY] = True
            st.rerun()
        else:
            st.error("Nao foi possivel iniciar o servidor backend. Verifique os logs.")
            st.stop()

st.markdown(
    f"""
    <style>
      .stApp {{ margin:0; padding:0; }}
      section[data-testid="stSidebar"] {{ display:none !important; }}
      header[data-testid="stHeader"] {{ display:none !important; }}
      .block-container {{ padding: 0 !important; max-width: 100% !important; }}
      iframe.os-frame {{ width:100%; border:none; min-height: calc(100vh - 8px); }}
    </style>
    <iframe class="os-frame" src="{SERVER_URL}"></iframe>
    """,
    unsafe_allow_html=True,
)
