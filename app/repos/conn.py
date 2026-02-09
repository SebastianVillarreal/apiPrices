import os
import pyodbc


def get_conn():
    conn_str = os.getenv("SQLSERVER_CONN_STR")
    if not conn_str:
        raise RuntimeError("No existe la variable SQLSERVER_CONN_STR")
    return pyodbc.connect(conn_str, timeout=5)
