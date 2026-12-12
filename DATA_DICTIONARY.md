# Словарь данных

## 1. Исходные таблицы (дамп БД)

Все CSV — без заголовка, разделитель `;`, кодировка UTF-8 (возможен BOM), даты в формате `YYYY-MM-DD HH:MM:SS[.ffffff][±HH]`.

| Файл | Строк | Назначение | Ключевые поля |
|---|---:|---|---|
| `users.csv` | 1 844 880 | Аккаунты | `id`, `email` (маскирован), `is_verified`, `created_at`, `deleted_at`, `trial_used_at`, `referrer_user_id`, `role`, `is_was_guest`, `appmetrica_device_id` (пуст) |
| `devices.csv` | 2 381 480 | Установки приложения | `id` (UUID устройства-установки), `user_id`, `device_identifier` (build fingerprint ОС, **не** уникальный ID), `device_name`, `client_type`, `os`, `brand`, `fcm_push_token`, `hms_push_token` |
| `sessions.csv` | 3 053 671 | Сессии | `id`, `user_id`, `device_id`, `created_at`, `last_accessed_at`, `revoked_at`, `ip_address`, `user_agent`, `expired_at` |
| `orders.csv` | 136 006 | Заказы | `id`, `user_id`, `product_id`, `amount` (локальная валюта), `status` (paid/failed/pending), `trial` (t/f), `period_id`, `provider_id` |
| `subscribe.csv` | 69 968 | Подписки | `id`, `user_id`, `product_id`, `expired_time`, `created_at`, `order_id`, `disabled_at`, `next_product_id`, `next_period_id` |
| `transactions.csv` | 124 863 | Платёжные транзакции | `id`, `order_id`, `amount`, `status` (completed/failed/pending), `raw_response_payment` (JSON), `created_at` |
| `adv_view_history.csv` | 7 552 651 | Просмотры rewarded-рекламы | `id`, `user_id`, `created_at` |
| `device_code.csv` | 275 265 | Коды привязки устройств | `id`, `accepted_by_user_id`, `device_id`, `accepted_at`, `used_at`, `expires_at` |
| `external_accounts.csv` | 185 529 | Внешние логины | `id`, `account_id`, `service_name` (yandex/appleid), `user_id` |
| `saved_payment_methods.csv` | 28 516 | Сохранённые карты | `id`, `user_id`, `payment_method_id`, `disabled_at`, `card_info` (JSON) |
| `referral_history.csv` | 389 | Начисления реферерам | `id`, `referrer_id`, `referal_id`, `transaction_id`, `accrual`, `percentage` |
| `referral_code_used.csv` | 581 | Использование кодов | `id`, `referal_user_id`, `referer_user_id` |
| `user_blocks.csv` | 246 | Блокировки | `user_id`, `block_start`, `block_end`, `block_reason`, `type` (BAN_TEMP/BAN_FOREVER) |
| `metric_values.csv` | 955 | Готовые KPI владельца | `metric_name` (mrr, arppu, churn…), `value`, `started_at`, `ended_at` |
| `task_history.csv` | 371 | Серверные задачи | `name`, `stage_msg`, `error_msg`, `created_at` |
| `mobile_version.csv` | 58 | Версии приложения и флаги | `version`, `platform`, `global_settings` (JSON: ads и др.) |
| `nodes.csv` | 253 | VPN-ноды | `id`, `remna_node_id`, `location_id`, `free_pool`, `ip` |
| `locations.csv` | 250 | Локации | `id`, `name`, `country_code`, `beta` |
| `product.csv` | 5 | Тарифы | `id`, `name`, `amount` (USD), `currency` |
| `product_periods.csv` | 4 | Периоды подписки | `id`, `name`, `duration_months` |
| `product_trial.csv` | 1 | Пробный период | `product_id=5`, `amount=1.00 USD`, `duration_days=3` |
| `product_period_discounts.csv` | 9 | Скидки | `product_id`, `period_id`, `discount_percent` |
| `payment_providers.csv` | 4 | Платёжные провайдеры | `id`, `name`, `base_currency`, `is_active` |
| `payment_categories.csv` | 3 | Категории оплаты | `id`, `name`, `is_active` |
| `currency_rates.csv` | 3 | Курсы к USD | `country_code`, `currency_code`, `rate_per_usd` |
| `client_app_config.csv` | 4 | Статусы платформ | `platform`, `status` |
| `country_disabled_products.csv` | 3 | Отключения тарифов по странам | `country_code`, `product_id` (Basic отключён в KZ/RU/US) |
| `referral_config.csv` | 1 | Настройки рефералов | `percentage=10` |
| `save_location.csv` | 68 549 | Выбор локаций | `id`, `user_id`, `location_id`, `session_id` |
| `server_categories.csv` | 0 | Категории серверов | пусто |

`db_structure/*.csv` — DDL-фрагменты (колонки + внешние ключи). Использованы для восстановления схемы.

Дополнительно: `logs.zip` — 926 вложенных архивов по 787 пользователям (папка = `user_id`). Внутри: `*.log` (логи приложения), `vpn_error_log.txt`, `peepster_logs.txt`. Обработаны **полностью (926/926)** через Range, без сохранения архива целиком.

---

## 2. Агрегированные результаты (`data/`)

> В публичную версию включены только агрегаты. Файлы с `user_id` и сырыми строками логов (события трафика/reward, сырые примеры ошибок, архивы логов) не публикуются; в `h2_traffic_userdays.csv` удалён `user_id`.

| Файл | Содержание |
|---|---|
| `h1_multiaccount_summary.csv` | Сводка по кластерам push-токенов и доле триалов |
| `h1_device_clusters.csv` | Кластеры: размер, число триалов, удалённых, срок |
| `h1_trial_abuse_estimate.csv` | Кластеры с ≥2 триалами, «лишние» триалы |
| `h3_conversion_overall.csv` | Воронка триал → оплата |
| `h3_time_to_purchase.csv` | Время от триала до первой оплаты |
| `h3_first_paid_product.csv` | Первый платный тариф по когортам |
| `h3_cohorts.csv` | Регистрации, триалы, оплаты по месяцам |
| `h3_ltv_by_cohort.csv` | Заказы/чек/повторные покупки по когортам |
| `h3_free_duration_summary.csv` | Время на free до покупки: медианы и перцентили |
| `h3_free_duration_buckets.csv` | Распределение сроков: регистрация→оплата и регистрация→триал |
| `h5_plans.csv` | Подписки по тарифам, отключения, длительность |
| `h5_active_subscriptions.csv` | Активные подписки на конец периода |
| `h5_plan_transitions.csv` | Матрица переходов между тарифами |
| `h5_kpi_monthly.csv` | MRR, churn, retention, LTV по месяцам |
| `h5_connection_summary.csv` | Сводка по 22,75 млн серверных подключений |
| `h5_connection_activity.csv` | Активность: платящие vs бесплатные (медианы коннектов/дней) |
| `h5_connection_monthly.csv` | Подключения и пользователи по месяцам |
| `h4_connection_nodes.csv` | Топ-30 нод по подключениям (node_ref, без реальных ID) |
| `h6_ads_vs_conversion.csv` | Конверсия смотревших/не смотревших рекламу |
| `h6_views_distribution.csv` | Распределение числа просмотров |
| `h6_reward_logs_summary.csv` | Reward-события из логов |
| `h6_reward_logs_by_user.csv` | Reward-события по пользователям (внутренний, не публикуется) |
| `h7_transactions_by_provider.csv` | Статусы транзакций по провайдерам |
| `h7_transactions_by_month.csv` | Статусы транзакций по месяцам |
| `h7_saved_payment_methods.csv` | Доля отключённых карт |
| `h7_referral_summary.csv` | Сводка рефералов |
| `h2_traffic_userdays.csv` | User-day: потребление, лимит, оценка расширений рекламой |
| `h2_traffic_summary.csv` | Квантили и доли по трафику |
| `traffic_events.csv` | Все события `Traffic info changed` |
| `reward_events.csv` | События rewarded-рекламы из логов |
| `h4_error_categories.csv` | Категории ошибок и частота на 1000 строк |
| `h4_error_rate_by_segment.csv` | Частота ошибок: бесплатные vs платящие |
| `h4_error_rate_by_os.csv` | Частота ошибок по ОС |
| `h4_error_rate_by_version.csv` | Частота ошибок по версии приложения |
| `h4_top_signatures.csv` | Топ нормализованных сигнатур ошибок |
| `h4_user_blocks.csv` | Причины и типы блокировок |
| `h4_task_history_errors.csv` | Ошибки серверных задач |
| `h2_monthly_limit_evidence.csv` | Результат поиска месячного лимита 15 ГБ (пусто — не логируется) |
| `h1_log_device_id_samples.csv` | Примеры строк с упоминанием device/advertising id в логах |
| `logs_archives.csv`, `logs_archives_free.csv` | Агрегаты по извлечённым архивам |
| `logs_error_samples*.csv` | Примеры строк ошибок |
| `log_target_users.csv` | Список бесплатных пользователей для выборки логов |

---

## 3. Важные замечания по полям

- `devices.device_identifier` — **build fingerprint** (например, `AP3A.240905.015.A2`), повторяется у тысяч устройств; **не** является уникальным идентификатором устройства.
- `devices.id` — UUID конкретной установки/регистрации устройства, уникален.
- `users.appmetrica_device_id` и `appmetrica_profile_id` в дампе **пусты**.
- `users.email` маскирован (`***@domain`), `password` — bcrypt-хеш.
- `orders.amount` и `transactions.amount` — в валюте провайдера (`provider_id`: 2 — RUB, 1 — KZT, 3 — USD), не в USD.
- `trial_used_at = 1970-01-01` — признак «триал не использован»; в анализе используется условие `> 2000-01-01`.
- Трафик в БД **не хранится**; восстанавливается только из клиентских логов (`TrafficLimitBloc`).
- Месячный лимит 15 ГБ в клиентских логах не встречается (0 строк `month/monthly/месяц` в проверенных архивах) — в анализе только суточный (500 МБ).
- Клиентские логи не содержат устойчивого идентификатора устройства: AdvertisingId упоминается как подсистема, но без значения; поэтому мультиаккаунтинг оценивается по FCM-токену из БД.
