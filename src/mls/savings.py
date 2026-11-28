"""A local savings account. Money values in this module are integer HKD cents."""
from collections import defaultdict
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import date, timedelta
import sqlite3


@contextmanager
def connection(path, *, write=False):
    with closing(sqlite3.connect(path, timeout=10)) as db, db:
        db.row_factory = sqlite3.Row
        # Take one consistent view for balance reads and read-modify-write operations.
        db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        yield db


def initialize(path, today, book):
    with connection(path, write=True) as db:
        db.execute("""CREATE TABLE IF NOT EXISTS savings_goal(
            id INTEGER PRIMARY KEY CHECK(id=1), name TEXT NOT NULL,
            target_cents INTEGER NOT NULL CHECK(target_cents>=0), opened TEXT NOT NULL)""")
        db.execute("""CREATE TABLE IF NOT EXISTS savings_entry(
            id INTEGER PRIMARY KEY, day TEXT NOT NULL, kind TEXT NOT NULL,
            amount INTEGER NOT NULL, note TEXT NOT NULL,
            CHECK ((kind='存入' AND amount>0) OR (kind='余额校准' AND amount<>0)))""")
        if db.execute("SELECT 1 FROM savings_goal WHERE id=1").fetchone():
            return
        example = book == "示例账本"
        opened = today - timedelta(days=28) if example else today
        db.execute("INSERT INTO savings_goal VALUES(1,?,?,?)",
                   ("六万元储蓄挑战" if example else "我的储蓄目标", 6000000 if example else 0, opened.isoformat()))
        # On first use of an untouched demo balance only, split its synthetic
        # HK$50,000 into an opening balance and dated deposits. Preserve the total.
        if example and db.execute("SELECT savings FROM plan WHERE id=1").fetchone()[0] == 5000000:
            entries = [(24,30000,"把通勤省下的钱存起来"),(16,75000,"本月第一笔存款"),
                       (8,120000,"工资到账，存一部分"),(2,15000,"周末零钱入罐")]
            db.execute("UPDATE plan SET savings=savings-? WHERE id=1", (sum(x[1] for x in entries),))
            db.executemany("INSERT INTO savings_entry(day,kind,amount,note) VALUES(?,'存入',?,?)",
                           [((today-timedelta(days=d)).isoformat(),v,n) for d,v,n in entries])


@dataclass(frozen=True)
class Snapshot:
    opening_cents: int
    total_cents: int
    month_cents: int
    goal_cents: int
    goal_name: str
    entries: list
    history: list


def snapshot(path, today):
    with connection(path) as db:
        opening = db.execute("SELECT savings FROM plan WHERE id=1").fetchone()[0]
        goal = db.execute("SELECT * FROM savings_goal WHERE id=1").fetchone()
        rows = [dict(row) for row in db.execute(
            "SELECT * FROM savings_entry WHERE day<=? ORDER BY day,id", (today.isoformat(),))]
    by_day = defaultdict(int)
    for row in rows:
        by_day[row["day"]] += row["amount"]
    opened = date.fromisoformat(goal["opened"])
    # Include the value immediately before the first deposit even for backfills.
    if rows:
        opened = min(opened, date.fromisoformat(rows[0]["day"])-timedelta(days=1))
    balance = opening
    history = [(min(today,opened).isoformat(),balance)]
    for day, change in sorted(by_day.items()):
        balance += change
        history.append((day,balance))
    if history[-1][0] < today.isoformat():
        history.append((today.isoformat(),balance))
    month = today.strftime("%Y-%m")
    deposited = sum(r["amount"] for r in rows if r["kind"]=="存入" and r["day"].startswith(month))
    return Snapshot(opening, balance, deposited, goal["target_cents"], goal["name"], rows[::-1], history)


def check_amount(amount, *, allow_zero=False):
    if type(amount) is not int or not (0 if allow_zero else 1) <= amount <= 99999999999999:
        raise ValueError("请输入有效的港币金额，精确到分。")


def set_goal(path, name, target_cents):
    check_amount(target_cents, allow_zero=True)
    with connection(path, write=True) as db:
        db.execute("UPDATE savings_goal SET name=?,target_cents=? WHERE id=1",
                   ((name.strip() or "我的储蓄目标")[:80],target_cents))


def deposit(path, today, day, amount, note="", entry_id=None):
    check_amount(amount)
    if day > today:
        raise ValueError("存款日期不能晚于今天。")
    args = (day.isoformat(),amount,note.strip()[:140])
    with connection(path, write=True) as db:
        if entry_id is None:
            db.execute("INSERT INTO savings_entry(day,amount,note,kind) VALUES(?,?,?,'存入')",args)
        else:
            count = db.execute("UPDATE savings_entry SET day=?,amount=?,note=? WHERE id=? AND kind='存入'",
                               (*args,entry_id)).rowcount
            if not count:
                raise ValueError("这笔存款已经不存在，请刷新记录。")
            check_history(db)


def check_history(db):
    negative = db.execute("""SELECT 1 FROM (
        SELECT (SELECT savings FROM plan WHERE id=1) +
        SUM(SUM(amount)) OVER(ORDER BY day) AS balance FROM savings_entry GROUP BY day
    ) WHERE balance<0 LIMIT 1""").fetchone()
    if negative:
        raise ValueError("这次修改会使后续某天的储蓄余额为负，请先核对该日的余额校准记录。")


def remove(path, entry_id):
    with connection(path, write=True) as db:
        removed = db.execute("DELETE FROM savings_entry WHERE id=?", (entry_id,)).rowcount
        if not removed:
            raise ValueError("这笔记录已经不存在。")
        check_history(db)


def reconcile(path, today, total, expected):
    """Adjust to a confirmed current balance, retaining every previous deposit."""
    check_amount(total, allow_zero=True)
    with connection(path, write=True) as db:
        current = db.execute("""SELECT savings + COALESCE((
            SELECT SUM(amount) FROM savings_entry WHERE day<=?),0) FROM plan WHERE id=1""",
                             (today.isoformat(),)).fetchone()[0]
        if current != expected:
            raise ValueError("账本余额已变化，请核对最新金额后再次保存。")
        if current == total:
            return False
        db.execute("INSERT INTO savings_entry(day,amount,note,kind) VALUES(?,?,?,'余额校准')",
                   (today.isoformat(), total-current, "核对实际存款余额"))
        return True
