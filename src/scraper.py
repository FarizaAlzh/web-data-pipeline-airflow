import json
import re
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE_URL = "https://www.sulpak.kz/f/noutbuki"
SITE_ROOT = "https://www.sulpak.kz"
PAGES = 26
OUTPUT_PATH = Path("data/sample.json")
USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"
)
CARD_SELECTOR = "#products .product__item-js"
NEXT_SELECTOR = "#paginator li.pagination__next a"
POPUP_SELECTOR = ".popup__wrapper"
PAGE_DELAY_SECONDS = 2


def digits(text):
    return int(re.sub(r"\D", "", text)) if text else None


def parse_specs(text):
    if not text:
        return None, None
    ram = re.search(r"памяти:\s*(\d+)\s*GB", text, re.IGNORECASE)
    storage = re.search(r"накопителя:\s*([^/]+)", text, re.IGNORECASE)
    ram_gb = int(ram.group(1)) if ram else None
    storage_raw = storage.group(1).strip() if storage else None
    return ram_gb, storage_raw


def parse_card(card):
    link = card.query_selector("a.product__item-images")
    old_price = card.query_selector(".product__item-price-old")
    reviews = card.query_selector(".product__item-reviews")
    description = card.query_selector(".product__item-description")
    href = link.get_attribute("href") if link else None

    specs_raw = " ".join(description.inner_text().split()) if description else None
    ram_gb, storage_raw = parse_specs(specs_raw)

    return {
        "code": card.get_attribute("data-code"),
        "name": card.get_attribute("data-name"),
        "brand": card.get_attribute("data-brand"),
        "price": int(card.get_attribute("data-price") or 0) or None,
        "old_price": digits(old_price.inner_text()) if old_price else None,
        "reviews_text": reviews.inner_text().strip() if reviews else None,
        "in_stock": "Есть в наличии" in card.inner_text(),
        "ram_gb": ram_gb,
        "storage_raw": storage_raw,
        "specs_raw": specs_raw,
        "url": SITE_ROOT + href if href else None,
    }


def close_popups(page):
    page.evaluate(
        "(selector) => document.querySelectorAll(selector).forEach(e => e.remove())",
        POPUP_SELECTOR,
    )


def first_code(page):
    element = page.query_selector(CARD_SELECTOR)
    return element.get_attribute("data-code") if element else None


def click_next(page, page_number):
    try:
        page.wait_for_selector(NEXT_SELECTOR, state="attached", timeout=15000)
    except Exception:
        print(f"page {page_number}: next button not found")
        page.screenshot(path=f"debug_page_{page_number}.png")
        return False

    close_popups(page)
    previous_code = first_code(page)
    page.eval_on_selector(NEXT_SELECTOR, "element => element.click()")

    try:
        page.wait_for_function(
            "([pageNumber, previousCode, cardSelector]) => {"
            "  const paginator = document.querySelector('#paginator');"
            "  const card = document.querySelector(cardSelector);"
            "  return paginator"
            "    && paginator.getAttribute('data-currentpage') === String(pageNumber)"
            "    && card"
            "    && card.getAttribute('data-code') !== previousCode;"
            "}",
            arg=[page_number, previous_code, CARD_SELECTOR],
            timeout=30000,
        )
        return True
    except Exception as error:
        print(f"page {page_number}: did not load ({type(error).__name__})")
        return False


def save(rows):
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(
        json.dumps(list(rows.values()), ensure_ascii=False, indent=2),
        encoding="utf8",
    )
    print(f"saved {len(rows)} records to {OUTPUT_PATH}")


def main():
    rows = {}
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            context = browser.new_context(
                user_agent=USER_AGENT,
                locale="ru-RU",
                viewport={"width": 1366, "height": 900},
            )
            page = context.new_page()
            page.goto(BASE_URL, wait_until="domcontentloaded", timeout=60000)
            page.wait_for_selector(CARD_SELECTOR, state="attached", timeout=40000)
            close_popups(page)

            for page_number in range(1, PAGES + 1):
                if page_number > 1:
                    time.sleep(PAGE_DELAY_SECONDS)
                    if not click_next(page, page_number):
                        break

                cards = page.query_selector_all(CARD_SELECTOR)
                for card in cards:
                    item = parse_card(card)
                    if item["code"]:
                        rows[item["code"]] = item
                print(f"page {page_number}: {len(cards)} cards, {len(rows)} unique so far")

            browser.close()
    finally:
        save(rows)


if __name__ == "__main__":
    main()