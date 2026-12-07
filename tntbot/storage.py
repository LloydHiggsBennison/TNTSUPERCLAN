import hashlib
import sqlite3
import time


class Store:
    """Estado pequeño. En Render Free es efímero; los roles viven en Discord."""

    def __init__(self, path):
        self.db = sqlite3.connect(path)
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS cache (
                key TEXT PRIMARY KEY, translation TEXT NOT NULL, expires REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS copies (
                original TEXT, channel TEXT, message TEXT,
                PRIMARY KEY (original, channel));
            CREATE TABLE IF NOT EXISTS metadata (key TEXT PRIMARY KEY, value TEXT);
        """)

    def get(self, key):
        row = self.db.execute("SELECT translation FROM cache WHERE key=? AND expires>?",
                              (key, time.time())).fetchone()
        return row[0] if row else None

    def put(self, key, text):
        now = time.time()
        self.db.execute("DELETE FROM cache WHERE expires <= ?", (now,))
        self.db.execute("INSERT OR REPLACE INTO cache VALUES (?, ?, ?)",
                        (key, text, now + 21600))
        self.db.execute("DELETE FROM cache WHERE key IN (SELECT key FROM cache ORDER BY expires DESC LIMIT -1 OFFSET 5000)")
        self.db.commit()

    @staticmethod
    def cache_key(provider, source, target, text):
        return hashlib.sha256(f"{provider}\0{source}\0{target}\0{text}".encode()).hexdigest()

    def copies(self, original):
        return [(int(c), int(m)) for c, m in self.db.execute(
            "SELECT channel,message FROM copies WHERE original=?", (str(original),))]

    def link(self, original, channel, message):
        self.db.execute("INSERT OR REPLACE INTO copies VALUES(?,?,?)",
                        (str(original), str(channel), str(message)))
        # Limitar estado histórico: unas 10.000 conversaciones, sin textos originales.
        self.db.execute("DELETE FROM copies WHERE rowid IN (SELECT rowid FROM copies ORDER BY rowid DESC LIMIT -1 OFFSET 70000)")
        self.db.commit()

    def forget(self, original):
        self.db.execute("DELETE FROM copies WHERE original=?", (str(original),))
        self.db.commit()

    def meta(self, key, value=None):
        if value is not None:
            self.db.execute("INSERT OR REPLACE INTO metadata VALUES(?,?)", (key, value))
            self.db.commit()
        row = self.db.execute("SELECT value FROM metadata WHERE key=?", (key,)).fetchone()
        return row[0] if row else None

    def close(self):
        self.db.close()
