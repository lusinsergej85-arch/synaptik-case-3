# Агрегированные данные

В этой папке — только агрегаты без персональных данных.

Не публикуются файлы с `user_id` и сырыми строками логов:
`traffic_events.csv`, `reward_events.csv`, `logs_error_samples*.csv`,
`h1_log_device_id_samples.csv`, `logs_archives*.csv`, `log_target_users.csv`,
`h6_reward_logs_by_user.csv`, `h2_monthly_limit_evidence.csv`.
В `h2_traffic_userdays.csv` удалён `user_id`.

Часть файлов (например, `logs_archives*.csv`, `traffic_events.csv`) создаётся
скриптами заново при воспроизведении — см. `../README.md`.
