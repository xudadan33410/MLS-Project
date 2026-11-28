"""Shared visual language for the local sled-dog pocket journal."""
import base64
from functools import lru_cache
from html import escape
from pathlib import Path

import streamlit as st
import streamlit.components.v1 as components

ASSETS = Path(__file__).parent / "assets"
THEMES = {
    "青柚海港": ("#e5efe6", "#f7f8ed", "#234f45", "#dbe9da"),
    "蜜桃日落": ("#f6e7df", "#fff7ec", "#79464a", "#f5dfd6"),
    "蓝莓汽水": ("#e9e8f2", "#f8f6fe", "#534b78", "#e6e1f5"),
}
DOGS = {
    "存钱": ("malamute", "阿拉斯加", "核对余额时，点「设置总存款」填入实际总额，账本会自动算出差额。"),
    "消费": ("husky", "哈士奇", "地点尽量用同一个写法，切到「按地点」就能看出这个月常去哪家店。"),
    "用钱计划": ("samoyed", "萨摩耶", "想出门就填街区或想吃的菜。要留生活费、攒目标或还欠款，切换到「理财试算」选用途。"),
}
ICONS = {
    "paw": "pets", "wallet": "account_balance_wallet", "trail": "route",
    "receipt": "receipt_long", "flag": "flag", "compass": "explore", "bowl": "ramen_dining",
    "chart": "show_chart", "notebook": "book_2", "tag": "sell", "clock": "schedule",
    "ticket": "confirmation_number", "coins": "savings", "flask": "science",
    "calendar": "calendar_month", "target": "my_location", "edit": "edit_note",
}


@lru_cache(maxsize=12)
def sticker(name):
    content = (ASSETS / f"{name}.webp").read_bytes()
    return "data:image/webp;base64," + base64.b64encode(content).decode("ascii")


def style(theme, motion, page="存钱"):
    sky, paper, ink, wash = THEMES[theme]
    tokens = f"--sky:{sky};--paper:{paper};--deep:{ink};--wash:{wash};"
    for dog, _, _ in DOGS.values():
        tokens += f'--{dog}:url("{sticker(dog + "-icon")}");'
    dog = DOGS[page][0]
    accents = {"malamute": "#ffe0a0", "husky": "#ffd6c4", "samoyed": "#cceaf0"}
    tokens += f"--button-dog:var(--{dog});--button-tag:{accents[dog]};"
    if motion:
        tokens += "--pup-hello:rotate(-10deg) translateY(-2px);--pup-tap:translateY(2px) scale(.93);"
    css = (ASSETS / "journal.css").read_text(encoding="utf-8")
    still = "" if motion else ".st-key-journalnav label::before {transition:none!important;transform:none!important}"
    st.html(f"<style>:root{{{tokens}}}\n{css}\n{still}</style>")


def card_title(label, icon):
    glyph = ICONS[icon]
    st.html(f'<h3 class="card-title"><span class="card-glyph" aria-hidden="true">{glyph}</span>'
            f'<span>{escape(label)}</span></h3>')


def brand(today):
    return f"""<div class="brand">
      <span class="brand-mark"><img src="{sticker('samoyed-icon')}" alt=""></span>
      <div><strong>口袋手记</strong><small>Where’s My Money?</small></div>
      <time datetime="{today.isoformat()}">{today:%Y.%m.%d}</time>
    </div>"""


def page_pet(page, theme, motion):
    """Render the active page's pet beside its form. Touches stay in the iframe."""
    dog, name, tip = DOGS[page]
    markup = (ASSETS / "page_pet.html").read_text(encoding="utf-8")
    tokens = {
        "@@BREED@@": dog, "@@NAME@@": escape(name), "@@INK@@": THEMES[theme][2],
        "@@MOTION@@": "on" if motion else "off",
        "@@IDLE_IMAGE@@": sticker(dog), "@@PET_IMAGE@@": sticker(f"{dog}-pet"),
    }
    for token, value in tokens.items():
        markup = markup.replace(token, value)
    components.html(markup, height=190, scrolling=False)
    scene = sticker(f"{dog}-scene")
    st.html(f'<style>.st-key-pagepet {{background-image:url("{scene}");}}</style>'
            f'<details class="pet-tip"><summary aria-label="{escape(name)}的{escape(page)}小贴士">'
            f'{escape(page)}小贴士</summary><p>{escape(tip)}</p></details>')
