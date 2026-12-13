"""Airflow DAG: scrape -> clean -> load -> price_report, once a day at 14:00 Almaty time."""

import logging
import sys
from datetime import timedelta
from pathlib import Path

import pendulum
from airflow.sdk import dag, task


PROJECT_DIR = Path(__file__).resolve().parent
if str(PROJECT_DIR) not in sys.path:
    sys.path.insert(0, str(PROJECT_DIR))

log = logging.getLogger(__name__)

default_args = {
    "owner": "arailym_fariza",
    "retries": 2,                          
    "retry_delay": timedelta(minutes=5),  
}


@dag(
    dag_id="sulpak_laptops_pipeline",
    description="Sulpak laptops: scrape -> clean -> SQLite -> price changes",
    schedule="0 14 * * *",                
    start_date=pendulum.datetime(2026, 12, 1, tz="Asia/Almaty"),
    catchup=False,                         
    max_active_runs=1,
    default_args=default_args,
    tags=["final_project", "sulpak"],
)
def sulpak_laptops_pipeline():

    @task(execution_timeout=timedelta(minutes=30))
    def scrape():
        from src import scraper
        log.info("=== STEP 1/4: scraping %s ===", scraper.BASE_URL)
        return scraper.run(headless=True)

    @task
    def clean(raw_path):
        from src import cleaner
        log.info("=== STEP 2/4: cleaning %s ===", raw_path)
        return cleaner.run()

    @task
    def load(clean_path):
        from src import loader
        log.info("=== STEP 3/4: loading %s into SQLite ===", clean_path)
        return loader.run()

    @task
    def price_report(scrape_date):
        from src import price_report as report
        log.info("=== STEP 4/4: price changes for %s ===", scrape_date)
        counts = report.run(scrape_date)
        log.info("=== PIPELINE FINISHED SUCCESSFULLY ===")
        return counts

    price_report(load(clean(scrape())))


sulpak_laptops_pipeline()
