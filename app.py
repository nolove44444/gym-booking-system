import secrets
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

from flask import Flask, abort, flash, g, redirect, render_template, request, session
from werkzeug.security import generate_password_hash, check_password_hash

ROOT = Path(__file__).resolve().parent
app = Flask(__name__)
app.config.update(DATABASE=ROOT / 'gym.db', SECRET_KEY=secrets.token_hex(32),
                  SESSION_COOKIE_SAMESITE='Lax')


def db():
    if 'conn' not in g:
        g.conn = sqlite3.connect(app.config['DATABASE'])
        g.conn.row_factory = sqlite3.Row
        g.conn.execute('PRAGMA foreign_keys=ON')
    return g.conn


@app.teardown_appcontext
def close(error):
    if 'conn' in g:
        g.conn.close()


def now():
    return datetime.now().strftime('%Y-%m-%d %H:%M')


@app.before_request
def prepare():
    if request.endpoint == 'static':
        return
    if request.method == 'POST' and (not session.get('token') or
                                     request.form.get('token') != session['token']):
        abort(400, 'Обновите страницу и повторите действие.')
    if 'token' not in session:
        session['token'] = secrets.token_hex(24)
    g.name = session.get('name')
    g.days = [datetime.now().date() + timedelta(days=i) for i in range(8)]
    if app.config.get('seeded') != g.days[0]:
        with db() as con:
            con.executescript((ROOT / 'schema.sql').read_text(encoding='utf8'))
            for day in g.days:
                for time, title, coach, capacity in [
                    ('09:00', 'Йога', 'Анна Белова', 12),
                    ('13:00', 'Силовая', 'Илья Орлов', 8),
                    ('18:30', 'Сайкл', 'Максим Волков', 10),
                    ('20:00', 'Пилатес', 'Елена Мирова', 14)]:
                    con.execute('INSERT OR IGNORE INTO lessons(start,title,coach,capacity) VALUES(?,?,?,?)',
                                (f'{day} {time}', title, coach, capacity))
        app.config['seeded'] = g.days[0]


@app.route('/<any(login,register):mode>', methods=['GET', 'POST'])
def auth(mode):
    if request.method == 'POST':
        name = request.form.get('name', '').strip().lower()
        password = request.form.get('password', '')
        if not 3 <= len(name) <= 30 or not 6 <= len(password) <= 128:
            flash('Логин — от 3 до 30 символов, пароль — от 6 до 128.')
        else:
            if mode == 'register':
                try:
                    with db() as con:
                        con.execute('INSERT INTO users(name,hash) VALUES(?,?)',
                                    (name, generate_password_hash(password)))
                except sqlite3.IntegrityError:
                    flash('Логин занят.')
                    return redirect('/register')
            user = db().execute('SELECT * FROM users WHERE name=?', (name,)).fetchone()
            if user and check_password_hash(user['hash'], password):
                session.clear()
                session.update(uid=user['id'], name=name)
                return redirect('/')
            flash('Проверьте логин и пароль.')
    return render_template('index.html', mode=mode)


@app.post('/logout')
def logout():
    session.clear()
    return redirect('/')


# Описание направлений для расписания и страницы команды.
SPORTS = {
    'Йога': ('Анна Белова', 'Мягкая', 'Гибкость и баланс', 'Начнём с дыхания, разомнём суставы и освоим простые позы на баланс. Подходит для первого занятия.', 'АБ'),
    'Силовая': ('Илья Орлов', 'Высокая', 'Сила и техника', 'Отработаем приседания и тяги. Тренер поможет подобрать вес и проверит технику каждого движения.', 'ИО'),
    'Сайкл': ('Максим Волков', 'Высокая', 'Кардио и ритм', 'Настроим велотренажёр и пройдём серию ускорений под музыку. Сопротивление можно менять по ходу занятия.', 'МВ'),
    'Пилатес': ('Елена Мирова', 'Умеренная', 'Осанка и контроль', 'На коврике разберём плавные движения для мышц корпуса. Особое внимание уделим дыханию и положению спины.', 'ЕМ'),
}


@app.post('/favorite/<int:key>')
def favorite(key):
    if not g.name:
        return redirect('/login')
    with db() as con:
        row = con.execute('SELECT title FROM lessons WHERE id=?', (key,)).fetchone()
        if not row:
            abort(404)
        pair = session['uid'], row['title']
        if not con.execute('DELETE FROM favorites WHERE user_id=? AND title=?', pair).rowcount:
            con.execute('INSERT INTO favorites VALUES (?,?)', pair)
        saved = [r[0] for r in con.execute('SELECT title FROM favorites WHERE user_id=?', pair[:1])]
    return dict(saved=saved)


@app.get('/team')
@app.get('/')
@app.get('/mine')
def schedule():
    mine = request.path == '/mine'
    if mine and not g.name:
        return redirect('/login')
    default_day = g.days[1] if now()[11:] >= '20:00' else g.days[0]
    day = request.args.get('day', str(default_day))
    if day not in map(str, g.days):
        abort(400)
    rows = db().execute("""
        SELECT l.*, capacity-count(b.user_id) AS free,
               max(b.user_id=:uid) AS booked
        FROM lessons l LEFT JOIN bookings b ON l.id=b.lesson_id
        WHERE start>:now AND (:mine OR date(start)=:day)
        GROUP BY l.id HAVING NOT :mine OR booked=1 ORDER BY start
    """, dict(uid=session.get('uid'), now=now(), mine=mine, day=day)).fetchall()
    uid = session.get('uid')
    saved = [r[0] for r in db().execute('SELECT title FROM favorites WHERE user_id=?', (uid,))]
    upcoming = db().execute('''SELECT l.* FROM bookings b JOIN lessons l ON l.id=b.lesson_id
                               WHERE b.user_id=? AND l.start>? ORDER BY l.start''', (uid, now())).fetchall()
    return render_template('index.html', rows=rows, day=day, mine=mine,
                           sports=SPORTS, saved=saved, upcoming=upcoming,
                           team=request.path == '/team')


@app.post('/<any(book,cancel):action>/<int:key>')
def change(action, key):
    if not g.name:
        return redirect('/login')
    pair = (session['uid'], key)
    with db() as con:
        # Блокируем конкурентную запись до окончания проверки мест.
        con.execute('BEGIN IMMEDIATE')
        lesson = con.execute('SELECT * FROM lessons WHERE id=?', (key,)).fetchone()
        if not lesson:
            abort(404)
        if lesson['start'] <= now():
            flash('Занятие уже началось.')
            return redirect('/')
        if action == 'cancel':
            deleted = con.execute('DELETE FROM bookings WHERE user_id=? AND lesson_id=?', pair)
            flash('Запись отменена.' if deleted.rowcount else 'Запись не найдена.')
        elif con.execute('SELECT count(*) FROM bookings WHERE lesson_id=?', (key,)).fetchone()[0] >= lesson['capacity']:
            flash('Свободных мест нет.')
        else:
            added = con.execute('INSERT OR IGNORE INTO bookings VALUES(?,?)', pair)
            flash('Вы записаны!' if added.rowcount else 'Вы уже записаны.')
    return redirect('/mine' if request.form.get('mine') else '/?day=' + lesson['start'][:10])


if __name__ == '__main__':
    app.run()
