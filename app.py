import os, json, time, sqlite3, hashlib, hmac, secrets, threading, urllib.parse, urllib.request
from functools import wraps
from pathlib import Path
from flask import Flask, request, jsonify, session, send_from_directory

ROOT = Path(__file__).resolve().parent
DB_PATH = Path('/tmp/likes_bot.db') if os.getenv('VERCEL') else ROOT / 'likes_bot.db'
API_BASE = os.getenv('LIKE_API_BASE', 'https://www.silent-codex-api.shop').rstrip('/')
API_KEY = os.getenv('LIKE_API_KEY', 'ZESTY')
ADMIN_USERNAME = os.getenv('ADMIN_USERNAME', 'SAMIR')
ADMIN_PASSWORD = os.getenv('ADMIN_PASSWORD', 'SAMIR')
ADMIN_UID = os.getenv('ADMIN_UID', '3180550250')
SECRET_KEY = os.getenv('SESSION_SECRET') or hashlib.sha256(('SAMIR-LIKE-BOT:' + ADMIN_PASSWORD).encode()).hexdigest()
app = Flask(__name__, static_folder=None)
app.secret_key = SECRET_KEY
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE='Lax',
                  SESSION_COOKIE_SECURE=bool(os.getenv('VERCEL')), PERMANENT_SESSION_LIFETIME=86400)
_db_lock = threading.RLock()
_batch_lock = threading.Lock()
_db_initialized = False
_db_init_lock = threading.Lock()

# Neon PostgreSQL is used when DATABASE_URL is configured. SQLite remains the
# local/Termux fallback. The adapter keeps the existing route code compatible.
DATABASE_URL = os.getenv('DATABASE_URL', '').strip()

if DATABASE_URL:
    import psycopg
    from psycopg.rows import dict_row
    from psycopg.errors import UniqueViolation

    class PGConnection:
        def __init__(self, url):
            self.conn = psycopg.connect(url, row_factory=dict_row, connect_timeout=10)
        def __enter__(self):
            return self
        def __exit__(self, exc_type, exc, tb):
            try:
                self.conn.__exit__(exc_type, exc, tb)
            finally:
                self.conn.close()
        def close(self):
            self.conn.close()
        def execute(self, sql, params=()):
            statement = sql.strip()
            if statement.upper() == 'BEGIN IMMEDIATE':
                # PostgreSQL transactions begin automatically on the next statement.
                return self.conn.execute('SELECT 1')
            statement = statement.replace('rowid', 'id')
            if statement.upper().startswith('INSERT OR IGNORE INTO'):
                statement = statement.replace('INSERT OR IGNORE INTO', 'INSERT INTO', 1)
                if 'ON CONFLICT' not in statement.upper():
                    statement += ' ON CONFLICT DO NOTHING'
            statement = statement.replace('?', '%s')
            try:
                return self.conn.execute(statement, params)
            except UniqueViolation as exc:
                raise sqlite3.IntegrityError(str(exc)) from exc
        def executescript(self, script):
            cursor = None
            for statement in script.split(';'):
                if statement.strip():
                    cursor = self.execute(statement)
            return cursor


def db():
    if DATABASE_URL:
        return PGConnection(DATABASE_URL)
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    if DATABASE_URL:
        with _db_lock, db() as c:
            c.executescript('''
            CREATE TABLE IF NOT EXISTS users(username TEXT PRIMARY KEY, password_hash TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1, role TEXT NOT NULL DEFAULT 'user');
            CREATE TABLE IF NOT EXISTS accounts(id BIGSERIAL PRIMARY KEY, username TEXT NOT NULL, uid TEXT NOT NULL, UNIQUE(username, uid));
            CREATE TABLE IF NOT EXISTS results(username TEXT NOT NULL, uid TEXT NOT NULL, sent_at BIGINT NOT NULL, payload TEXT NOT NULL, PRIMARY KEY(username, uid));
            CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);
            ''')
        # Migrate the bundled SQLite database once, retaining all existing accounts/results.
        with db() as c:
            c.execute("SELECT pg_advisory_xact_lock(hashtext('samir-like-bot-migration-v1'))")
            marker = c.execute("SELECT value FROM settings WHERE key='sqlite_imported_v1'").fetchone()
            if not marker:
                source = ROOT / 'likes_bot.db'
                if source.exists():
                    old_db = sqlite3.connect(source)
                    old_db.row_factory = sqlite3.Row
                    try:
                        for r in old_db.execute('SELECT username,password_hash,active,role FROM users'):
                            c.execute('INSERT INTO users(username,password_hash,active,role) VALUES(%s,%s,%s,%s) ON CONFLICT(username) DO NOTHING',
                                      (r['username'], r['password_hash'], r['active'], r['role']))
                        for r in old_db.execute('SELECT username,uid FROM accounts ORDER BY rowid'):
                            c.execute('INSERT INTO accounts(username,uid) VALUES(%s,%s) ON CONFLICT(username,uid) DO NOTHING',
                                      (r['username'], r['uid']))
                        for r in old_db.execute('SELECT username,uid,sent_at,payload FROM results'):
                            c.execute('INSERT INTO results(username,uid,sent_at,payload) VALUES(%s,%s,%s,%s) ON CONFLICT(username,uid) DO NOTHING',
                                      (r['username'], r['uid'], r['sent_at'], r['payload']))
                        for r in old_db.execute('SELECT key,value FROM settings'):
                            c.execute('INSERT INTO settings(key,value) VALUES(%s,%s) ON CONFLICT(key) DO NOTHING',
                                      (r['key'], r['value']))
                    finally:
                        old_db.close()
                c.execute("INSERT INTO settings(key,value) VALUES('sqlite_imported_v1','1') ON CONFLICT(key) DO NOTHING")
        with db() as c:
            if ADMIN_PASSWORD:
                c.execute("INSERT INTO users(username,password_hash,active,role) VALUES(%s,%s,1,'admin') ON CONFLICT(username) DO NOTHING",
                          (ADMIN_USERNAME, hash_password(secrets.token_urlsafe(32))))
            marker = c.execute("SELECT value FROM settings WHERE key='accounts_txt_imported'").fetchone()
            if not marker:
                account_file = ROOT / 'accounts.txt'
                if account_file.exists():
                    for line in account_file.read_text(encoding='utf-8').splitlines():
                        for uid in line.split('#', 1)[0].split(','):
                            uid = uid.strip()
                            if uid.isdigit():
                                c.execute('INSERT INTO accounts(username,uid) VALUES(%s,%s) ON CONFLICT(username,uid) DO NOTHING',
                                          (ADMIN_USERNAME, uid))
                c.execute("INSERT INTO settings(key,value) VALUES('accounts_txt_imported','1') ON CONFLICT(key) DO NOTHING")
        return

    with _db_lock, db() as c:
        c.executescript('''
        CREATE TABLE IF NOT EXISTS users(username TEXT PRIMARY KEY, password_hash TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1, role TEXT NOT NULL DEFAULT 'user');
        CREATE TABLE IF NOT EXISTS accounts(username TEXT NOT NULL, uid TEXT NOT NULL, PRIMARY KEY(username, uid));
        CREATE TABLE IF NOT EXISTS results(username TEXT NOT NULL, uid TEXT NOT NULL, sent_at INTEGER NOT NULL, payload TEXT NOT NULL, PRIMARY KEY(username, uid));
        CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);
        ''')
        if ADMIN_PASSWORD:
            c.execute("INSERT OR IGNORE INTO users(username,password_hash,active,role) VALUES(?,?,1,'admin')", (ADMIN_USERNAME, hash_password(secrets.token_urlsafe(32))))
            # Import comma-separated UIDs from accounts.txt into the owner's account list once.
            marker = c.execute("SELECT value FROM settings WHERE key='accounts_txt_imported'").fetchone()
            if not marker:
                account_file = ROOT / 'accounts.txt'
                if account_file.exists():
                    raw = account_file.read_text(encoding='utf-8')
                    for line in raw.splitlines():
                        line = line.split('#', 1)[0]
                        for uid in line.split(','):
                            uid = uid.strip()
                            if uid.isdigit(): c.execute('INSERT OR IGNORE INTO accounts(username,uid) VALUES(?,?)', (ADMIN_USERNAME, uid))
                c.execute("INSERT INTO settings(key,value) VALUES('accounts_txt_imported','1')")

def ensure_db_initialized():
    """Initialize tables once per warm process, on the first database request."""
    global _db_initialized
    if _db_initialized:
        return
    with _db_init_lock:
        if _db_initialized:
            return
        init_db()
        _db_initialized = True

def hash_password(password, salt=None):
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac('sha256', password.encode(), salt.encode(), 180000).hex()
    return salt + '$' + digest

def verify_password(password, stored):
    try:
        salt, digest = stored.split('$', 1)
        candidate = hash_password(password, salt).split('$', 1)[1]
        return hmac.compare_digest(candidate, digest)
    except Exception:
        return False

def current_user():
    username = session.get('username')
    if not username: return None
    with db() as c:
        row = c.execute('SELECT username, role, active FROM users WHERE username=?', (username,)).fetchone()
    if not row or not row['active']:
        session.clear(); return None
    return {'username': row['username'], 'role': row['role']}

def login_required(fn):
    @wraps(fn)
    def wrapped(*args, **kwargs):
        user = current_user()
        if not user: return jsonify(error='Login required'), 401
        return fn(user, *args, **kwargs)
    return wrapped

def admin_required(fn):
    @wraps(fn)
    def wrapped(user, *args, **kwargs):
        if user['role'] != 'admin': return jsonify(error='Admin only'), 403
        return fn(user, *args, **kwargs)
    return wrapped

def send_like(uid):
    # Match the user's in-game /like request parameters.
    url = API_BASE + '/like?' + urllib.parse.urlencode({
        'uid': uid, 'server_name': 'BD', 'key': API_KEY
    })
    req = urllib.request.Request(url, headers={'User-Agent': 'Samir-Like-Bot/1.0'})
    try:
        with urllib.request.urlopen(req, timeout=30) as response:
            raw = response.read().decode('utf-8', 'replace').strip()
        data = json.loads(raw)
        if isinstance(data, list): data = data[0] if data else {}
        if not isinstance(data, dict): return {'ok': False, 'message': 'Unexpected API response'}
        likes_given = data.get('LikesGivenByAPI', 'N/A')
        out = {
            'playernickname': data.get('playernickname') or data.get('PlayerNickname') or data.get('nickname') or data.get('Nickname') or 'N/A',
            'uid': str(data.get('uid') or data.get('UID') or data.get('PlayerUID') or uid),
            # The live likes API exposes the player's region as PlayerRegion.
            'region': data.get('PlayerRegion') or data.get('playerRegion') or data.get('region') or data.get('Region') or 'N/A',
            'LikesGivenByAPI': likes_given,
            'LikesbeforeCommand': data.get('LikesbeforeCommand', 'N/A'),
            'LikesafterCommand': data.get('LikesafterCommand', 'N/A'),
            'status': data.get('status')
        }
        try:
            out['ok'] = int(likes_given) > 0
        except (TypeError, ValueError):
            out['ok'] = False
        if not out['ok']:
            out['message'] = data.get('message') or data.get('error') or 'Today limit reached, try tomorrow'
        return out
    except urllib.error.HTTPError as e:
        raw = e.read().decode('utf-8', 'replace')
        try:
            payload = json.loads(raw)
            if isinstance(payload, list): payload = payload[0] if payload else {}
            return {'ok': False, 'status': payload.get('status'), 'message': payload.get('message') or payload.get('error') or raw or str(e)}
        except Exception: return {'ok': False, 'message': raw or str(e)}
    except Exception as e:
        return {'ok': False, 'message': str(e)}

def get_accounts(username):
    with db() as c:
        return [r['uid'] for r in c.execute('SELECT uid FROM accounts WHERE username=? ORDER BY rowid', (username,))]

def sync_owner_accounts_txt(username):
    # Vercel deployment files are read-only. Never try to rewrite accounts.txt there.
    # On Vercel, account writes belong in the database only.
    if username != ADMIN_USERNAME or os.getenv('VERCEL'):
        return
    uids = get_accounts(username)
    account_file = ROOT / 'accounts.txt'
    content = ','.join(uids) + ('\n' if uids else '')
    temp_file = ROOT / 'accounts.txt.tmp'
    temp_file.write_text(content, encoding='utf-8')
    temp_file.replace(account_file)

def save_result(username, uid, result):
    with db() as c:
        c.execute('INSERT INTO results(username,uid,sent_at,payload) VALUES(?,?,?,?) ON CONFLICT(username,uid) DO UPDATE SET sent_at=excluded.sent_at,payload=excluded.payload',
                  (username, uid, int(time.time()), json.dumps(result, ensure_ascii=False)))

def get_results(username):
    with db() as c:
        rows = c.execute('SELECT uid,sent_at,payload FROM results WHERE username=?', (username,)).fetchall()
    return {r['uid']: {'time': r['sent_at'], **json.loads(r['payload'])} for r in rows}

def run_batch(username):
    if not _batch_lock.acquire(blocking=False):
        return [{'ok': False, 'message': 'A batch is already running'}]
    try:
        uids = get_accounts(username)
        output = []
        for i, uid in enumerate(uids):
            result = send_like(uid)
            save_result(username, uid, result)
            output.append({'uid': uid, **result})
            if i < len(uids)-1: time.sleep(10)
        return output
    finally:
        _batch_lock.release()

def scheduled_worker():
    # First run immediately after server startup, then every 20 hours.
    while True:
        try:
            with db() as c:
                users = c.execute("SELECT username FROM users WHERE active=1").fetchall()
            for row in users:
                name = row['username']
                if get_accounts(name): run_batch(name)
        except Exception as exc:
            print('Scheduled batch error:', exc, flush=True)
        time.sleep(20 * 60 * 60)

@app.before_request
def initialize_api_database():
    # Do not block the homepage on a database outage. API routes require the DB.
    if request.path.startswith('/api/'):
        try:
            ensure_db_initialized()
        except Exception:
            app.logger.exception('Database initialization failed')
            return jsonify(ok=False, error='Database initialization failed. Check the Vercel function logs and DATABASE_URL setting.'), 503

@app.get('/')
def home():
    return send_from_directory(ROOT, 'index.html')

@app.get('/healthz')
def healthz():
    return jsonify(ok=True, service='SAMIR LIKE BOT')

@app.get('/api/health')
def health():
    try:
        ensure_db_initialized()
        with db() as c:
            c.execute('SELECT 1').fetchone()
        return jsonify(
            ok=True,
            service='SAMIR LIKE BOT',
            database='postgresql' if DATABASE_URL else 'sqlite',
            persistent=bool(DATABASE_URL),
        )
    except Exception:
        app.logger.exception('Health check failed')
        return jsonify(
            ok=False,
            service='SAMIR LIKE BOT',
            error='Database connection failed. Check the Vercel function logs and DATABASE_URL setting.'
        ), 503
@app.post('/api/login')
def api_login():
    body = request.get_json(silent=True) or {}
    username, password = str(body.get('username','')).strip(), str(body.get('password',''))
    if username == ADMIN_USERNAME and ADMIN_PASSWORD and hmac.compare_digest(password, ADMIN_PASSWORD):
        with db() as c:
            c.execute("INSERT OR IGNORE INTO users(username,password_hash,active,role) VALUES(?,?,1,'admin')", (ADMIN_USERNAME, hash_password(secrets.token_urlsafe(32))))
        role = 'admin'
    else:
        with db() as c: row = c.execute('SELECT password_hash,active,role FROM users WHERE username=?', (username,)).fetchone()
        if not row or not row['active'] or not verify_password(password, row['password_hash']): return jsonify(error='Invalid username or password'), 401
        role = row['role']
    session.clear(); session.permanent = True; session['username'] = username
    return jsonify(ok=True, username=username, role=role)

@app.post('/api/logout')
def logout(): session.clear(); return jsonify(ok=True)

@app.get('/api/me')
@login_required
def me(user):
    return jsonify(username=user['username'], role=user['role'], admin_uid=ADMIN_UID if user['role']=='admin' else None,
                   accounts=get_accounts(user['username']), results=get_results(user['username']))

@app.post('/api/accounts/add')
@login_required
def add_account(user):
    uid = str((request.get_json(silent=True) or {}).get('uid','')).strip()
    if not uid.isdigit(): return jsonify(error='UID must contain digits only'), 400
    with db() as c:
        # Enforce the five-account limit for normal users on the server.
        # Admin accounts are not subject to this user limit.
        c.execute('BEGIN IMMEDIATE')
        exists = c.execute('SELECT 1 FROM accounts WHERE username=? AND uid=?', (user['username'], uid)).fetchone()
        if not exists and user['role'] != 'admin':
            count = c.execute('SELECT COUNT(*) AS n FROM accounts WHERE username=?', (user['username'],)).fetchone()['n']
            if count >= 5:
                return jsonify(error='Account limit reached: each user can save a maximum of 5 UIDs.'), 403
        c.execute('INSERT OR IGNORE INTO accounts(username,uid) VALUES(?,?)', (user['username'],uid))
    sync_owner_accounts_txt(user['username'])
    return jsonify(ok=True, accounts=get_accounts(user['username']), account_limit=None if user['role']=='admin' else 5)

@app.get('/api/accounts/search')
@login_required
def search_accounts(user):
    query = str(request.args.get('uid', '')).strip()
    if not query:
        return jsonify(accounts=get_accounts(user['username']), results=get_results(user['username']))
    if not query.isdigit():
        return jsonify(error='UID search must contain digits only'), 400
    with db() as c:
        rows = c.execute(
            'SELECT uid FROM accounts WHERE username=? AND uid LIKE ? ORDER BY rowid',
            (user['username'], '%' + query + '%')
        ).fetchall()
    matches = [row['uid'] for row in rows]
    all_results = get_results(user['username'])
    return jsonify(accounts=matches, results={uid: all_results[uid] for uid in matches if uid in all_results})


@app.post('/api/accounts/remove')
@login_required
def remove_account(user):
    uid = str((request.get_json(silent=True) or {}).get('uid','')).strip()
    with db() as c:
        c.execute('DELETE FROM accounts WHERE username=? AND uid=?', (user['username'],uid))
        c.execute('DELETE FROM results WHERE username=? AND uid=?', (user['username'],uid))
    sync_owner_accounts_txt(user['username'])
    return jsonify(ok=True, accounts=get_accounts(user['username']))

@app.post('/api/send')
@login_required
def manual_send(user):
    uid = str((request.get_json(silent=True) or {}).get('uid','')).strip()
    if not uid.isdigit(): return jsonify(error='UID must contain digits only'), 400
    result = send_like(uid); save_result(user['username'], uid, result)
    return jsonify(result)

@app.post('/api/run-now')
@login_required
def run_now(user): return jsonify(results=run_batch(user['username']))

@app.get('/api/admin/users')
@login_required
@admin_required
def admin_users(user):
    with db() as c: rows = c.execute("SELECT username,active FROM users WHERE role='user' ORDER BY username").fetchall()
    return jsonify(users=[{'username':r['username'],'active':bool(r['active'])} for r in rows])

@app.post('/api/admin/users/create')
@login_required
@admin_required
def create_user(user):
    body = request.get_json(silent=True) or {}; name = str(body.get('username','')).strip(); password = str(body.get('password',''))
    if not name or len(name)>32 or not name.replace('_','').isalnum(): return jsonify(error='Username must be 1-32 letters, numbers or underscores'),400
    if len(password)<8: return jsonify(error='Password must be at least 8 characters'),400
    try:
        with db() as c: c.execute("INSERT INTO users(username,password_hash,active,role) VALUES(?,?,1,'user')", (name,hash_password(password)))
    except sqlite3.IntegrityError: return jsonify(error='Username already exists'),409
    return jsonify(ok=True, username=name)

@app.post('/api/admin/users/toggle')
@login_required
@admin_required
def toggle_user(user):
    name = str((request.get_json(silent=True) or {}).get('username',''))
    with db() as c:
        row = c.execute("SELECT active FROM users WHERE username=? AND role='user'",(name,)).fetchone()
        if not row: return jsonify(error='User not found'),404
        active = 0 if row['active'] else 1
        c.execute('UPDATE users SET active=? WHERE username=?',(active,name))
    return jsonify(ok=True, active=bool(active))

if __name__ == '__main__':
    ensure_db_initialized()
    if not ADMIN_PASSWORD:
        print('WARNING: Set ADMIN_PASSWORD before using the dashboard.', flush=True)
    # Avoid starting duplicate schedulers under Flask's debug reloader.
    if os.getenv('WERKZEUG_RUN_MAIN') == 'true' or not app.debug:
        threading.Thread(target=scheduled_worker, daemon=True, name='likes-scheduler').start()
    host = os.getenv('HOST', '0.0.0.0'); port = int(os.getenv('PORT', '5004'))
    print(f'SAMIR LIKE BOT running at http://{host}:{port}', flush=True)
    app.run(host=host, port=port, debug=False, threaded=True)
