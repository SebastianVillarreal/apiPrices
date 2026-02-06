from db import get_conn

conn = get_conn()
cur = conn.cursor()

cur.execute("SELECT TOP 1 name FROM sys.databases")

print(cur.fetchone())

conn.close()
