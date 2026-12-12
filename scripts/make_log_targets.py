"""Формирует список бесплатных пользователей (без оплаченных заказов),
у которых есть архивы в logs.zip. Нужен для targeted-выборки логов (H2).

Требует уже выгруженные users/orders (см. download_tables.py).
"""
from pathlib import Path

import pandas as pd

import logs_analyze as L
from tables import con, rel

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "log_target_users.csv"


def main():
    items = L.zip_central_directory()
    log_users = {i["user_id"] for i in items}
    c = con()
    paid = {str(r[0]) for r in c.execute(
        f"SELECT DISTINCT user_id FROM {rel('orders')} WHERE status='paid'").fetchall()}
    free = sorted(log_users - paid)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame({"user_id": free}).to_csv(OUT, index=False)
    print(f"Пользователей с логами: {len(log_users)}; бесплатных: {len(free)}")
    print("Сохранено:", OUT)


if __name__ == "__main__":
    main()
