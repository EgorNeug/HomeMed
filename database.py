"""Хранение данных. Все операции с аптечкой ограничены номером владельца."""
import sqlite3
import os
from pathlib import Path
from contextlib import contextmanager
from datetime import date

DB = Path(os.getenv('HOMEMED_DB', str(Path(__file__).with_name('user_meds.db'))))

@contextmanager
def connection():
    # Открываем соединение на одну операцию, сохраняем изменения и закрываем его.
    DB.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB, timeout=20)
    conn.row_factory = sqlite3.Row
    conn.execute('PRAGMA foreign_keys=ON')
    try:
        with conn:
            yield conn
    finally:
        conn.close()


def init_db():
    # Создаем пустые таблицы. Никаких тестовых лекарств не добавляем.
    with connection() as c:
        c.executescript('''
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY, email TEXT UNIQUE NOT NULL,
            age INTEGER DEFAULT 15, weight REAL DEFAULT 55, sex TEXT DEFAULT 'Женский',
            enabled INTEGER DEFAULT 0, days TEXT DEFAULT '30,7,1');
        CREATE TABLE IF NOT EXISTS meds (
            id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL REFERENCES users(id),
            name TEXT NOT NULL, expiry TEXT NOT NULL, quantity INTEGER NOT NULL CHECK(quantity>=0));
        CREATE TABLE IF NOT EXISTS codes (
            email TEXT PRIMARY KEY, digest TEXT NOT NULL, issued INTEGER NOT NULL,
            attempts INTEGER DEFAULT 0);
        CREATE TABLE IF NOT EXISTS limits (
            kind TEXT NOT NULL, subject TEXT NOT NULL, stamp INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS sent (
            med_id INTEGER REFERENCES meds(id) ON DELETE CASCADE,
            threshold INTEGER, PRIMARY KEY(med_id, threshold));
        ''')


def profile(uid):
    # Возвращаем только профиль авторизованного пользователя.
    with connection() as c:
        return c.execute('SELECT * FROM users WHERE id=?', (uid,)).fetchone()


def save_profile(uid, age, weight, sex, enabled, days):
    # Настройки сохраняются в той же базе, что и лекарства.
    with connection() as c:
        c.execute('UPDATE users SET age=?,weight=?,sex=?,enabled=?,days=? WHERE id=?',
                  (age, weight, sex, int(enabled), ','.join(map(str, days)), uid))


def get_meds(uid):
    # WHERE user_id не позволяет увидеть чужие записи.
    with connection() as c:
        return c.execute('SELECT * FROM meds WHERE user_id=? ORDER BY expiry,id', (uid,)).fetchall()


def add_med(uid, name, expiry, quantity):
    # Каждая упаковка или партия имеет собственного владельца и срок.
    with connection() as c:
        c.execute('INSERT INTO meds(user_id,name,expiry,quantity) VALUES(?,?,?,?)',
                  (uid, name, expiry.isoformat(), quantity))


def update_quantity(uid, mid, quantity):
    # Проверяем владельца даже при изменении записи.
    with connection() as c:
        c.execute('UPDATE meds SET quantity=? WHERE id=? AND user_id=?', (quantity, mid, uid))


def delete_med(uid, mid):
    # При удалении автоматически исчезают отметки об уведомлениях этой партии.
    with connection() as c:
        c.execute('DELETE FROM meds WHERE id=? AND user_id=?', (mid, uid))


def remaining(med):
    # Разница двух дат дает количество оставшихся дней.
    return (date.fromisoformat(med['expiry']) - date.today()).days
