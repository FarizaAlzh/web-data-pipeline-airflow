"""Step 1 of the pipeline: scrape laptops from sulpak.kz with Selenium.

The catalog is rendered by JavaScript: the page shows 22 products and a
"Показать еще 22 товара" tile. Each click sends an XHR request
(/Filter/LoadProducts) and appends 22 more cards without reloading the page.
"""

import logging
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
from selenium import webdriver
from selenium.common.exceptions import NoSuchElementException, TimeoutException
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

log = logging.getLogger(__name__)

BASE_URL = "https://www.sulpak.kz/f/noutbuki"
CITY_ID = "1"            # 1 = Almaty; prices depend on the selected city
MAX_CLICKS = 60          # safety limit: ~564 products / 22 per click = 26 clicks
WAIT_SECONDS = 20        # max wait for new cards after a click
PAUSE_SECONDS = 1.0      # polite pause between clicks

# CSS selectors (checked in DevTools on 13.12.2026)
CARD = ".products__items-js .product__item-js[data-code]"
SHOW_MORE = ".products__items-js .product__item-more-text"
LABEL = ".product__item-label:not(.product__item-label-more)"

PROJECT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_DIR / "data"
RAW_CSV_PATH = DATA_DIR / "raw_products.csv"


def build_driver(headless=True):
    """Create a Chrome driver. Selenium Manager downloads chromedriver itself."""
    options = webdriver.ChromeOptions()
    if headless:
        options.add_argument("--headless=new")
    options.add_argument("--window-size=1440,1000")
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-dev-shm-usage")
    options.add_argument("--lang=ru-RU")
    options.add_argument(
        "user-agent=Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
    )
    return webdriver.Chrome(options=options)


def open_catalog(driver):
    """Open the page, fix the city with a cookie and wait for the first cards."""
    driver.get(BASE_URL)
    driver.add_cookie({"name": "city_id", "value": CITY_ID})
    driver.add_cookie({"name": "is_selected_city", "value": "%22true%22"})
    driver.get(BASE_URL)  # reload so the cookie is applied
    WebDriverWait(driver, WAIT_SECONDS).until(
        EC.presence_of_all_elements_located((By.CSS_SELECTOR, CARD))
    )
    log.info("Catalog opened, first cards: %d", count_cards(driver))


def count_cards(driver):
    return len(driver.find_elements(By.CSS_SELECTOR, CARD))


def click_show_more(driver):
    """Click 'Показать еще' until it disappears. Returns the number of clicks."""
    clicks = 0
    while clicks < MAX_CLICKS:
        try:
            button = driver.find_element(By.CSS_SELECTOR, SHOW_MORE)
        except NoSuchElementException:
            log.info("No 'show more' button: all products are loaded")
            break

        before = count_cards(driver)
        # execute_script: the tile can be covered by other elements
        driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", button)
        driver.execute_script("arguments[0].click();", button)
        try:
            # dynamic content: wait until JS has added new cards to the DOM
            WebDriverWait(driver, WAIT_SECONDS).until(lambda d: count_cards(d) > before)
        except TimeoutException:
            log.warning("No new cards after click %d, stopping", clicks + 1)
            break

        clicks += 1
        log.info("Click %d: cards %d -> %d (url: %s)",
                 clicks, before, count_cards(driver), driver.current_url)
        time.sleep(PAUSE_SECONDS)
    return clicks


def text_or_none(card, selector):
    """Text of the first element inside the card (spaces collapsed), or None."""
    found = card.find_elements(By.CSS_SELECTOR, selector)
    if not found:
        return None
    return " ".join(found[0].get_attribute("textContent").split()) or None


def parse_card(card, scraped_at):
    """Turn one product card into a flat dict of raw strings."""
    links = card.find_elements(By.CSS_SELECTOR, ".product__item-name a")
    labels = []
    for element in card.find_elements(By.CSS_SELECTOR, LABEL):
        label = " ".join(element.get_attribute("textContent").split())
        if label and label not in labels:
            labels.append(label)
    return {
        "product_code": card.get_attribute("data-code"),
        "name": card.get_attribute("data-name"),
        "brand": card.get_attribute("data-brand"),
        "data_price": card.get_attribute("data-price"),
        "price_text": text_or_none(card, ".product__item-price"),
        "old_price_text": text_or_none(card, ".product__item-price-old"),
        "discount_text": text_or_none(card, ".product__label-discount"),
        # in stock: "Есть в наличии"; out of stock cards have another element
        "availability": (text_or_none(card, ".product__item-showcase")
                         or text_or_none(card, ".product__item-stock-empty")),
        "reviews_text": text_or_none(card, ".product__item-reviews"),
        "specs_text": text_or_none(card, ".product__item-description"),
        "labels": " | ".join(labels),
        "url": links[0].get_attribute("href") if links else None,
        "scraped_at": scraped_at,
    }


def run(headless=True):
    DATA_DIR.mkdir(exist_ok=True)
    scraped_at = datetime.now(ZoneInfo("Asia/Almaty")).isoformat(timespec="seconds")
    driver = build_driver(headless)
    try:
        open_catalog(driver)
        clicks = click_show_more(driver)
        cards = driver.find_elements(By.CSS_SELECTOR, CARD)
        log.info("Clicks: %d, cards on page: %d", clicks, len(cards))
        rows = [parse_card(card, scraped_at) for card in cards]
    finally:
        driver.quit()  # always close Chrome, even after an error

    df = pd.DataFrame(rows)
    if df.empty:
        raise RuntimeError("Scraper collected 0 products")
    df.to_csv(RAW_CSV_PATH, index=False, encoding="utf-8")
    log.info("Scraped %d raw records -> %s", len(df), RAW_CSV_PATH.relative_to(PROJECT_DIR))
    return str(RAW_CSV_PATH)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    run(headless=False)  # visible browser when run by hand: good for the demo
