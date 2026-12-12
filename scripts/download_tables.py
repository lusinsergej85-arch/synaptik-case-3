from yadisk import download, TEMP_DIR

SMALL = [
    "product.csv", "product_periods.csv", "product_trial.csv", "product_period_discounts.csv",
    "currency_rates.csv", "locations.csv", "nodes.csv", "mobile_version.csv", "metric_values.csv",
    "task_history.csv", "user_blocks.csv", "referral_history.csv", "referral_code_used.csv",
    "referral_config.csv", "payment_categories.csv", "payment_providers.csv",
    "client_app_config.csv", "country_disabled_products.csv", "save_location.csv",
]
MEDIUM = [
    "orders.csv", "subscribe.csv", "transactions.csv", "saved_payment_methods.csv",
    "external_accounts.csv", "device_code.csv",
]
BIG = ["users.csv", "devices.csv", "sessions.csv", "adv_view_history.csv"]

if __name__ == "__main__":
    for name in SMALL + MEDIUM + BIG:
        p = download("/" + name, TEMP_DIR / name, progress=True)
        print(f"{name}: {p.stat().st_size/1e6:.1f} MB")
    print("DONE", TEMP_DIR)
