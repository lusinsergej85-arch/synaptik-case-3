"""Агрегаты по серверным connection-логам (user_connection_logs + proxy).

Файлы скачиваются по одному во временную папку, загружаются в DuckDB,
после чего исходный CSV удаляется. Итоговые агрегаты — в data/.
"""
from pathlib import Path

import duckdb
import pandas as pd

import yadisk as Y
from tables import con as db_con, rel, save

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / "work"
WORK.mkdir(exist_ok=True)

USER_FILES = [f"user_connection_logs_{m}.csv" for m in
              ["02_26", "03_04_26", "05_26", "06_26", "07_26", "08_26", "09_26"]]
PROXY_FILE = "proxy_user_connection_logs.csv"


def load_user_logs(conn):
    conn.execute("""
        CREATE OR REPLACE TABLE conn (
            user_id VARCHAR, node_id VARCHAR, subscribe_id VARCHAR, created_at TIMESTAMP
        )
    """)
    for f in USER_FILES:
        p = Y.download("/" + f, Y.TEMP_DIR / f, progress=True)
        print(f"  загружаю {f}: {p.stat().st_size/1e6:.0f} MB", flush=True)
        conn.execute(f"""
            INSERT INTO conn
            SELECT user_id, node_id, subscribe_id, try_cast(created_at AS TIMESTAMP)
            FROM read_csv('{p}', delim=';', header=true, quote='\"', escape='\"',
                          strict_mode=false, ignore_errors=true,
                          columns={{'id':'VARCHAR','user_id':'VARCHAR','node_id':'VARCHAR',
                                    'subscribe_id':'VARCHAR','created_at':'VARCHAR'}})
        """)
        p.unlink(missing_ok=True)


def load_proxy(conn):
    p = Y.download("/" + PROXY_FILE, Y.TEMP_DIR / PROXY_FILE, progress=True)
    print(f"  загружаю {PROXY_FILE}: {p.stat().st_size/1e6:.0f} MB", flush=True)
    conn.execute(f"""
        CREATE OR REPLACE TABLE proxy (
            user_id VARCHAR, node_id VARCHAR, subscribe_id VARCHAR, created_at TIMESTAMP
        )
    """)
    conn.execute(f"""
        INSERT INTO proxy
        SELECT user_id, node_id, subscribe_id, try_cast(created_at AS TIMESTAMP)
        FROM read_csv('{p}', delim=';', header=false, quote='\"', escape='\"',
                      strict_mode=false, ignore_errors=true,
                      columns={{'id':'VARCHAR','user_id':'VARCHAR','node_id':'VARCHAR',
                                'subscribe_id':'VARCHAR','created_at':'VARCHAR'}})
    """)
    p.unlink(missing_ok=True)


def payer_set():
    try:
        c = db_con()
        return {str(x[0]) for x in c.execute(
            f"SELECT DISTINCT user_id FROM {rel('orders')} WHERE status='paid' AND trial<>'t'").fetchall()}
    except Exception as e:
        print("WARN: сегмент без БД:", e)
        return set()


def main():
    dbfile = WORK / "connection.duckdb"
    if dbfile.exists():
        dbfile.unlink()
    conn = duckdb.connect(str(dbfile))
    load_user_logs(conn)
    load_proxy(conn)

    # агрегат по пользователям
    conn.execute("""
        CREATE OR REPLACE TABLE user_conn AS
        SELECT user_id,
               count(*) AS n_connections,
               count(DISTINCT CAST(created_at AS DATE)) AS active_days,
               min(created_at) AS first_conn,
               max(created_at) AS last_conn,
               count(DISTINCT node_id) AS n_nodes,
               count(DISTINCT nullif(subscribe_id, '')) AS n_subs,
               sum(CASE WHEN subscribe_id IS NOT NULL AND subscribe_id <> '' THEN 1 ELSE 0 END) AS conn_with_sub
        FROM conn GROUP BY 1
    """)
    user_conn = conn.execute("SELECT * FROM user_conn").fetchdf()
    user_conn.to_csv(WORK / "connection_by_user.csv", index=False)

    monthly = conn.execute("""
        SELECT date_trunc('month', created_at) AS month_start,
               count(*) AS connections, count(DISTINCT user_id) AS users,
               count(DISTINCT node_id) AS nodes
        FROM conn GROUP BY 1 ORDER BY 1
    """).fetchdf()
    save(monthly, "h5_connection_monthly.csv")

    nodes = conn.execute("""
        SELECT node_id, count(*) AS connections, count(DISTINCT user_id) AS users
        FROM conn GROUP BY 1 ORDER BY connections DESC LIMIT 30
    """).fetchdf()
    nodes["node_ref"] = [f"node_{i:02d}" for i in range(1, len(nodes) + 1)]
    save(nodes[["node_ref", "connections", "users"]], "h4_connection_nodes.csv")

    paid = payer_set()
    user_conn["segment"] = user_conn.user_id.astype(str).map(
        lambda u: "платящий" if u in paid else "бесплатный/триал")
    seg = user_conn.groupby("segment").agg(
        users=("user_id", "nunique"),
        connections=("n_connections", "sum"),
        median_connections=("n_connections", "median"),
        median_active_days=("active_days", "median"),
        max_connections=("n_connections", "max"),
    ).reset_index()
    seg["median_connections"] = seg.median_connections.round(1)
    seg["median_active_days"] = seg.median_active_days.round(1)
    save(seg, "h5_connection_activity.csv")

    overall = pd.DataFrame([{
        "users": int(user_conn.user_id.nunique()),
        "connections": int(user_conn.n_connections.sum()),
        "median_connections": round(user_conn.n_connections.median(), 1),
        "median_active_days": round(user_conn.active_days.median(), 1),
        "share_conn_with_sub": round(user_conn.conn_with_sub.sum() / user_conn.n_connections.sum(), 3),
        "proxy_connections": int(conn.execute("SELECT count(*) FROM proxy").fetchone()[0]),
        "proxy_users": int(conn.execute("SELECT count(DISTINCT user_id) FROM proxy").fetchone()[0]),
    }])
    save(overall, "h5_connection_summary.csv")
    print("\nConnection summary:\n", overall.to_string())
    print("\nBy segment:\n", seg.to_string())
    conn.close()
    dbfile.unlink(missing_ok=True)
    print("Готово: connection-агрегаты в data/")


if __name__ == "__main__":
    main()
