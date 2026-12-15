"""Single-worker transactional state store; optional durable SQLite file."""
import sqlite3,json,os,time

class StateStore:
    def __init__(self,path=None):
        self.path=path or ':memory:'
        self.db=sqlite3.connect(self.path,check_same_thread=False,timeout=5)
        if self.path!=':memory:':
            try: os.chmod(self.path,0o600)
            except OSError: pass
        self.db.execute('PRAGMA secure_delete=ON')
        self.db.execute('CREATE TABLE IF NOT EXISTS state (id INTEGER PRIMARY KEY CHECK(id=1), data TEXT NOT NULL, updated REAL NOT NULL)'); self.db.commit()
    def load(self):
        r=self.db.execute('SELECT data,updated FROM state WHERE id=1').fetchone()
        if r and time.time()-r[1]>7200: self.clear(); return None
        return json.loads(r[0]) if r else None
    def save(self,state):
        with self.db: self.db.execute('INSERT OR REPLACE INTO state VALUES(1,?,?)',(json.dumps(state,ensure_ascii=False,separators=(',',':'),allow_nan=False),time.time()))
    def clear(self):
        with self.db: self.db.execute('DELETE FROM state')
        self.db.execute('VACUUM')
    def close(self): self.db.close()
