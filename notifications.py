"""Письма, одноразовые коды и ежедневная проверка сроков."""
import os
import time
import secrets
import hashlib
import hmac
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formataddr
from database import connection, init_db, remaining


def send_email(address, subject, message):
    # Пароль отправителя хранится вне исходного кода, в переменных окружения.
    host = os.environ['SMTP_HOST']
    sender = os.environ['SMTP_USER']
    password = os.environ['SMTP_PASSWORD']
    mail = EmailMessage()
    mail['From'] = formataddr(('HomeMed', sender))
    mail['To'] = address
    mail['Subject'] = subject
    mail.set_content(message)
    # TLS шифрует соединение с почтовым сервером.
    port = int(os.getenv('SMTP_PORT', '465'))
    context = ssl.create_default_context()
    if port == 465:
        with smtplib.SMTP_SSL(host, port, context=context, timeout=15) as smtp:
            smtp.login(sender, password)
            smtp.send_message(mail)
    else:
        with smtplib.SMTP(host, port, timeout=15) as smtp:
            smtp.starttls(context=context)
            smtp.login(sender, password)
            smtp.send_message(mail)


def digest(email, code):
    # В базе хранится не сам код, а его защищенный отпечаток.
    key = os.environ['HOMEMED_SECRET'].encode()
    return hmac.new(key, (email + ':' + code).encode(), hashlib.sha256).hexdigest()


def request_code(email):
    # Ограничиваем частоту писем для одного адреса и всего сайта.
    now = int(time.time())
    code = f'{secrets.randbelow(1000000):06d}'
    hashed = digest(email, code)
    with connection() as c:
        c.execute('BEGIN IMMEDIATE')
        c.execute('DELETE FROM limits WHERE stamp<?', (now-3600,))
        count = c.execute("SELECT count(*) FROM limits WHERE kind='login'").fetchone()[0]
        local = c.execute("SELECT count(*) FROM limits WHERE kind='login' AND subject=?", (email,)).fetchone()[0]
        recent = c.execute("SELECT 1 FROM limits WHERE kind='login' AND subject=? AND stamp>?", (email, now-60)).fetchone()
        if count >= 100 or local >= 5 or recent:
            return False
        c.execute("INSERT INTO limits VALUES('login',?,?)", (email, now))
        c.execute('INSERT OR REPLACE INTO codes VALUES(?,?,?,0)', (email, hashed, now))
    try:
        send_email(email, 'Код входа в HomeMed', f'Ваш код: {code}\nДействует 10 минут. Никому не сообщайте его.')
    except Exception:
        with connection() as c:
            c.execute('DELETE FROM codes WHERE email=? AND digest=?', (email, hashed))
        raise
    return True


def verify_code(email, code):
    # Проверяем срок действия и число попыток. Успешный код сразу удаляется.
    with connection() as c:
        c.execute('BEGIN IMMEDIATE')
        row = c.execute('SELECT * FROM codes WHERE email=?', (email,)).fetchone()
        if not row or time.time()-row['issued'] >= 600 or row['attempts'] >= 5:
            return None
        c.execute('UPDATE codes SET attempts=attempts+1 WHERE email=?', (email,))
        if not hmac.compare_digest(row['digest'], digest(email, code)):
            return None
        c.execute('DELETE FROM codes WHERE email=?', (email,))
        c.execute('INSERT OR IGNORE INTO users(email) VALUES(?)', (email,))
        return c.execute('SELECT id FROM users WHERE email=?', (email,)).fetchone()[0]


def test_email(uid, address):
    # Тестовое письмо не содержит медицинских данных. Не чаще раза в минуту.
    now = int(time.time())
    with connection() as c:
        c.execute('BEGIN IMMEDIATE')
        if c.execute("SELECT 1 FROM limits WHERE kind='test' AND subject=? AND stamp>?", (str(uid), now-60)).fetchone():
            return False
        c.execute("INSERT INTO limits VALUES('test',?,?)", (str(uid), now))
    send_email(address, 'HomeMed: проверка уведомлений', 'Уведомления HomeMed работают. Это тестовое письмо, не медицинское назначение.')
    return True


def check_reminders():
    # При пропуске дня отправляем только ближайшее актуальное напоминание.
    # Блокировка записи защищает от одновременного запуска двух проверок.
    init_db()
    with connection() as c:
        rows = c.execute('SELECT meds.*, users.email, users.days FROM meds JOIN users ON users.id=meds.user_id WHERE users.enabled=1 AND meds.quantity>0').fetchall()
    for med in rows:
        try:
            with connection() as c:
                c.execute('BEGIN IMMEDIATE')
                current = c.execute('SELECT meds.*,users.email,users.days FROM meds JOIN users ON users.id=meds.user_id WHERE meds.id=? AND meds.quantity>0 AND users.enabled=1', (med['id'],)).fetchone()
                if not current:
                    continue
                left = remaining(current)
                if left < 0:
                    continue
                due = [int(x) for x in current['days'].split(',') if x and left <= int(x)]
                if not due:
                    continue
                threshold = min(due)
                if c.execute('SELECT 1 FROM sent WHERE med_id=? AND threshold=?', (current['id'], threshold)).fetchone():
                    continue
                # Не пишем названия препаратов в письме: это личная информация.
                send_email(current['email'], 'HomeMed: проверьте аптечку', f'У одной из ваших записей срок годности истекает через {left} дн. (0 означает сегодня). Откройте HomeMed, чтобы проверить название и упаковку. Не используйте просроченные лекарства.')
                c.executemany('INSERT OR IGNORE INTO sent VALUES(?,?)', [(current['id'], x) for x in due])
        except Exception as exc:
            # Не выводим адреса, пароли или содержимое писем в журнал.
            print('Ошибка отправки:', type(exc).__name__)


if __name__ == '__main__':
    # Этот файл запускается планировщиком один раз в день независимо от сайта.
    check_reminders()
