"""Построение графиков для отчёта."""
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
D = ROOT / "data"
G = ROOT / "charts"
G.mkdir(exist_ok=True)
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10, "axes.grid": True,
                     "grid.alpha": .3, "figure.dpi": 130})


def save(fig, name):
    fig.tight_layout()
    fig.savefig(G / name, bbox_inches="tight")
    plt.close(fig)


def h1():
    cl = pd.read_csv(D / "h1_device_clusters.csv")
    fig, ax = plt.subplots(1, 2, figsize=(11, 4))
    sizes = cl.n_users
    bins = np.unique(np.round(np.logspace(0, np.log10(max(sizes) + 1), 22)).astype(int))
    ax[0].hist(sizes, bins=bins, color="#4C72B0")
    ax[0].set_xscale("log"); ax[0].set_yscale("log")
    ax[0].set_title("Размер кластеров устройств (push-token)")
    ax[0].set_xlabel("Аккаунтов на один токен"); ax[0].set_ylabel("Число токенов")
    s = pd.read_csv(D / "h1_multiaccount_summary.csv").iloc[0]
    vals = [s.baseline_trial_rate_pct, s.trial_rate_in_clusters_pct]
    ax[1].bar(["Все пользователи", "Аккаунты в кластерах"], vals, color=["#999", "#C44E52"])
    for i, v in enumerate(vals):
        ax[1].text(i, v + .1, f"{v:.2f}%", ha="center")
    ax[1].set_title("Доля пользователей с триалом")
    ax[1].set_ylabel("%")
    save(fig, "h1_multiaccount.png")


def h3():
    b = pd.read_csv(D / "h3_time_to_purchase.csv")
    fig, ax = plt.subplots(1, 2, figsize=(11, 4))
    ax[0].barh(b.bucket, b.n, color="#55A868")
    for i, (n, p) in enumerate(zip(b.n, b.pct)):
        ax[0].text(n, i, f" {n} ({p}%)", va="center")
    ax[0].invert_yaxis(); ax[0].set_title("Триал → первая оплата (время)")
    ax[0].set_xlabel("Пользователей")
    fp = pd.read_csv(D / "h3_first_paid_product.csv")
    names = {"5": "Lite", "2": "Silver", "3": "Gold", "4": "Diamond"}
    piv = fp.pivot(index="product_id", columns="cohort", values="users").fillna(0)
    piv.index = [names.get(str(i), i) for i in piv.index]
    piv.plot(kind="bar", ax=ax[1], color=["#4C72B0", "#DD8452"])
    ax[1].set_title("Первый платный тариф: с триалом и без")
    ax[1].set_ylabel("Пользователей"); ax[1].tick_params(axis="x", rotation=0)
    save(fig, "h3_conversion.png")


def h3cohort():
    c = pd.read_csv(D / "h3_cohorts.csv")
    c["cohort_month"] = pd.to_datetime(c.cohort_month)
    fig, ax = plt.subplots(figsize=(11, 4))
    ax.bar(c.cohort_month, c.users, width=20, color="#B0B0B0", label="Регистрации")
    ax.set_ylabel("Регистрации")
    ax2 = ax.twinx()
    ax2.plot(c.cohort_month, c.trial_pct, marker="o", color="#C44E52", label="Триал, %")
    ax2.plot(c.cohort_month, c.paid_pct, marker="s", color="#4C72B0", label="Оплата, %")
    ax2.set_ylabel("% от когорты")
    ax.set_title("Регистрации и конверсия по месяцам")
    h1, l1 = ax.get_legend_handles_labels(); h2, l2 = ax2.get_legend_handles_labels()
    ax.legend(h1 + h2, l1 + l2, loc="upper left")
    save(fig, "h3_cohorts.png")


def h2():
    ud = pd.read_csv(D / "h2_traffic_userdays.csv")
    fig, ax = plt.subplots(1, 2, figsize=(11, 4))
    ax[0].hist(ud.used_gb.clip(upper=5), bins=50, color="#4C72B0")
    ax[0].axvline(0.5, color="#C44E52", ls="--", label="Базовый лимит 0.5 ГБ")
    ax[0].set_title("Суточное потребление трафика")
    ax[0].set_xlabel("ГБ/день"); ax[0].set_ylabel("Число user-days"); ax[0].legend()
    xs = np.sort(ud.used_gb.values)
    ax[1].plot(xs, np.arange(1, len(xs) + 1) / len(xs), color="#55A868")
    for v, lbl in [(0.5, "0.5 ГБ"), (1.5, "1.5 ГБ"), (3.0, "3 ГБ")]:
        ax[1].axvline(v, ls=":", color="#999")
        ax[1].text(v, .05, lbl, rotation=90, fontsize=8)
    ax[1].set_title("Накопленная доля user-days")
    ax[1].set_xlabel("ГБ/день"); ax[1].set_ylabel("Доля")
    save(fig, "h2_traffic.png")


def h5():
    p = pd.read_csv(D / "h5_plans.csv")
    names = {"5": "Lite", "2": "Silver", "3": "Gold", "4": "Diamond"}
    p["name"] = p.product_id.astype(str).map(names)
    fig, ax = plt.subplots(1, 2, figsize=(11, 4))
    x = np.arange(len(p))
    ax[0].bar(x, p.subscriptions, color="#4C72B0")
    ax[0].set_xticks(x); ax[0].set_xticklabels(p.name)
    ax[0].set_title("Подписки по тарифам"); ax[0].set_ylabel("Подписок")
    ax[1].bar(x, p.disabled_pct, color="#C44E52")
    ax[1].set_xticks(x); ax[1].set_xticklabels(p.name)
    ax[1].set_title("Доля отключённых подписок, %"); ax[1].set_ylabel("%")
    save(fig, "h5_plans.png")

    tr = pd.read_csv(D / "h5_plan_transitions.csv")
    tr["from"] = tr.from_product.astype(str).map(names)
    tr["to"] = tr.to_product.astype(str).map(names)
    piv = tr.pivot_table(index="from", columns="to", values="transitions", aggfunc="sum").fillna(0)
    fig, ax = plt.subplots(figsize=(6.5, 4.5))
    im = ax.imshow(np.log1p(piv.values), cmap="Blues")
    ax.set_xticks(range(len(piv.columns))); ax.set_xticklabels(piv.columns)
    ax.set_yticks(range(len(piv.index))); ax.set_yticklabels(piv.index)
    for i in range(piv.shape[0]):
        for j in range(piv.shape[1]):
            ax.text(j, i, int(piv.values[i, j]), ha="center", va="center", fontsize=8)
    ax.set_title("Переходы между тарифами (log-цвет)")
    ax.set_xlabel("Следующий тариф"); ax.set_ylabel("Текущий тариф")
    save(fig, "h5_transitions.png")


def h5kpi():
    m = pd.read_csv(D / "h5_kpi_monthly.csv")
    m["month_start"] = pd.to_datetime(m.month_start)
    fig, ax = plt.subplots(1, 2, figsize=(11, 4))
    mrr = m[m.metric_name == "mrr"]
    ax[0].plot(mrr.month_start, mrr.avg_value, marker="o", color="#4C72B0")
    ax[0].set_title("MRR (локальная валюта), среднее за месяц")
    ax[0].tick_params(axis="x", rotation=30)
    ch = m[m.metric_name == "subscription_churn_monthly"]
    ax[1].plot(ch.month_start, ch.avg_value, marker="o", color="#C44E52")
    ax[1].set_title("Subscription churn, % в месяц")
    ax[1].tick_params(axis="x", rotation=30)
    save(fig, "h5_kpi.png")


def h4():
    cat = pd.read_csv(D / "h4_error_categories.csv")
    fig, ax = plt.subplots(1, 2, figsize=(11, 4))
    ax[0].barh(cat.category, cat.events_per_1k_lines, color="#8172B3")
    for i, v in enumerate(cat.events_per_1k_lines):
        ax[0].text(v, i, f" {v}", va="center")
    ax[0].invert_yaxis(); ax[0].set_title("Ошибки на 1000 строк лога")
    seg = pd.read_csv(D / "h4_error_rate_by_segment.csv")
    ax[1].bar(seg.segment, seg.errors_per_1k_lines, color=["#C44E52", "#55A868"])
    for i, v in enumerate(seg.errors_per_1k_lines):
        ax[1].text(i, v + .5, f"{v}", ha="center")
    ax[1].set_title("Частота ошибок: бесплатные vs платящие")
    ax[1].set_ylabel("Ошибок на 1000 строк"); ax[1].tick_params(axis="x", rotation=10)
    save(fig, "h4_errors.png")


def h6():
    a = pd.read_csv(D / "h6_ads_vs_conversion.csv")
    fig, ax = plt.subplots(figsize=(7, 4))
    x = np.arange(len(a)); w = .35
    ax.bar(x - w / 2, a.paid_pct, w, label="Доля оплативших", color="#4C72B0")
    ax.bar(x + w / 2, a.trial_pct, w, label="Доля с триалом", color="#DD8452")
    ax.set_xticks(x); ax.set_xticklabels(a.group_name)
    for i in range(len(a)):
        ax.text(i - w / 2, a.paid_pct[i] + .02, f"{a.paid_pct[i]}%", ha="center", fontsize=8)
        ax.text(i + w / 2, a.trial_pct[i] + .02, f"{a.trial_pct[i]}%", ha="center", fontsize=8)
    ax.set_title("Просмотр rewarded-рекламы и конверсия"); ax.set_ylabel("%"); ax.legend()
    save(fig, "h6_ads.png")


def h7():
    p = pd.read_csv(D / "h7_transactions_by_provider.csv")
    piv = p.pivot_table(index="provider", columns="status", values="n", aggfunc="sum").fillna(0)
    fig, ax = plt.subplots(figsize=(8, 4))
    piv.plot(kind="bar", stacked=True, ax=ax,
             color={"completed": "#55A868", "failed": "#C44E52", "pending": "#DD8452"})
    ax.set_title("Статусы транзакций по платёжным провайдерам")
    ax.set_ylabel("Транзакций"); ax.tick_params(axis="x", rotation=0)
    save(fig, "h7_providers.png")


def h3free():
    b = pd.read_csv(D / "h3_free_duration_buckets.csv")
    fig, ax = plt.subplots(1, 2, figsize=(11, 4))
    for i, (cohort, g) in enumerate(b.groupby("cohort")):
        ax[i].barh(g.bucket, g.users, color=["#4C72B0", "#55A868"][i])
        for j, (n, pct) in enumerate(zip(g.users, g.pct)):
            ax[i].text(n, j, f" {n} ({pct}%)", va="center", fontsize=8)
        ax[i].invert_yaxis()
        ax[i].set_title(cohort if len(cohort) < 45 else cohort[:42] + "…")
        ax[i].set_xlabel("Пользователей")
    save(fig, "h3_free_duration.png")


def h5conn():
    s = pd.read_csv(D / "h5_connection_activity.csv")
    fig, ax = plt.subplots(1, 2, figsize=(11, 4))
    x = np.arange(len(s))
    ax[0].bar(x, s.median_connections, color=["#C44E52", "#4C72B0"])
    ax[0].set_xticks(x); ax[0].set_xticklabels(s.segment, rotation=10)
    ax[0].set_title("Медиана подключений на пользователя")
    for i, v in enumerate(s.median_connections):
        ax[0].text(i, v + 1, f"{v}", ha="center")
    ax[1].bar(x, s.median_active_days, color=["#C44E52", "#4C72B0"])
    ax[1].set_xticks(x); ax[1].set_xticklabels(s.segment, rotation=10)
    ax[1].set_title("Медиана активных дней")
    for i, v in enumerate(s.median_active_days):
        ax[1].text(i, v + .5, f"{v}", ha="center")
    save(fig, "h5_connection.png")


if __name__ == "__main__":
    h1(); h3(); h3cohort(); h3free(); h2(); h5(); h5kpi(); h5conn(); h4(); h6(); h7()
    print("Графики:", sorted(p.name for p in G.glob("*.png")))
