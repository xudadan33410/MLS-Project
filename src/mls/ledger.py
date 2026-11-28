"""One local ledger; amounts are stored as integer HKD cents."""
import sqlite3
from contextlib import closing
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

from mls.data.transactions import LABELS


def cents(value):
    return int((Decimal(str(value))*100).quantize(Decimal("1")))


def initialize(path):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS transactions(
            id INTEGER PRIMARY KEY, day TEXT NOT NULL, kind TEXT NOT NULL,
            description TEXT NOT NULL, category TEXT NOT NULL, cents INTEGER NOT NULL CHECK(cents>0))""")
        db.execute("""CREATE TABLE IF NOT EXISTS plan(
            id INTEGER PRIMARY KEY CHECK(id=1), budget INTEGER NOT NULL, savings INTEGER NOT NULL,
            debt INTEGER NOT NULL, reserve INTEGER NOT NULL, goal INTEGER NOT NULL)""")
        example = Path(path).name == "example.sqlite"
        defaults = (5000000,2000000,1500000) if example else (0,0,0)
        db.execute("INSERT OR IGNORE INTO plan VALUES(1,1200000,?,0,?,?)", defaults)


def add(path, day, kind, description, category, amount):
    value = cents(amount)
    if not description.strip() or value <= 0 or kind not in ("收入","支出","转账"):
        raise ValueError("请填写交易描述并输入正数金额。")
    if kind == "支出" and category not in LABELS:
        raise ValueError("请选择有效的支出类别。")
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("INSERT INTO transactions(day,kind,description,category,cents) VALUES(?,?,?,?,?)",
                   (date.fromisoformat(str(day)).isoformat(),kind,description.strip(),category if kind=="支出" else kind,value))


def rows(path):
    with closing(sqlite3.connect(path)) as db:
        db.row_factory = sqlite3.Row
        return [dict(r) for r in db.execute("SELECT * FROM transactions ORDER BY day DESC,id DESC")]


def correct(path, rid, category):
    if category not in LABELS:
        raise ValueError("无效类别")
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("UPDATE transactions SET category=? WHERE id=? AND kind='支出'", (category,rid))


def plan(path):
    with closing(sqlite3.connect(path)) as db:
        return [v/100 for v in db.execute("SELECT budget,savings,debt,reserve,goal FROM plan").fetchone()]


def save_plan(path, values):
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("UPDATE plan SET budget=?,savings=?,debt=?,reserve=?,goal=? WHERE id=1", [cents(x) for x in values])


def sample(path, today):
    # Explicit opt-in, one atomic seed only for an empty ledger.
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS demo_setup (id INTEGER PRIMARY KEY CHECK(id=1))")
        if db.execute("SELECT 1 FROM demo_setup").fetchone():
            return
        db.execute("INSERT INTO demo_setup VALUES(1)")
        if db.execute("SELECT 1 FROM transactions LIMIT 1").fetchone():
            return
        examples = [
            (0,"收入","Monthly salary","收入",2400000), (1,"支出","HillHomes rent","住房",710000),
            (3,"支出","GreenCart grocery","食品杂货",48250), (4,"转账","Savings transfer","转账",200000),
            (6,"支出","JadeBowl lunch","餐饮",8600), (7,"支出","HarborRail fare","交通",3450),
            (8,"支出","MoonCinema ticket","娱乐",10500), (9,"支出","MintCafe dinner","餐饮",18800)]
        db.executemany("INSERT INTO transactions(day,kind,description,category,cents) VALUES(?,?,?,?,?)",
                       [(min(today,today.replace(day=1)+timedelta(days=i)).isoformat(),kind,desc,cat,n)
                        for i,kind,desc,cat,n in examples])
