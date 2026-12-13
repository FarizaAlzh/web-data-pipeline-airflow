import json
import re
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = "https://www.sulpak.kz/f/noutbuki"
PAGES = 26
OUT = Path("data/sample.json")
USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"
)
CARD_SELECTOR = "#products .product__item-js"
NEXT_SELECTOR = "#paginator li.pagination__next a"


def digits(text):
    return int(re.sub(r"\D", "", text)) if text else None


def parse_card(card):
    link = card.query_selector("a.product__item-images")
    old = card.query_selector(".product__item-price-old")
    reviews = card.query_selector(".product__item-reviews")
    href = link.get_attribute("href") if link else None
    return {
        "code": card.get_attribute("data-code"),
        "name": card.get_attribute("data-name"),
        "brand": card.get_attribute("data-brand"),
        "price": int(card.get_attribute("data-price") or 0) or None,
        "old_price": digits(old.inner_text()) if old else None,
        "reviews_text": reviews.inner_text().strip() if reviews else None,
        "in_stock": "Есть в наличии" in card.inner_text(),
        "url": "https://www.sulpak.kz" + href if href else None,
    }


def close_popups(page):
    page.evaluate("() => document.querySelectorAll('.popup__wrapper').forEach(e => e.remove())")


def first_code(page):
    el = page.query_selector(CARD_SELECTOR)
    return el.get_attribute("data-code") if el else None


def click_next(page, page_number):
    try:
        page.wait_for_selector(NEXT_SELECTOR, state="attached", timeout=15000)
    except Exception:
        print(f"  page {page_number}: next button not found")
        page.screenshot(path=f"debug_page_{page_number}.png")
        return False

    close_popups(page)
    old = first_code(page)
    page.eval_on_selector(NEXT_SELECTOR, "el => el.click()")
    try:
        page.wait_for_function(
            "([n, old, sel]) => {"
            "  const p = document.querySelector('#paginator');"
            "  const el = document.querySelector(sel);"
            "  return p && p.getAttribute('data-currentpage') === String(n)"
            "    && el && el.getAttribute('data-code') !== old;"
            "}",
            arg=[page_number, old, CARD_SELECTOR],
            timeout=30000,
        )
        return True
    except Exception as e:
        print(f"  page {page_number}: did not load ({type(e).__name__})")
        return False


def save(rows):
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(list(rows.values()), ensure_ascii=False, indent=2), encoding="utf8")
    print(f"saved {len(rows)} records to {OUT}")


def main():
    rows = {}
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(
                user_agent=USER_AGENT,
                locale="ru-RU",
                viewport={"width": 1366, "height": 900},
            )
            page = context.new_page()
            page.goto(BASE, wait_until="domcontentloaded", timeout=60000)
            page.wait_for_selector(CARD_SELECTOR, state="attached", timeout=40000)
            close_popups(page)

            for n in range(1, PAGES + 1):
                if n > 1:
                    time.sleep(2)
                    if not click_next(page, n):
                        break
                cards = page.query_selector_all(CARD_SELECTOR)
                for card in cards:
                    item = parse_card(card)
                    if item["code"]:
                        rows[item["code"]] = item
                print(f"page {n}: {len(cards)} cards, unique so far {len(rows)}")
            browser.close()
    finally:
        save(rows)


if __name__ == "__main__":
    main()