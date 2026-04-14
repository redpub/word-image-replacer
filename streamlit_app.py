import streamlit as st

home = st.Page("pages/home.py", title="主頁", icon="🖼️", default=True)

pg = st.navigation([home])
pg.run()
