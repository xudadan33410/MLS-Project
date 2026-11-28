"""Spending entries and monthly summaries for a single local SQLite ledger."""
from collections import Counter
from contextlib import closing
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
import re
import sqlite3

from mls.data.transactions import LABELS


SUGGESTION_COLUMNS = ("suggested_category", "suggestion_source", "suggestion_run_id")


@dataclass(frozen=True)
class Suggestion:
    label: str | None
    source: str
    run_id: str | None = None


def initialize(path, sample=False):
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        columns = {row[1] for row in db.execute("PRAGMA table_info(transactions)")}
        for column in SUGGESTION_COLUMNS:
            if column not in columns:
                db.execute(f"ALTER TABLE transactions ADD COLUMN {column} TEXT")
        if "place" not in columns:
            db.execute("ALTER TABLE transactions ADD COLUMN place TEXT NOT NULL DEFAULT ''")
        # Only the bundled fixture descriptions have known merchants.
        if sample and "place" not in columns:
            merchants = {
                "HillHomes rent":"HillHomes", "GreenCart grocery":"GreenCart",
                "JadeBowl lunch":"JadeBowl", "HarborRail fare":"HarborRail",
                "MoonCinema ticket":"MoonCinema", "MintCafe dinner":"MintCafe",
            }
            db.executemany("UPDATE transactions SET place=? WHERE place='' AND description=? AND kind='支出'",
                           [(place, desc) for desc, place in merchants.items()])


def amount_cents(amount, *, allow_zero=False):
    try:
        raw = Decimal(str(amount))
        if not raw.is_finite() or raw < 0 or raw > Decimal("999999999.99"):
            raise ValueError
        value = int((raw * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
        if value == 0 and not allow_zero:
            raise ValueError
        return value
    except (InvalidOperation, ValueError, OverflowError):
        raise ValueError("请输入有效的港币金额，最高 HK$999,999,999.99。") from None


def add_or_edit(path, *, day, kind, place, description, category, amount, original=None, suggestion=None):
    if kind not in ("收入", "支出", "转账"):
        raise ValueError("无效的交易类型。")
    try:
        day = date.fromisoformat(str(day)).isoformat()
    except ValueError:
        raise ValueError("请选择有效日期。") from None
    place, description = place.strip(), description.strip()
    if kind == "支出" and not place and (original is None or original["place"]):
        raise ValueError("请填写消费地点或商户。")
    if kind == "支出" and category not in LABELS:
        raise ValueError("请选择消费类别。")
    if not (description or place):
        raise ValueError("请填写交易用途或来源。")
    if len(place) > 180 or len(description) > 300:
        raise ValueError("地点最多 180 字，用途最多 300 字。")
    fields = (day,kind,place,description or place,category if kind=="支出" else kind,amount_cents(amount))
    with closing(sqlite3.connect(path)) as db, db:
        if original is None:
            attribution = (None, None, None)
            if kind == "支出" and suggestion is not None and suggestion.label in LABELS:
                if suggestion.source == "federated" and suggestion.run_id:
                    attribution = (suggestion.label, suggestion.source, suggestion.run_id)
                elif suggestion.source in ("rule_zh", "rule_en"):
                    attribution = (suggestion.label, suggestion.source, None)
            cursor = db.execute(
                """INSERT INTO transactions(day, kind, place, description, category, cents,
                       suggested_category, suggestion_source, suggestion_run_id)
                   VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (*fields, *attribution),
            )
            return cursor.lastrowid
        db.execute("BEGIN IMMEDIATE")
        check_current(db,original)
        if (kind, place, description or place) != (original["kind"], original["place"], original["description"]):
            db.execute(
                """UPDATE transactions SET suggested_category=NULL, suggestion_source=NULL,
                       suggestion_run_id=NULL WHERE id=?""", (original["id"],)
            )
        db.execute("UPDATE transactions SET day=?,kind=?,place=?,description=?,category=?,cents=? WHERE id=?",
                   (*fields,original["id"]))
        return original["id"]


def check_current(db, original):
    db.row_factory = sqlite3.Row
    found = db.execute("SELECT * FROM transactions WHERE id=?", (original["id"],)).fetchone()
    fields = ("day","kind","place","description","category","cents") + tuple(
        key for key in SUGGESTION_COLUMNS if key in original.keys()
    )
    if not found or any(found[k] != original[k] for k in fields):
        raise ValueError("这笔记录已在另一窗口修改，刷新后再操作。")


def remove(path, original):
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        check_current(db, original)
        db.execute("DELETE FROM transactions WHERE id=?", (original["id"],))


def feedback_summary(path, run_id):
    """Count confirmed expense categories for one run in the currently selected book."""
    empty = {"reviewed": 0, "accepted": 0, "corrected": 0}
    if not run_id or not Path(path).is_file():
        return empty
    with closing(sqlite3.connect(path)) as db:
        columns = {row[1] for row in db.execute("PRAGMA table_info(transactions)")}
        if not columns.issuperset(SUGGESTION_COLUMNS):
            return empty
        reviewed, accepted = db.execute(
            """SELECT COUNT(*), COUNT(CASE WHEN category=suggested_category THEN 1 END)
               FROM transactions
               WHERE kind='支出' AND suggestion_source='federated' AND suggestion_run_id=?
                 AND suggested_category IS NOT NULL""", (run_id,)
        ).fetchone()
    return {"reviewed": reviewed, "accepted": accepted, "corrected": reviewed - accepted}


def set_budget(path, amount):
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("UPDATE plan SET budget=? WHERE id=1", (amount_cents(amount,allow_zero=True),))


def totals(records, month):
    current = [r for r in records if r["day"].startswith(month + "-")]
    expenses = [r for r in current if r["kind"] == "支出"]
    by_category, by_place, by_day = Counter(), Counter(), Counter()
    for r in expenses:
        by_category[r["category"]] += r["cents"]
        by_place[r["place"] or "地点待补"] += r["cents"]
        by_day[r["day"]] += r["cents"]
    return {"rows":current, "expenses":expenses, "spent":sum(by_category.values()),
            "income":sum(r["cents"] for r in current if r["kind"] == "收入"),
            "by_category":by_category,"by_place":by_place,"by_day":by_day}


KEYWORDS = {
    "餐饮":"奶茶 咖啡 饮茶 點心 点心 午餐 午饭 晚餐 晚饭 茶餐廳 茶餐厅 早餐 面馆 麵店 火锅 火鍋 面包 蛋糕 餐厅 餐廳 拉面 寿司 壽司",
    "交通":"地铁 港铁 港鐵 巴士 打车 的士 车费 車費 渡轮",
    "食品杂货":"超市 菜场 菜市场 买菜 水果 杂货 雜貨 百佳 惠康",
    "购物":"衣服 鞋子 购物 服装 波鞋 书包",
    "娱乐":"影院 电影 電影 音乐会 演唱会 门票 戏票",
    "住房":"房租 月租 租金 房貸 房贷",
    "水电":"水费 水費 电费 電費 煤气 宽带 寬頻",
    "健康":"药房 药店 诊所 医院 診所 藥房",
    "教育":"学费 學費 书店 课程 教材 課程",
    "旅行":"酒店 机票 機票 民宿 青旅",
}


def _chinese_rule(place, description):
    for text in (description,place):
        for label, words in KEYWORDS.items():
            if any(w in text for w in words.split()):
                return label
    return None


def review_suggestion(place, description, classify):
    """Prefer an identified experiment, then try local keyword rules in each language."""
    text = f"{place.strip()} {description.strip()}".strip()
    if text and classify is not None:
        prediction = classify(text, "INT8")
        if (isinstance(prediction, Suggestion) and prediction.source == "federated"
                and prediction.run_id and prediction.label in LABELS):
            return prediction

    chinese = _chinese_rule(place, description)
    if chinese:
        return Suggestion(chinese, "rule_zh")
    if re.search(r"[a-zA-Z]{2,}", text):
        from mls.models.classifier import rule
        label = rule(text)
        if label >= 0:
            return Suggestion(LABELS[label], "rule_en")
    return Suggestion(None, "unrecognized")


def suggest(place, description, classify):
    # Original tuple-based API used by earlier clients.
    chinese = _chinese_rule(place, description)
    if chinese:
        return chinese, "本地中文关键词"
    english = f"{place} {description}".strip()
    if re.search(r"[a-zA-Z]{2,}", english):
        return classify(english, "INT8")
    return None, None
