"""Расчёт агрегатов по дампу БД для гипотез H1, H3, H5, H6, H7.
Все результаты сохраняются в папку «data» без персональных данных.
"""
import pandas as pd

from tables import con, rel, save

c = con()
U = rel("users")
D = rel("devices")
O = rel("orders")
S = rel("subscribe")
T = rel("transactions")
A = rel("adv_view_history")
EA = rel("external_accounts")
RH = rel("referral_history")
RC = rel("referral_code_used")
SPM = rel("saved_payment_methods")
MV = rel("metric_values")
P = rel("payment_providers")


def q(sql):
    return c.execute(sql).fetchdf()


def main():
    # ---------- H1: мультиаккаунты по push-токену устройства ----------
    q(f"""
    CREATE OR REPLACE TEMP TABLE shared_tokens AS
    SELECT fcm_push_token, count(DISTINCT user_id) n_users
    FROM {D}
    WHERE fcm_push_token <> '' AND user_id <> ''
    GROUP BY 1 HAVING count(DISTINCT user_id) > 1
    """)
    h1_summary = q(f"""
    WITH du AS (
        SELECT DISTINCT d.fcm_push_token, d.user_id
        FROM {D} d JOIN shared_tokens t USING (fcm_push_token)
    ), uj AS (
        SELECT u.*, du.fcm_push_token FROM {U} u JOIN du ON du.user_id = u.id
    ), base AS (SELECT count(*) n, sum(CASE WHEN trial_used_at > TIMESTAMP '2000-01-01' THEN 1 ELSE 0 END) tr FROM {U})
    SELECT
        (SELECT count(*) FROM shared_tokens) shared_tokens,
        (SELECT count(DISTINCT user_id) FROM du) users_in_clusters,
        (SELECT count(*) FROM uj) user_rows,
        (SELECT count(DISTINCT fcm_push_token) FROM uj WHERE trial_used_at > TIMESTAMP '2000-01-01') clusters_with_trial,
        (SELECT count(*) FROM uj WHERE trial_used_at > TIMESTAMP '2000-01-01') trial_users_shared,
        (SELECT n FROM base) all_users,
        (SELECT tr FROM base) all_trial_users,
        round(100.0 * (SELECT tr FROM base) / (SELECT n FROM base), 2) baseline_trial_rate_pct,
        round(100.0 * (SELECT count(*) FROM uj WHERE trial_used_at > TIMESTAMP '2000-01-01')
              / (SELECT count(DISTINCT user_id) FROM du), 2) trial_rate_in_clusters_pct
    """)
    save(h1_summary, "h1_multiaccount_summary.csv")

    h1_clusters = q(f"""
    WITH du AS (
        SELECT DISTINCT d.fcm_push_token, d.user_id
        FROM {D} d JOIN shared_tokens t USING (fcm_push_token)
    ), cl AS (
        SELECT du.fcm_push_token, count(DISTINCT du.user_id) n_users,
               count(DISTINCT CASE WHEN u.trial_used_at > TIMESTAMP '2000-01-01' THEN u.id END) n_trial,
               count(DISTINCT CASE WHEN u.deleted_at IS NOT NULL THEN u.id END) n_deleted,
               min(u.created_at) first_created, max(u.created_at) last_created
        FROM du JOIN {U} u ON u.id = du.user_id GROUP BY 1
    ), ranked AS (
        SELECT row_number() OVER (ORDER BY n_users DESC, n_trial DESC) cluster_id, *
        FROM cl
    )
    SELECT cluster_id, n_users, n_trial, n_deleted,
           date_diff('day', first_created, last_created) span_days
    FROM ranked
    """)
    save(h1_clusters, "h1_device_clusters.csv")

    h1_trial_clusters = q(f"""
    WITH du AS (
        SELECT DISTINCT d.fcm_push_token, d.user_id
        FROM {D} d JOIN shared_tokens t USING (fcm_push_token)
    ), cl AS (
        SELECT du.fcm_push_token,
               count(DISTINCT CASE WHEN u.trial_used_at > TIMESTAMP '2000-01-01' THEN u.id END) n_trial
        FROM du JOIN {U} u ON u.id = du.user_id GROUP BY 1
    )
    SELECT count(*) clusters_with_2plus_trials,
           sum(n_trial) trials_in_them,
           sum(n_trial - 1) extra_trials
    FROM cl WHERE n_trial >= 2
    """)
    save(h1_trial_clusters, "h1_trial_abuse_estimate.csv")

    # ---------- H3: триал и конверсия в платный тариф ----------
    h3_overall = q(f"""
    WITH t AS (SELECT id, trial_used_at FROM {U} WHERE trial_used_at > TIMESTAMP '2000-01-01'),
         p AS (SELECT DISTINCT user_id FROM {O} WHERE status = 'paid' AND trial <> 't'),
         allp AS (SELECT DISTINCT user_id FROM {O} WHERE status = 'paid')
    SELECT
        (SELECT count(*) FROM {U}) users,
        (SELECT count(*) FROM t) trial_users,
        (SELECT count(*) FROM p) paid_users_no_trial_included,
        (SELECT count(*) FROM t WHERE id IN (SELECT user_id FROM p)) trial_converted,
        (SELECT count(*) FROM p WHERE user_id NOT IN (SELECT id FROM t)) paid_without_trial,
        (SELECT count(*) FROM allp WHERE user_id NOT IN (SELECT id FROM t)) paid_any_without_trial,
        round(100.0 * (SELECT count(*) FROM t WHERE id IN (SELECT user_id FROM p)) / (SELECT count(*) FROM t), 2) trial_conversion_pct,
        round(100.0 * (SELECT count(*) FROM p WHERE user_id NOT IN (SELECT id FROM t)) / (SELECT count(*) FROM p), 2) share_paid_without_trial_pct
    """)
    save(h3_overall, "h3_conversion_overall.csv")

    h3_buckets = q(f"""
    WITH t AS (SELECT id, trial_used_at FROM {U} WHERE trial_used_at > TIMESTAMP '2000-01-01'),
         fp AS (SELECT user_id, min(created_at) c FROM {O} WHERE status='paid' AND trial<>'t' GROUP BY 1)
    SELECT CASE
             WHEN fp.c IS NULL THEN 'не купили'
             WHEN epoch(fp.c) - epoch(t.trial_used_at) < 86400 THEN '0-1 день'
             WHEN epoch(fp.c) - epoch(t.trial_used_at) < 3*86400 THEN '1-3 дня'
             WHEN epoch(fp.c) - epoch(t.trial_used_at) < 7*86400 THEN '3-7 дней'
             WHEN epoch(fp.c) - epoch(t.trial_used_at) < 30*86400 THEN '7-30 дней'
             ELSE '30+ дней' END bucket,
           count(*) n,
           round(100.0 * count(*) / (SELECT count(*) FROM t), 2) pct
    FROM t LEFT JOIN fp ON fp.user_id = t.id GROUP BY 1 ORDER BY n DESC
    """)
    save(h3_buckets, "h3_time_to_purchase.csv")

    h3_first_product = q(f"""
    WITH t AS (SELECT id, trial_used_at FROM {U} WHERE trial_used_at > TIMESTAMP '2000-01-01'),
         fp AS (SELECT user_id, product_id, created_at,
                       row_number() OVER (PARTITION BY user_id ORDER BY created_at) rn
                FROM {O} WHERE status='paid' AND trial<>'t')
    SELECT CASE WHEN t.id IS NULL THEN 'без триала' ELSE 'после триала' END cohort,
           fp.product_id, count(*) users
    FROM fp LEFT JOIN t ON t.id = fp.user_id
    WHERE fp.rn = 1 GROUP BY 1, 2 ORDER BY 1, 3 DESC
    """)
    save(h3_first_product, "h3_first_paid_product.csv")

    h3_cohort = q(f"""
    WITH t AS (SELECT id, trial_used_at, date_trunc('month', created_at) m FROM {U}),
         p AS (SELECT DISTINCT user_id FROM {O} WHERE status='paid' AND trial<>'t')
    SELECT m AS cohort_month, count(*) users,
           sum(CASE WHEN trial_used_at > TIMESTAMP '2000-01-01' THEN 1 ELSE 0 END) trial_users,
           sum(CASE WHEN id IN (SELECT user_id FROM p) THEN 1 ELSE 0 END) converted,
           round(100.0 * sum(CASE WHEN trial_used_at > TIMESTAMP '2000-01-01' THEN 1 ELSE 0 END) / count(*), 2) trial_pct,
           round(100.0 * sum(CASE WHEN id IN (SELECT user_id FROM p) THEN 1 ELSE 0 END) / count(*), 2) paid_pct
    FROM t GROUP BY 1 ORDER BY 1
    """)
    save(h3_cohort, "h3_cohorts.csv")

    h3_ltv = q(f"""
    WITH t AS (SELECT id FROM {U} WHERE trial_used_at > TIMESTAMP '2000-01-01'),
         p AS (
            SELECT o.user_id,
                   count(*) n_orders,
                   sum(cast(o.amount as double) /
                       CASE o.provider_id WHEN '2' THEN 90.0 WHEN '1' THEN 465.0 ELSE 1.0 END) usd
            FROM {O} o WHERE o.status='paid' AND o.trial<>'t' GROUP BY 1
         )
    SELECT CASE WHEN t.id IS NULL THEN 'прямая покупка' ELSE 'после триала' END cohort,
           count(*) users, round(avg(n_orders),2) avg_orders,
           round(avg(usd),2) avg_usd, round(sum(usd),0) total_usd,
           sum(CASE WHEN n_orders > 1 THEN 1 ELSE 0 END) repeat_buyers
    FROM p LEFT JOIN t ON t.id = p.user_id GROUP BY 1
    """)
    save(h3_ltv, "h3_ltv_by_cohort.csv")

    # ---------- H4/H5: подписки, тарифы, churn ----------
    h5_plans = q(f"""
    SELECT s.product_id, count(*) subscriptions,
           count(DISTINCT s.user_id) users,
           count(CASE WHEN s.disabled_at IS NOT NULL THEN 1 END) disabled,
           round(100.0 * count(CASE WHEN s.disabled_at IS NOT NULL THEN 1 END)/count(*),1) disabled_pct,
           round(median(date_diff('day', s.created_at, s.expired_time)),1) median_days
    FROM {S} s GROUP BY 1 ORDER BY subscriptions DESC
    """)
    save(h5_plans, "h5_plans.csv")

    h5_active = q(f"""
    SELECT product_id, count(*) active_subs, count(DISTINCT user_id) users
    FROM {S}
    WHERE disabled_at IS NULL
      AND expired_time > TIMESTAMP '2026-09-29'
    GROUP BY 1 ORDER BY 2 DESC
    """)
    save(h5_active, "h5_active_subscriptions.csv")

    h5_transitions = q(f"""
    WITH seq AS (
        SELECT user_id, product_id, created_at,
               lead(product_id) OVER (PARTITION BY user_id ORDER BY created_at) next_product
        FROM {S}
    )
    SELECT product_id from_product, next_product to_product, count(*) transitions
    FROM seq WHERE next_product IS NOT NULL GROUP BY 1,2 ORDER BY 3 DESC
    """)
    save(h5_transitions, "h5_plan_transitions.csv")

    h5_metrics = q(f"""
    SELECT metric_name, date_trunc('month', started_at) AS month_start,
           round(avg(try_cast(value AS DOUBLE)),4) avg_value
    FROM {MV} WHERE status='ok' GROUP BY 1,2 ORDER BY 1,2
    """)
    save(h5_metrics, "h5_kpi_monthly.csv")

    # ---------- H6: rewarded-реклама ----------
    h6_ads = q(f"""
    WITH a AS (
        SELECT user_id, count(*) AS n_views, count(DISTINCT CAST(created_at AS DATE)) AS n_days,
               min(created_at) first_view, max(created_at) last_view
        FROM {A} GROUP BY 1
    ), p AS (SELECT DISTINCT user_id FROM {O} WHERE status='paid' AND trial<>'t'),
         t AS (SELECT DISTINCT id FROM {U} WHERE trial_used_at > TIMESTAMP '2000-01-01')
    SELECT CASE WHEN a.n_views IS NULL THEN 'без рекламы' ELSE 'смотрели рекламу' END AS group_name,
           count(DISTINCT u.id) users,
           round(100.0*count(DISTINCT CASE WHEN u.id IN (SELECT user_id FROM p) THEN u.id END)/count(DISTINCT u.id),2) paid_pct,
           round(100.0*count(DISTINCT CASE WHEN u.id IN (SELECT id FROM t) THEN u.id END)/count(DISTINCT u.id),2) trial_pct
    FROM {U} u LEFT JOIN a ON a.user_id = u.id GROUP BY 1
    """)
    save(h6_ads, "h6_ads_vs_conversion.csv")

    h6_views = q(f"""
    SELECT n_views, count(*) users FROM (
        SELECT user_id, count(*) n_views FROM {A} GROUP BY 1
    ) GROUP BY 1 ORDER BY 1
    """)
    save(h6_views, "h6_views_distribution.csv")

    # ---------- H7: платежи и рефералы ----------
    h7_provider = q(f"""
    SELECT o.provider_id, p.name provider, t.status, count(*) n,
           round(sum(cast(t.amount AS DOUBLE)),0) amount_local
    FROM {T} t JOIN {O} o ON o.id = t.order_id
    LEFT JOIN {P} p ON p.id = o.provider_id
    GROUP BY 1,2,3 ORDER BY provider, status
    """)
    save(h7_provider, "h7_transactions_by_provider.csv")

    h7_month = q(f"""
    SELECT date_trunc('month', t.created_at) AS month_start, t.status, count(*) n
    FROM {T} t GROUP BY 1,2 ORDER BY 1,2
    """)
    save(h7_month, "h7_transactions_by_month.csv")

    h7_spm = q(f"""
    SELECT count(*) total,
           count(CASE WHEN disabled_at IS NOT NULL THEN 1 END) disabled,
           round(100.0*count(CASE WHEN disabled_at IS NOT NULL THEN 1 END)/count(*),1) disabled_pct
    FROM {SPM}
    """)
    save(h7_spm, "h7_saved_payment_methods.csv")

    h7_referral = q(f"""
    SELECT (SELECT count(*) FROM {RC}) referral_codes_used,
           (SELECT count(DISTINCT referer_user_id) FROM {RC}) referrers,
           (SELECT count(DISTINCT referal_user_id) FROM {RC}) referred_users,
           (SELECT count(*) FROM {RH}) accrual_events,
           (SELECT round(sum(cast(accrual AS DOUBLE)),0) FROM {RH}) total_accrual_local,
           (SELECT count(*) FROM {U} WHERE referrer_user_id IS NOT NULL AND referrer_user_id <> '') users_with_referrer
    """)
    save(h7_referral, "h7_referral_summary.csv")

    print("Готово. Файлы в папке data/")
    for f in ["h1_multiaccount_summary.csv", "h3_conversion_overall.csv", "h5_plans.csv", "h7_transactions_by_provider.csv"]:
        print("\n==", f)
        print(pd.read_csv("data/" + f).to_string())


if __name__ == "__main__":
    main()
