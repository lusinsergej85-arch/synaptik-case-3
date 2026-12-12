"""Утилиты чтения CSV-дампов через DuckDB с явными схемами."""
import os
import tempfile
from pathlib import Path
import duckdb

ROOT = Path(__file__).resolve().parents[1]
TEMP_DIR = Path(os.environ.get("SYNAPTIK_TMP", Path(tempfile.gettempdir()) / "synaptik_tmp"))
OUT_DIR = ROOT / "data"
OUT_DIR.mkdir(parents=True, exist_ok=True)

SCHEMAS = {
    "users": ["id","name","email","password","is_verified","created_at","updated_at","deleted_at",
              "logout_at","trial_used_at","remna_id","remna_short_id","referrer_user_id","referal_balance",
              "role","referral_config_id","dashamail_id","segment_id","ga4_client_id","is_was_guest",
              "beta_tester","appmetrica_device_id","appmetrica_profile_id"],
    "devices": ["id","user_id","device_identifier","device_name","client_type","os","last_seen","in_sub",
                "brand","fcm_push_token","hms_push_token","push_tokens_updated_at"],
    "sessions": ["id","user_id","device_id","created_at","last_accessed_at","revoked_at","ip_address",
                 "user_agent","expired_at"],
    "orders": ["id","user_id","product_id","amount","status","created_at","updated_at","pre_payment",
               "trial","period_id","provider_id"],
    "subscribe": ["id","user_id","product_id","expired_time","created_at","order_id","disabled_at",
                  "next_product_id","pre_payment","pre_payment_notification","next_period_id"],
    "transactions": ["id","order_id","amount","payment_link","status","raw_response_payment","created_at","updated_at"],
    "device_code": ["id","accepted_at","accepted_by_user_id","used_at","device_id","expires_at","created_at"],
    "external_accounts": ["id","account_id","service_name","user_id","created_at","raw_info"],
    "saved_payment_methods": ["id","user_id","payment_method_id","disabled_at","created_at","updated_at",
                              "card_info","provider_id"],
    "adv_view_history": ["id","user_id","created_at"],
    "user_blocks": ["id","user_id","block_start","block_end","block_reason","type"],
    "referral_history": ["id","referrer_id","referal_id","transaction_id","accrual","percentage","created_at"],
    "referral_code_used": ["id","referal_user_id","referer_user_id","created_at"],
    "metric_values": ["id","metric_name","value","source","status","error_message","started_at","ended_at","created_at"],
    "mobile_version": ["id","version","platform","created_at","global_settings","ru_settings"],
    "nodes": ["id","remna_node_id","location_id","free_pool","auto_select","created_at","ip","category_id"],
    "task_history": ["id","name","stage_msg","error_msg","created_at"],
    "locations": ["id","name","location","icon_url","country_code","beta"],
    "product": ["id","name","gradient_color","limit_id","image_url","tap_url","created_at","amount","currency"],
    "product_periods": ["id","name","duration_months"],
    "product_trial": ["id","product_id","amount","currency","duration","enabled","duration_days"],
    "product_period_discounts": ["id","product_id","period_id","discount_percent"],
    "payment_providers": ["id","name","base_currency","description","created_at","provider_type","is_active",
                          "category_id","weight","settings","updated_at","redirect_url_template"],
    "payment_categories": ["id","name","short_description","info","image_url","is_active","created_at","index"],
    "currency_rates": ["country_code","currency_code","rate_per_usd","updated_at"],
    "client_app_config": ["platform","status"],
    "country_disabled_products": ["country_code","product_id","created_at"],
    "referral_config": ["id","name","percentage"],
    "save_location": ["id","user_id","location_id","session_id"],
}
DATE_COLS = {
    "users": ["created_at","updated_at","deleted_at","logout_at","trial_used_at"],
    "devices": ["last_seen","push_tokens_updated_at"],
    "sessions": ["created_at","last_accessed_at","revoked_at","expired_at"],
    "orders": ["created_at","updated_at"],
    "subscribe": ["expired_time","created_at","disabled_at"],
    "transactions": ["created_at","updated_at"],
    "device_code": ["accepted_at","used_at","expires_at","created_at"],
    "external_accounts": ["created_at"],
    "adv_view_history": ["created_at"],
    "user_blocks": ["block_start","block_end"],
    "referral_history": ["created_at"],
    "metric_values": ["started_at","ended_at","created_at"],
    "mobile_version": ["created_at"],
    "nodes": ["created_at"],
    "task_history": ["created_at"],
    "locations": [],
    "product": ["created_at"],
}


def con():
    return duckdb.connect()


def rel(name, alias=None):
    """Возвращает SQL-отношение для таблицы name с типизированными колонками."""
    p = TEMP_DIR / f"{name}.csv"
    if not p.exists():
        raise FileNotFoundError(p)
    cols = SCHEMAS[name]
    types = {c: "VARCHAR" for c in cols}
    for c in DATE_COLS.get(name, []):
        types[c] = "TIMESTAMP"
    for c in cols:
        if c in ("amount", "rate_per_usd", "duration") and types[c] == "VARCHAR":
            pass
    col_sql = ", ".join(f"'{c}': '{t}'" for c, t in types.items())
    alias = f" AS {alias}" if alias else ""
    return (f"read_csv('{p}', delim=';', header=false, quote='\"', escape='\"', "
            f"strict_mode=false, ignore_errors=true, columns={{{col_sql}}}){alias}")


def read(name):
    return con().execute(f"SELECT * FROM {rel(name)}").fetchdf()


def save(df, name):
    out = OUT_DIR / name
    df.to_csv(out, index=False)
    return out
