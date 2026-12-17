import argparse
import json
import logging
import os
from pathlib import Path
from typing import List, Optional, Tuple

import pyodbc
from dotenv import load_dotenv
from selenium import webdriver
from selenium.common.exceptions import TimeoutException
from selenium.webdriver.common.by import By
from selenium.webdriver.edge.options import Options
from selenium.webdriver.edge.service import Service
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait
from webdriver_manager.microsoft import EdgeChromiumDriverManager

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)

RETRY_TIMEOUTS = (30, 45, 60)


def get_db_connection() -> pyodbc.Connection:
    conn_str = (
        f"DRIVER={{{os.environ['DB_DRIVER']}}};"
        f"SERVER={os.environ['DB_SERVER']};"
        f"DATABASE={os.environ['DB_DATABASE']};"
        f"UID={os.environ['DB_USERNAME']};"
        f"PWD={os.environ['DB_PASSWORD']}"
    )
    return pyodbc.connect(conn_str)


def build_driver() -> webdriver.Edge:
    edge_options = Options()
    edge_options.add_argument("--headless")
    edge_options.add_argument("--no-sandbox")
    edge_options.add_argument("--disable-dev-shm-usage")
    edge_options.add_argument("--disable-gpu")

    service = Service(EdgeChromiumDriverManager().install())
    return webdriver.Edge(service=service, options=edge_options)


def fetch_table_text(driver: webdriver.Edge, url: str, table_xpath: str) -> Optional[str]:
    driver.get(url)

    for attempt, timeout in enumerate(RETRY_TIMEOUTS, start=1):
        try:
            driver.refresh()
            element = WebDriverWait(driver, timeout).until(
                EC.presence_of_element_located((By.XPATH, table_xpath))
            )
            return element.text
        except TimeoutException:
            logging.warning(
                "Timeout na tentativa %d/%d (%ds) para a URL configurada.",
                attempt,
                len(RETRY_TIMEOUTS),
                timeout,
            )

    logging.error("Falha após %d tentativas de coleta.", len(RETRY_TIMEOUTS))
    return None


def parse_metrics(table_text: str) -> List[Tuple[str, float, float]]:
    lines = [line.strip() for line in table_text.replace(" %", "").splitlines() if line.strip()]

    host_idx = lines.index("Host")
    memory_idx = lines.index("Memory used")
    cpu_idx = lines.index("CPU usage")

    host_count = memory_idx - host_idx - 1
    records: List[Tuple[str, float, float]] = []

    for offset in range(1, host_count + 1):
        host = lines[host_idx + offset]
        raw_memory = lines[memory_idx + offset]
        raw_cpu = lines[cpu_idx + offset]

        memory_used = 0.0 if raw_memory == "-" else float(raw_memory.replace(",", "."))
        cpu_usage = 0.0 if raw_cpu == "-" else float(raw_cpu.replace(",", "."))
        records.append((host, memory_used, cpu_usage))

    return records


def save_metrics(records: List[Tuple[str, float, float]]) -> None:
    if not records:
        return

    sql = """
        INSERT INTO monitoring.server_metrics (host_id, memory_used, cpu_used, collected_at)
        VALUES (?, ?, ?, GETDATE())
    """
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.executemany(sql, records)
        conn.commit()


def load_targets(config_path: Path, window: int) -> List[dict]:
    with config_path.open("r", encoding="utf-8") as file:
        data = json.load(file)
    return data.get(str(window), [])


def main() -> None:
    parser = argparse.ArgumentParser(description="Coletor RPA de métricas de servidores.")
    parser.add_argument("--window", type=int, choices=[5, 10], required=True, help="Janela em minutos (5 ou 10).")
    parser.add_argument(
        "--config",
        type=Path,
        default=Path("config/targets.json"),
        help="Caminho para o arquivo JSON de alvos.",
    )
    args = parser.parse_args()

    table_xpath = os.environ["DYNATRACE_TABLE_XPATH"]
    targets = load_targets(args.config, args.window)

    if not targets:
        logging.warning("Nenhum alvo configurado para a janela de %d minutos.", args.window)
        return

    driver = build_driver()
    try:
        for target in targets:
            group_name = target["group"]
            url = target["url"]
            logging.info("Iniciando coleta do grupo: %s", group_name)

            table_text = fetch_table_text(driver, url, table_xpath)
            if not table_text:
                continue

            records = parse_metrics(table_text)
            save_metrics(records)
            logging.info("Coleta concluída para %s (%d hosts gravados).", group_name, len(records))
    finally:
        driver.quit()


if __name__ == "__main__":
    main()
