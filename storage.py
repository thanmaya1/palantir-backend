
import sqlite3
from .crypto_module import AESCipher
import os
import numpy as np

DB_PATH = "palantir.db"
KEY_PATH = "aes.key"

class Storage:
    def __init__(self):
        if not os.path.exists(KEY_PATH):
            key = AESCipher.generate_key()
            with open(KEY_PATH, "wb") as f:
                f.write(key)
        else:
            with open(KEY_PATH, "rb") as f:
                key = f.read()
        self.cipher = AESCipher(key)
        self.conn = sqlite3.connect(DB_PATH, check_same_thread=False)
        self._init_db()

    def _init_db(self):
        c = self.conn.cursor()
        c.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY,
            username TEXT UNIQUE,
            password TEXT
        )
        """)
        c.execute("""
        CREATE TABLE IF NOT EXISTS faces (
            id INTEGER PRIMARY KEY,
            name TEXT,
            encoding BLOB
        )
        """)
        c.execute("""
        CREATE TABLE IF NOT EXISTS logs (
            id INTEGER PRIMARY KEY,
            timestamp TEXT,
            event TEXT
        )
        """)
        self.conn.commit()

    def add_user(self, username, password):
        c = self.conn.cursor()
        c.execute("INSERT INTO users (username, password) VALUES (?, ?)", (username, password))
        self.conn.commit()

    def get_user(self, username):
        c = self.conn.cursor()
        c.execute("SELECT * FROM users WHERE username=?", (username,))
        return c.fetchone()

    def add_face(self, name, encoding):
        enc = self.cipher.encrypt(encoding)
        c = self.conn.cursor()
        c.execute("INSERT INTO faces (name, encoding) VALUES (?, ?)", (name, enc))
        self.conn.commit()

    def get_faces(self):
        c = self.conn.cursor()
        c.execute("SELECT id, name, encoding FROM faces")
        faces = c.fetchall()
        return [(fid, name, np.frombuffer(self.cipher.decrypt(enc), dtype=np.float64)) for fid, name, enc in faces]

    def delete_face(self, face_id):
        c = self.conn.cursor()
        c.execute("DELETE FROM faces WHERE id=?", (face_id,))
        self.conn.commit()

    def add_log(self, timestamp, event):
        enc_event = self.cipher.encrypt(event.encode())
        c = self.conn.cursor()
        c.execute("INSERT INTO logs (timestamp, event) VALUES (?, ?)", (timestamp, enc_event))
        self.conn.commit()

    def get_logs(self):
        c = self.conn.cursor()
        c.execute("SELECT timestamp, event FROM logs")
        logs = c.fetchall()
        return [(ts, self.cipher.decrypt(ev).decode()) for ts, ev in logs]

    def delete_all(self):
        c = self.conn.cursor()
        c.execute("DELETE FROM faces")
        c.execute("DELETE FROM logs")
        self.conn.commit()
