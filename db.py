import sqlite3
import os

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "club.db")
VALID_TYPES = ("麻将", "象棋", "扑克", "四子棋", "其他")


def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    conn = get_conn()
    c = conn.cursor()
    c.executescript("""
        CREATE TABLE IF NOT EXISTS members (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nickname TEXT NOT NULL,
            phone TEXT NOT NULL,
            points INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS activities (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            date TEXT NOT NULL,
            type TEXT NOT NULL CHECK(type IN ('麻将','象棋','扑克','四子棋','其他')),
            reward_points INTEGER NOT NULL CHECK(reward_points > 0)
        );
        CREATE TABLE IF NOT EXISTS checkins (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            member_id INTEGER NOT NULL,
            activity_id INTEGER NOT NULL,
            created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')),
            FOREIGN KEY (member_id) REFERENCES members(id),
            FOREIGN KEY (activity_id) REFERENCES activities(id),
            UNIQUE(member_id, activity_id)
        );
        CREATE TABLE IF NOT EXISTS exchanges (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            member_id INTEGER NOT NULL,
            prize_name TEXT NOT NULL,
            points_cost INTEGER NOT NULL CHECK(points_cost > 0),
            created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')),
            FOREIGN KEY (member_id) REFERENCES members(id)
        );
        CREATE TABLE IF NOT EXISTS point_records (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            member_id INTEGER NOT NULL,
            change_amount INTEGER NOT NULL,
            change_type TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT (datetime('now','localtime')),
            FOREIGN KEY (member_id) REFERENCES members(id)
        );
    """)
    conn.commit()
    conn.close()


def add_member(nickname, phone):
    conn = get_conn()
    try:
        c = conn.cursor()
        c.execute("INSERT INTO members (nickname, phone, points) VALUES (?, ?, 0)", (nickname, phone))
        conn.commit()
        return c.lastrowid
    finally:
        conn.close()


def list_members():
    conn = get_conn()
    try:
        c = conn.cursor()
        c.execute("SELECT id, nickname, phone, points FROM members ORDER BY id")
        return [dict(row) for row in c.fetchall()]
    finally:
        conn.close()


def delete_member(member_id):
    conn = get_conn()
    try:
        c = conn.cursor()
        c.execute("DELETE FROM members WHERE id = ?", (member_id,))
        conn.commit()
        return c.rowcount
    finally:
        conn.close()


def add_activity(name, date, atype, reward_points):
    if atype not in VALID_TYPES:
        return None, "无效的活动类型"
    if not isinstance(reward_points, int) or reward_points <= 0:
        return None, "积分奖励必须为正整数"
    conn = get_conn()
    try:
        c = conn.cursor()
        c.execute("INSERT INTO activities (name, date, type, reward_points) VALUES (?, ?, ?, ?)",
                  (name, date, atype, reward_points))
        conn.commit()
        return c.lastrowid, None
    finally:
        conn.close()


def list_activities():
    conn = get_conn()
    try:
        c = conn.cursor()
        c.execute("SELECT id, name, date, type, reward_points FROM activities ORDER BY date DESC, id DESC")
        return [dict(row) for row in c.fetchall()]
    finally:
        conn.close()


def delete_activity(activity_id):
    conn = get_conn()
    try:
        c = conn.cursor()
        c.execute("DELETE FROM activities WHERE id = ?", (activity_id,))
        conn.commit()
        return c.rowcount
    finally:
        conn.close()


def checkin(member_id, activity_id):
    conn = get_conn()
    try:
        c = conn.cursor()
        c.execute("SELECT id FROM checkins WHERE member_id = ? AND activity_id = ?",
                  (member_id, activity_id))
        if c.fetchone():
            return None, "该会员已签到过此活动"
        c.execute("SELECT reward_points, name FROM activities WHERE id = ?", (activity_id,))
        row = c.fetchone()
        if not row:
            return None, "活动不存在"
        reward = row["reward_points"]
        activity_name = row["name"]
        conn.execute("BEGIN")
        try:
            c.execute("INSERT INTO checkins (member_id, activity_id) VALUES (?, ?)", (member_id, activity_id))
            c.execute("UPDATE members SET points = points + ? WHERE id = ?", (reward, member_id))
            desc = f"签到活动: {activity_name}"
            c.execute("INSERT INTO point_records (member_id, change_amount, change_type, description) VALUES (?, ?, '签到获得', ?)",
                      (member_id, reward, desc))
            conn.commit()
            return reward, None
        except Exception:
            conn.rollback()
            raise
    finally:
        conn.close()


def exchange(member_id, prize_name, points_cost):
    conn = get_conn()
    try:
        c = conn.cursor()
        c.execute("SELECT points FROM members WHERE id = ?", (member_id,))
        row = c.fetchone()
        if not row:
            return None, "会员不存在"
        current = row["points"]
        if current < points_cost:
            shortage = points_cost - current
            return shortage, f"积分不足，还差{shortage}积分"
        conn.execute("BEGIN")
        try:
            c.execute("UPDATE members SET points = points - ? WHERE id = ?", (points_cost, member_id))
            c.execute("INSERT INTO exchanges (member_id, prize_name, points_cost) VALUES (?, ?, ?)",
                      (member_id, prize_name, points_cost))
            desc = f"兑换奖品: {prize_name}"
            c.execute("INSERT INTO point_records (member_id, change_amount, change_type, description) VALUES (?, ?, '兑换消耗', ?)",
                      (member_id, -points_cost, desc))
            conn.commit()
            return points_cost, None
        except Exception:
            conn.rollback()
            raise
    finally:
        conn.close()


def get_point_records(member_id):
    conn = get_conn()
    try:
        c = conn.cursor()
        c.execute(
            "SELECT id, change_amount, change_type, description, created_at FROM point_records WHERE member_id = ? ORDER BY created_at DESC, id DESC",
            (member_id,))
        return [dict(row) for row in c.fetchall()]
    finally:
        conn.close()


def get_monthly_stats():
    conn = get_conn()
    try:
        c = conn.cursor()
        c.execute("""
            SELECT a.type, COUNT(ci.id) AS count
            FROM checkins ci
            JOIN activities a ON ci.activity_id = a.id
            WHERE strftime('%Y-%m', ci.created_at) = strftime('%Y-%m', 'now', 'localtime')
            GROUP BY a.type
            ORDER BY count DESC
        """)
        return [dict(row) for row in c.fetchall()]
    finally:
        conn.close()


def get_member_by_id(member_id):
    conn = get_conn()
    try:
        c = conn.cursor()
        c.execute("SELECT id, nickname, phone, points FROM members WHERE id = ?", (member_id,))
        row = c.fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def get_checkins_by_activity(activity_id):
    conn = get_conn()
    try:
        c = conn.cursor()
        c.execute("""
            SELECT ci.id, ci.member_id, m.nickname, ci.created_at
            FROM checkins ci
            JOIN members m ON ci.member_id = m.id
            WHERE ci.activity_id = ?
            ORDER BY ci.created_at DESC
        """, (activity_id,))
        return [dict(row) for row in c.fetchall()]
    finally:
        conn.close()
