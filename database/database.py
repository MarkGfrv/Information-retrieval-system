import os
from datetime import datetime
from dotenv import load_dotenv
import psycopg2
import psycopg2.extras

load_dotenv()
DB_HOST = os.getenv('DATABASE_HOST', 'localhost')
DB_PORT = int(os.getenv('DATABASE_PORT', '5432'))
DB_USER = os.getenv('DATABASE_USER', '')
DB_NAME = os.getenv('DATABASE_NAME', '')
DB_PASSWORD = os.getenv('DATABASE_PASSW', '')

CONN_KW = dict(host=DB_HOST, port=DB_PORT, user=DB_USER, password=DB_PASSWORD, dbname=DB_NAME)


def get_conn():
    conn = psycopg2.connect(**CONN_KW)
    return conn


def init_db():
    conn = get_conn()
    cur = conn.cursor()
    cur.execute('''
    CREATE TABLE IF NOT EXISTS documents (
        id SERIAL PRIMARY KEY,
        title TEXT NOT NULL,
        text TEXT NOT NULL,
        url TEXT,
        date DATE,
        time TIME
    )
    ''')
    conn.commit()
    cur.close()
    conn.close()


def add_document(title: str, text: str, url: str = None) -> int:
    conn = get_conn()
    cur = conn.cursor()
    now = datetime.now()
    cur.execute('INSERT INTO documents (title, text, url, date, time) VALUES (%s, %s, %s, %s, %s) RETURNING id',
                (title, text, url, now.date(), now.time()))
    doc_id = cur.fetchone()[0]
    conn.commit()
    cur.close()
    conn.close()
    return doc_id

def update_document(document_id: int, title: str, text: str, url: str) -> bool:
    """Updates the fields of an existing document."""
    conn = get_conn()
    cur = conn.cursor()
    cur.execute('''
        UPDATE documents
        SET title = %s, text = %s, url = %s
        WHERE id = %s
    ''', (title, text, url, document_id))
    affected = cur.rowcount
    conn.commit()
    cur.close()
    conn.close()
    return affected > 0


def delete_document(document_id: int) -> bool:
    conn = get_conn()
    cur = conn.cursor()
    cur.execute('DELETE FROM documents WHERE id=%s', (document_id,))
    affected = cur.rowcount
    conn.commit()
    cur.close()
    conn.close()
    return affected > 0


def list_documents():
    conn = get_conn()
    cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
    cur.execute('SELECT * FROM documents ORDER BY id')
    rows = cur.fetchall()
    cur.close()
    conn.close()
    return rows


def get_document(document_id: int):
    conn = get_conn()
    cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
    cur.execute('SELECT * FROM documents WHERE id=%s', (document_id,))
    row = cur.fetchone()
    cur.close()
    conn.close()
    return row
