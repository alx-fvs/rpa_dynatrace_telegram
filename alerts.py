import argparse
import logging
import os
import time
from typing import List, Tuple

import pyodbc
import telebot
from dotenv import load_dotenv

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)


def get_db_connection() -> pyodbc.Connection:
    conn_str = (
        f"DRIVER={{{os.environ['DB_DRIVER']}}};"
        f"SERVER={os.environ['DB_SERVER']};"
        f"DATABASE={os.environ['DB_DATABASE']};"
        f"UID={os.environ['DB_USERNAME']};"
        f"PWD={os.environ['DB_PASSWORD']}"
    )
    return pyodbc.connect(conn_str)


def get_excluded_hosts() -> List[str]:
    raw_hosts = os.getenv("EXCLUDED_HOSTS", "")
    return [host.strip() for host in raw_hosts.split(",") if host.strip()]


def fetch_alerts(window_minutes: int, chat_id: str, excluded_hosts: List[str]) -> List[Tuple]:
    exclusion_clause = ""
    params: List = [-window_minutes, chat_id]

    if excluded_hosts:
        placeholders = ", ".join("?" for _ in excluded_hosts)
        exclusion_clause = f"AND sm.host_id NOT IN ({placeholders})"
        params.extend(excluded_hosts)

    sql = f"""
        WITH latest_metrics AS (
            SELECT
                host_id,
                MAX(collected_at) AS last_collected_at
            FROM monitoring.server_metrics
            WHERE collected_at >= DATEADD(MINUTE, ?, GETDATE())
            GROUP BY host_id
        )
        SELECT
            ag.telegram_group_id AS chat_id,
            cmdb.application_name AS app_name,
            sm.host_id,
            sm.cpu_used,
            sm.memory_used,
            CONVERT(VARCHAR(19), sm.collected_at, 20) AS collected_at
        FROM monitoring.server_metrics AS sm
        INNER JOIN latest_metrics AS lm
            ON sm.host_id = lm.host_id
            AND sm.collected_at = lm.last_collected_at
        INNER JOIN monitoring.cmdb AS cmdb
            ON cmdb.host_name = sm.host_id
        INNER JOIN monitoring.apm_groups AS ag
            ON cmdb.application_code = ag.apm_code
        LEFT JOIN monitoring.host_cpu_thresholds AS hc
            ON hc.host_id = sm.host_id
        LEFT JOIN monitoring.host_memory_thresholds AS hm
            ON hm.host_id = sm.host_id
        WHERE ag.telegram_group_id = ?
          AND (
                CAST(sm.cpu_used AS NUMERIC(5, 2)) >= COALESCE(CAST(hc.max_cpu AS NUMERIC(5, 2)), 90)
                OR CAST(sm.memory_used AS NUMERIC(5, 2)) >= COALESCE(CAST(hm.max_memory AS NUMERIC(5, 2)), 90)
          )
          {exclusion_clause};
    """

    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(sql, params)
        return cursor.fetchall()


def send_alerts(rows: List[Tuple]) -> None:
    if not rows:
        logging.info("Nenhum alerta disparado na janela consultada.")
        return

    bot = telebot.TeleBot(os.environ["TELEGRAM_BOT_TOKEN"])

    # Itera sobre cada anomalia detectada e dispara a notificação no Telegram
    for chat_id, app_name, host_id, cpu_used, memory_used, collected_at in rows:
        message = (
            f"{app_name}\n"
            f"Host: {host_id}\n"
            f"CPU: {cpu_used}%\n"
            f"Memória: {memory_used}%\n"
            f"Coleta: {collected_at}"
        )
        bot.send_message(chat_id, message)
        logging.info("Alerta enviado para %s | Host: %s", chat_id, host_id)
        time.sleep(3)


def main() -> None:
    parser = argparse.ArgumentParser(description="Disparador de alertas de servidores via Telegram.")
    parser.add_argument("--window", type=int, choices=[5, 10], required=True, help="Janela em minutos (5 ou 10).")
    args = parser.parse_args()

    chat_env_key = f"TELEGRAM_CHAT_ID_{args.window}MIN"
    chat_id = os.environ[chat_env_key]
    excluded_hosts = get_excluded_hosts() if args.window == 10 else []

    rows = fetch_alerts(args.window, chat_id, excluded_hosts)
    send_alerts(rows)


if __name__ == "__main__":
    main()
