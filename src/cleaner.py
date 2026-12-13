"""Step 2 of the pipeline: clean raw_products.csv -> clean_products.csv."""

import logging
import re
from pathlib import Path

import pandas as pd

log = logging.getLogger(__name__)

PROJECT_DIR = Path(__file__).resolve().parent.parent
RAW_CSV_PATH = PROJECT_DIR / "data" / "raw_products.csv"
CLEAN_CSV_PATH = PROJECT_DIR / "data" / "clean_products.csv"
MIN_RECORDS = 200

# "Категория: Для работы и учебы / Объем оперативной памяти: 8 GB / ..." -> our column names
SPEC_COLUMNS = {
    "Категория": "category",
    "Объем оперативной памяти": "ram",
    "Тип оперативной памяти": "ram_type",
    "Тип и объем накопителя": "storage",
    "Модель видеоадаптера": "gpu",
    "Операционная система": "os",
    "Модель процессора": "cpu",
    "Сканер отпечатков пальцев": "fingerprint",
}
IN_STOCK = ["Есть в наличии", "На витрине", "В наличии, уценка"]
RAM_SIZES = {4, 8, 12, 16, 18, 24, 32, 36, 48, 64, 96, 128}
SEGMENTS = [(0, 300_000, "budget"), (300_000, 600_000, "mid"),
            (600_000, 1_000_000, "upper"), (1_000_000, float("inf"), "premium")]


def normalize_text(value):
    """Strip, collapse spaces; empty string -> None."""
    if pd.isna(value):
        return None
    value = re.sub(r"\s+", " ", str(value)).strip()
    return value or None


def parse_int(value):
    """'183 990 ₸' -> 183990, 'от 492 792 ₸' -> 492792, '13 отзывов' -> 13, None -> None."""
    if pd.isna(value):
        return None
    digits = re.sub(r"\D", "", str(value))
    return int(digits) if digits else None


def to_gb(number, unit):
    return int(number) * (1024 if unit.upper() == "TB" else 1)


def parse_specs(text):
    """Turn the description 'key: value / key: value' into a dict of our columns."""
    specs = {}
    if not isinstance(text, str):  # missing description (NaN)
        return specs
    for part in text.split(" / "):
        if ":" in part:
            key, value = part.split(":", 1)
            column = SPEC_COLUMNS.get(key.strip())
            if column:
                specs[column] = value.strip()
    return specs


def parse_laptop(name, specs_text):
    """Hardware columns from the description; the name is a fallback for missing values."""
    specs = parse_specs(specs_text)
    name = name if isinstance(name, str) else ""
    sizes = re.findall(r"(SSD\s*)?(\d+)\s*(GB|TB)", name, re.IGNORECASE)

    ram = re.search(r"(\d+)\s*GB", specs.get("ram", ""))
    ram_gb = int(ram.group(1)) if ram else None
    if ram_gb is None:  # name: the first "16GB" that looks like RAM
        ram_gb = next((int(n) for ssd, n, unit in sizes
                       if not ssd and unit.upper() == "GB" and int(n) in RAM_SIZES), None)

    storage = re.search(r"(SSD|HDD|eMMC)?\s*(\d+)\s*(GB|TB)", specs.get("storage", ""), re.IGNORECASE)
    if storage:
        storage_type = (storage.group(1) or "SSD").upper()
        storage_gb = to_gb(storage.group(2), storage.group(3))
    else:  # name: "SSD 512GB", or the first size of 128GB+ after the RAM
        found = [to_gb(n, unit) for ssd, n, unit in sizes if ssd or to_gb(n, unit) >= 128]
        storage_type = "SSD" if found else None
        storage_gb = found[0] if found else None

    cpu = specs.get("cpu")
    cpu_text = f"{cpu or ''} {name}"
    if re.search(r"\bApple\b|\bM\d\b", cpu_text):
        cpu_brand = "Apple"
    elif re.search(r"Snapdragon|Qualcomm", cpu_text, re.IGNORECASE):
        cpu_brand = "Qualcomm"
    elif re.search(r"Ryzen|Athlon|AMD", cpu_text, re.IGNORECASE):
        cpu_brand = "AMD"
    elif re.search(r"Core|Ultra|Celeron|Pentium|Intel|\bi\d-", cpu_text, re.IGNORECASE):
        cpu_brand = "Intel"
    else:
        cpu_brand = "Other"

    os_text = specs.get("os") or name
    if re.search(r"Win", os_text, re.IGNORECASE):
        os_family = "Windows"
    elif re.search(r"mac", os_text, re.IGNORECASE):
        os_family = "macOS"
    elif re.search(r"Без ОС|NO OS|DOS", os_text, re.IGNORECASE):
        os_family = "No OS"
    else:
        os_family = "Unknown"

    gpu = specs.get("gpu")
    if gpu:  # "RTX 3050 6GB": a GPU with its own memory is discrete
        has_discrete_gpu = int(bool(re.search(r"RTX|GTX|Radeon RX|\bArc\b|\d+\s*GB", gpu)))
    else:    # in the name "16GB" is RAM, so look only for GPU model names
        has_discrete_gpu = int(bool(re.search(r"RTX|GTX|Radeon RX", name)))

    return {
        "category": specs.get("category"),
        "cpu": cpu,
        "cpu_brand": cpu_brand,
        "ram_gb": ram_gb,
        "ram_type": specs.get("ram_type"),
        "storage_type": storage_type,
        "storage_gb": storage_gb,
        "gpu": gpu,
        "has_discrete_gpu": has_discrete_gpu,
        "os_family": os_family,
        "fingerprint": {"Да": 1, "Нет": 0}.get(specs.get("fingerprint")),
    }


def normalize_brand(brand, name):
    """Missing brand -> the word after 'Ноутбук'; 'ASUS'/'HUAWEI' -> 'Asus'/'Huawei'."""
    if pd.isna(brand) or not brand:
        match = re.match(r"^Ноутбук\s+(\S+)", name or "")
        brand = match.group(1) if match else None
    if brand and brand.isupper() and len(brand) > 3:  # keep short ones: MSI, HP
        brand = brand.title()
    return brand


def price_segment(price):
    for low, high, label in SEGMENTS:
        if low <= price < high:
            return label
    return None


def run():
    df = pd.read_csv(RAW_CSV_PATH, dtype=str)
    log.info("Raw records: %d", len(df))

    # 1. normalize text fields
    for column in ["name", "brand", "availability", "labels", "specs_text", "url"]:
        df[column] = df[column].map(normalize_text)
    df["brand"] = [normalize_brand(b, n) for b, n in zip(df["brand"], df["name"])]

    # 2. drop rows without the key fields
    before = len(df)
    df = df.dropna(subset=["product_code", "name"])
    log.info("Dropped %d rows without product_code or name", before - len(df))

    # 3. remove duplicates (the same laptop can appear twice in the catalog)
    before = len(df)
    df = df.drop_duplicates(subset="product_code", keep="first")
    log.info("Removed %d duplicates", before - len(df))

    # 4. type conversions: text -> integers
    df["product_code"] = df["product_code"].map(parse_int)
    df["price"] = df["data_price"].map(parse_int)          # official price of a new laptop
    df["shown_price"] = df["price_text"].map(parse_int)    # what the card shows ('от ...' for markdown)
    df["old_price"] = df["old_price_text"].map(parse_int)
    df["reviews_count"] = df["reviews_text"].map(parse_int).fillna(0)

    # 5. missing values
    before = len(df)
    df = df[df["price"].notna() & (df["price"] > 0)]
    log.info("Dropped %d rows without a valid price", before - len(df))
    df.loc[df["old_price"] <= df["price"], "old_price"] = None  # not a real discount
    df["availability"] = df["availability"].fillna("Нет данных")
    df["labels"] = df["labels"].fillna("")

    # 6. new columns from the description, name and prices
    parsed = pd.DataFrame([parse_laptop(n, s) for n, s in zip(df["name"], df["specs_text"])],
                          index=df.index)
    df = pd.concat([df, parsed], axis=1)
    df["category"] = df["category"].fillna("Не указано")
    df["discount_pct"] = ((df["old_price"] - df["price"]) / df["old_price"] * 100).round().fillna(0)
    df["in_stock"] = df["availability"].isin(IN_STOCK).astype(int)
    df["is_markdown"] = df["availability"].str.contains("уценка", case=False).astype(int)
    df["price_segment"] = df["price"].map(price_segment)
    df["scrape_date"] = pd.to_datetime(df["scraped_at"]).dt.strftime("%Y-%m-%d")

    # 7. final types and column order
    int_columns = ["product_code", "price", "shown_price", "old_price", "reviews_count",
                   "ram_gb", "storage_gb", "discount_pct", "fingerprint"]
    for column in int_columns:
        df[column] = df[column].astype("Int64")  # Int64 keeps missing values as <NA>

    columns = ["product_code", "name", "brand", "category", "cpu", "cpu_brand", "ram_gb",
               "ram_type", "storage_type", "storage_gb", "gpu", "has_discrete_gpu", "os_family",
               "fingerprint", "price", "shown_price", "old_price", "discount_pct", "price_segment",
               "in_stock", "is_markdown", "availability", "reviews_count", "labels", "url",
               "scrape_date"]
    df = df[columns].sort_values("product_code").reset_index(drop=True)

    if len(df) < MIN_RECORDS:
        raise ValueError(f"Only {len(df)} clean records, need at least {MIN_RECORDS}")

    df.to_csv(CLEAN_CSV_PATH, index=False, encoding="utf-8")
    log.info("Clean records: %d (in stock: %d, brands: %d) -> %s",
             len(df), int(df["in_stock"].sum()), df["brand"].nunique(),
             CLEAN_CSV_PATH.relative_to(PROJECT_DIR))
    return str(CLEAN_CSV_PATH)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    run()
