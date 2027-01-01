import os
import re
import time
import json
import random
import shutil
import mimetypes
from pathlib import Path
from urllib.parse import urlparse

import urllib3
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from bs4 import BeautifulSoup

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

DOMAINS = [
    "https://game-nest.ir",
    "https://78262c.portal.ir"
]
API_PATH = "/site/api/v1/plugins/torob/products"

# متغیری برای ذخیره ترکیب برنده: (دامنه سالم، وضعیت پروکسی)
working_config = None


def sanitize_filename(name):
    # حذف تمام کاراکترهای غیرمجاز در نام پوشه‌های ویندوز
    clean_name = re.sub(r'[<>:"/\\|?*]', '', str(name))
    # حذف فاصله‌ها و نقطه‌های اضافه از ابتدا و انتهای نام
    return clean_name.strip(" .")


def fetch_page(session, page, size):
    global working_config

    # اگر قبلاً ترکیب سالم پیدا شده، مستقیماً از همان استفاده کن
    if working_config:
        base_url, trust_env = working_config
        session.trust_env = trust_env
        res = session.get(
            base_url + API_PATH,
            params={"page": page, "size": size},
            timeout=30,
            verify=False
        )
        res.raise_for_status()
        return res, "https://game-nest.ir"

    # فقط برای اولین بار همه حالت‌ها را تست کن
    for base_url in DOMAINS:
        for trust_env in (False, True):
            try:
                print(f"Trying: {base_url} (proxy={trust_env})")
                session.trust_env = trust_env
                res = session.get(
                    base_url + API_PATH,
                    params={"page": page, "size": size},
                    timeout=30,
                    verify=False
                )
                res.raise_for_status()

                # ذخیره تنظیمات سالم برای صفحات بعدی
                working_config = (base_url, trust_env)
                print(f"✅ Locked onto: {base_url} (proxy={trust_env})")
                return res, "https://game-nest.ir"
            except Exception:
                continue

    raise ConnectionError("NO DOMAIN IN TOUCH.")


def receive():

    session = requests.Session()

    # 1. اضافه کردن هدر مرورگر واقعی برای دور زدن محدودیت‌های فایروال
    session.headers.update({
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
        "Accept-Language": "fa-IR,fa;q=0.9,en-US;q=0.8,en;q=0.7",
        "Connection": "keep-alive"
    })

    page = 1
    size = 25
    all_urls = []

    while True:

        res, active_url = fetch_page(session, page, size)
        products = res.json().get("products", [])

        if not products:
            break

        for p in products:
            if not p["availablity"]:
                continue
            all_urls.append({
                "id": p["product_id"],
                "url": p["page_url"]
            })

        print(f"Page {page} -> {len(products)} Products")
        page += 1
        time.sleep(random.uniform(1.0, 0.5))

    with open("product_urls.json", "w", encoding="utf-8") as f:
        json.dump(all_urls, f, ensure_ascii=False, indent=4)

    print("Received")
    print("Going for listing")
    listing()
    return "done"


def listing():
    global working_config

    base_url, trust_env = working_config

    session = requests.Session()
    session.trust_env = trust_env

    # 1. اضافه کردن هدر مرورگر واقعی برای دور زدن محدودیت‌های فایروال
    session.headers.update({
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
        "Accept-Language": "fa-IR,fa;q=0.9,en-US;q=0.8,en;q=0.7",
        "Connection": "keep-alive"
    })

    # 2. تنظیم تلاش مجدد خودکار (Retry) در صورت قطع شدن لحظه‌ای ارتباط
    retries = Retry(
        total=3,
        backoff_factor=2,  # مکث 2، 4 و 8 ثانیه‌ای بین تلاش‌های مجدد
        status_forcelist=[429, 500, 502, 503, 504]
    )
    session.mount("https://", HTTPAdapter(max_retries=retries))

    with open("product_urls.json", "r", encoding="utf-8") as f:
        products = json.load(f)

    base_dir = "./list"
    os.makedirs(base_dir, exist_ok=True)

    # مجموعه نام پوشه‌های محصولاتی که در حال حاضر موجود هستند
    valid_folders = {sanitize_filename(item["url"]) for item in products}

    for item in products:
        url = base_url + item["url"]

        try:
            # 3. ایجاد وقفه تصادفی بین هر درخواست (بسیار مهم)
            time.sleep(random.uniform(0.7, 0.3))

            r = session.get(
                url,
                timeout=30,
                verify=False
            )
            r.raise_for_status()

            soup = BeautifulSoup(r.text, "html.parser")

            # =========================
            # Options
            # =========================

            options = []
            price = None

            for op in soup.find_all("option"):

                stock = op.get("data-stock")
                option_price = op.get("data-price")
                option_title = op.get_text(strip=True)

                if stock is None:
                    continue

                options.append({
                    "title": option_title,
                    "price": (
                        int(option_price)
                        if option_price
                        else None
                    )
                })

                price = option_price

            # =========================
            # Features
            # =========================

            features = {}

            for item_div in soup.select(".product-header-features > div"):
                rows = item_div.find_all("div")

                if len(rows) >= 2:
                    key = rows[0].get_text(strip=True)
                    value = rows[1].get_text(strip=True)
                    features[key] = value

            # =========================
            # Meta Data
            # =========================

            title_tag = soup.find("meta", property="og:title")
            title = title_tag["content"] if title_tag else "No Title"

            image_tag = soup.find("meta", property="og:image")
            image = image_tag["content"] if image_tag else None

            if image:
                image = image.split("?")[0]
                if image.startswith("/"):
                    image = "https://game-nest.ir" + image

            desc_tag = soup.find("meta", property="og:description")
            desc = desc_tag["content"] if desc_tag else ""

            # =========================
            # Product Data
            # =========================

            product_data = {
                "id": item["id"],
                "title": title,
                "price": int(price) if price else 0,
                "image": image,
                "description": desc,
                "features": features,
                "options": options,
                "url": url,
                "posted": False
            }

            # =========================
            # Save Separately
            # =========================

            product_dir = os.path.join(
                base_dir,
                sanitize_filename(item["url"])
            )

            print("=" * 50)
            print(f"URL: {url}")

            if check_file_existence(product_dir, "product.json", product_data):
                print("✅ No Change")
            else:
                os.makedirs(product_dir, exist_ok=True)

                # دانلود تصویر در پوشه محصول
                local_img = download_image(session, image, product_dir)
                product_data["local_image"] = local_img

                product_path = os.path.join(product_dir, "product.json")

                with open(product_path, "w", encoding="utf-8") as f:
                    json.dump(
                        product_data,
                        f,
                        ensure_ascii=False,
                        indent=4
                    )

                print("✅ Changed & Image Saved")
                time.sleep(0.2)

            print("=" * 50)

        except Exception as e:
            print("Error:", url, e)

        time.sleep(0.3)

    # =========================
    # حذف پوشه محصولاتی که دیگر در سایت موجود نیستند
    # =========================
    for folder_name in os.listdir(base_dir):
        folder_path = os.path.join(base_dir, folder_name)
        if os.path.isdir(folder_path) and folder_name not in valid_folders:
            shutil.rmtree(folder_path, ignore_errors=True)
            print(f"🗑️ Removed unavailable product folder: {folder_name}")


def download_image(session, image_url, save_dir):
    if not image_url:
        return None
    try:
        res = session.get(image_url, timeout=30, verify=False)
        res.raise_for_status()

        # تشخیص پسوند واقعی از هدر سرور، و در صورت نبودن از لینک
        content_type = res.headers.get("Content-Type", "").split(";")[0].strip()
        ext = mimetypes.guess_extension(content_type)
        if not ext or ext == ".jpe":
            ext = os.path.splitext(urlparse(image_url).path)[1] or ".jpg"

        image_path = Path(save_dir) / f"image{ext}"
        image_path.write_bytes(res.content)

        # برگرداندن مسیر تمیز با اسلش استاندارد (/) برای ذخیره در JSON
        return "./" + image_path.as_posix()
    except Exception as e:
        print(f"⚠️ Image download failed ({image_url}): {e}")
        return None


def check_file_existence(file_path, filename, data):

    path = os.path.join(file_path, filename)

    if not os.path.exists(path):
        return False

    with open(path, "r", encoding="utf-8") as file:
        saved_data = json.load(file)

    saved_data.pop("posted", None)
    saved_data.pop("local_image", None)

    data = data.copy()
    data.pop("posted", None)
    data.pop("local_image", None)

    return saved_data == data


if __name__ == "__main__":
    receive()