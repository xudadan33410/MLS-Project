"""The three-page pocket journal; all personal ledger data stays on this device."""
import os
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]
from app import design
from mls import ledger
from mls import savings as saving_store

st.set_page_config(page_title="口袋手记 · Where’s My Money?", page_icon=str(design.ASSETS / "samoyed-icon.webp"), layout="wide")
today = datetime.now(ZoneInfo("Asia/Hong_Kong")).date()
local = Path(os.environ.get("MLS_DATA_DIR", ROOT / "data/local"))

with st.container(key="masthead"):
    brand, books, looks, tools = st.columns([3.1,1.2,.83,1.2], vertical_alignment="center")
    brand.html(design.brand(today))
    book = books.selectbox("当前账本", ["示例账本","我的账本"], label_visibility="collapsed")
    with looks.popover("换肤",icon=":material/palette:",use_container_width=True):
        with st.form("appearance", border=False, enter_to_submit=False):
            theme = st.radio("手记配色",list(design.THEMES),horizontal=False,key="journal_skin")
            motion = st.toggle("狗狗动效",value=True,key="journal_motion")
            if st.form_submit_button("确认应用外观"):
                st.session_state["journal-look"] = (theme, motion)
    if tools.button("训练实验室", icon=":material/science:", use_container_width=True):
        st.session_state.lab_open = not st.session_state.get("lab_open",False)
theme, motion = st.session_state.get("journal-look", (next(iter(design.THEMES)), True))
button_page = "消费" if st.session_state.get("lab_open") else st.session_state.get("section", "存钱")
design.style(theme, motion, button_page)

db = local / ("example.sqlite" if book == "示例账本" else "personal.sqlite")
ledger.initialize(db)
if book == "示例账本":
    ledger.sample(db,today)
saving_store.initialize(db,today,book)

if st.session_state.get("lab_open"):
    if st.button("返回手记", icon=":material/arrow_back:"):
        st.session_state.lab_open = False
        st.rerun()
    from app import lab
    with st.container(key="journalpaper"):
        lab.render(db=db)
else:
    with st.container(key="journalnav"):
        page = st.radio("手记导航",list(design.DOGS),horizontal=True,label_visibility="collapsed",key="section")
    with st.container(key="journalentry"):
        fields, illustration = st.columns([2.05, 1], gap="medium", vertical_alignment="center")
        entry_area = fields.container(key="entryfields")
        with illustration.container(key="pagepet"):
            design.page_pet(page, theme, motion)
    with st.container(key="journalpaper"):
        if page == "存钱":
            from app import savings
            savings.render(db,today,book,entry_area=entry_area)
        elif page == "消费":
            from app import spending
            def classify(description, precision):
                from app.lab import classify as predict
                return predict(description,precision)
            spending.render(db,today,book,classify,entry_area=entry_area)
        else:
            from app import plans
            plans.render(db,today,book,saving_store.snapshot(db,today).total_cents,entry_area=entry_area)
