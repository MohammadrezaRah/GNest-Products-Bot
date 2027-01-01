import os
import re
import json
import shutil
from pathlib import Path


def is_plus_product(slug: str, title: str = "") -> bool:
    """
    تشخیص اینکه محصول مربوط به اشتراک پلی‌استیشن پلاس است یا خیر
    """
    combined = f"{slug} {title}".lower()
    return ("plus" in combined) or ("پلاس" in combined)


def get_base_slug(slug: str, title: str = "") -> str:
    base = slug.lower().strip("/")

    patterns = [
        r"-z[123]\b",
        r"-ps[45]\b",
        r"-shared\b",
        r"-\d+$",
    ]

    # ادغام ادیشن‌های Standard و Ultimate / Deluxe / Premium برای تمام بازی‌ها به جز اکانت‌های پلاس
    if not is_plus_product(base, title):
        patterns.extend([
            r"-(standard|deluxe|ultimate|premium)(-edition)?\b",
            r"-edition\b",
            r"-[sudp](?=-|$)",
        ])

    prev = None
    while prev != base:
        prev = base
        for pattern in patterns:
            base = re.sub(pattern, "", base)

    return base.strip("-")


def clean_main_title(title: str, has_multiple_editions: bool = False, is_plus: bool = False) -> str:
    title = title.split("|")[0]

    remove_patterns = [
        r"اکانت\s*قانونی",
        r"ظرفیت\s*(اول|دوم|سوم|۱|۲|۳|1|2|3)?(\s*(اشتراکی|اختصاصی))?",
        r"\b(اشتراکی|اختصاصی)\b",
        r"\bPS[45]\b",
        r"پلی\s*استیشن\s*[45۴۵]",
    ]

    # اگر محصول پلاس نباشد و شامل چند ادیشن باشد، نام ادیشن‌ها از تیتر اصلی حذف شود
    if has_multiple_editions and not is_plus:
        remove_patterns.extend([
            r"\b(Standard|Ultimate|Deluxe|Premium)(\s+Edition)?\b",
            r"(نسخه\s*)?(استاندارد|آلتیمیت|دلوکس|پرمیوم)(\s*ادیشن)?",
        ])

    for pattern in remove_patterns:
        title = re.sub(pattern, "", title, flags=re.IGNORECASE)

    return re.sub(r"\s+", " ", title).strip()


def normalize_console(text: str) -> str:
    """
    تبدیل نام‌های فارسی کنسول به فرمت کوتاه PS4 / PS5
    """
    if not isinstance(text, str):
        return text

    # حالت ترکیبی پلی استیشن 4 و 5
    text = re.sub(r"پلی\s*استیشن\s*[4۴]\s*و\s*[5۵]", "", text)
    # پلی استیشن 5 / ۵
    text = re.sub(r"پلی\s*استیشن\s*[5۵]", " PS5", text)
    # پلی استیشن 4 / ۴
    text = re.sub(r"پلی\s*استیشن\s*[4۴]", " PS4", text)

    return text


def get_variant_account_type(item: dict) -> str:
    """
    تشخیص اختصاصی یا اشتراکی بودن یک زیرمجموعه از روی عنوان یا ویژگی‌های آن
    """
    data = item.get("data", {})
    title = data.get("title", "")
    zarfiat = data.get("features", {}).get("ظرفیت", "")
    combined = f"{title} {zarfiat}"

    if "اختصاصی" in combined:
        return "اختصاصی"
    if "اشتراکی" in combined:
        return "اشتراکی"
    return ""


def filter_cash_options(options: list) -> list:
    """
    اگر محصول دارای آپشن‌های نحوه پرداخت (نقدی / اقساطی) باشد،
    تمام مبلغ‌های نقدی را نگه می‌دارد، اقساطی را حذف می‌کند
    و عبارت 'نحوه پرداخت: نقدی' را از عنوان آپشن پاک می‌کند.
    """
    if not options:
        return options

    has_payment_option = any(
        ("نقدی" in str(op.get("title", ""))) or ("اقساط" in str(op.get("title", "")))
        for op in options
    )

    if not has_payment_option:
        return options

    cash_options = []
    for op in options:
        title = str(op.get("title", "")).strip()
        if "نقدی" in title:
            # حذف بخش نحوه پرداخت از عنوان آپشن
            clean_title = re.sub(
                r"نحوه\s*(?:ی\s*)?پرداخت\s*:\s*نقدی\s*[،,\-|]?\s*",
                "",
                title
            ).strip(" ،,-|")

            # اگر بعد از حذف، چیزی باقی نماند (محصول تک‌گزینه‌ای نقدی/اقساطی)، primary بگذار
            cash_options.append({
                "title": clean_title if clean_title else "primary",
                "price": op.get("price")
            })

    return cash_options if cash_options else options


def expand_option_to_variant(d: dict, slug: str, op: dict, fallback_account_type: str = "") -> dict:
    """
    تبدیل یک آپشن نقدی (مثل 'کنسول: PS4، ظرفیت: دوم') به یک variant مستقل
    با همان ساختار استاندارد بقیه محصولات
    """
    op_title = str(op.get("title", "")).strip()

    # استخراج کنسول از عنوان آپشن
    console_match = re.search(r"PS[45]", op_title, flags=re.IGNORECASE)
    console = f" {console_match.group(0).upper()}" if console_match else ""

    # استخراج ظرفیت از عنوان آپشن
    zarfiat_match = re.search(r"(اول|دوم|سوم|۱|۲|۳|1|2|3)", op_title)
    zarfiat = zarfiat_match.group(1) if zarfiat_match else ""

    if zarfiat == "سوم":
        v_title = f"ظرفیت\u200cسوم"
    elif zarfiat:
        v_title = f"ظرفیت {zarfiat}"
    else:
        v_title = op_title

    # فقط برای ظرفیت غیر از سوم، اگر PS4/PS5 بود اضافه کن
    if zarfiat != "سوم" and console:
        v_title += console

    if fallback_account_type and fallback_account_type not in v_title:
        v_title += f" {fallback_account_type}"

    return {
        "id": d.get("id"),
        "slug": slug,
        "title": v_title.strip(),
        "url": d.get("url"),
        "options": [{"title": "primary", "price": op.get("price")}],
    }


def extract_common_features(items: list) -> tuple[dict, list, bool]:
    """
    استخراج ویژگی‌های مشترک + انتقال قطعی 'ریجن' و 'اختصاصی' + حذف کامل 'نحوه پرداخت'
    """
    all_features = [item["data"].get("features", {}) for item in items]

    if not all_features:
        return {}, [], False

    ignored_keys = {"محصول", "کنسول", "نحوه پرداخت", "نحوه ی پرداخت"}
    variant_only_keys = {"ظرفیت", "کنسول"}

    if len(all_features) > 1:
        common_keys = set(all_features[0].keys())
        for feat in all_features[1:]:
            common_keys &= set(feat.keys())

        common_features = {
            k: all_features[0][k]
            for k in all_features[0]
            if k in common_keys
            and k not in variant_only_keys
            and all(f.get(k) == all_features[0][k] for f in all_features)
        }
    else:
        common_features = {
            k: v for k, v in all_features[0].items()
            if k not in variant_only_keys
        }

    # انتقال قطعی «ریجن» به ویژگی اصلی
    for feat in all_features:
        if "ریجن" in feat and "ریجن" not in common_features:
            common_features["ریجن"] = feat["ریجن"]
            break

    # بررسی اینکه آیا تمام ظرفیت‌های این محصول «اختصاصی» هستند یا خیر
    account_types = [get_variant_account_type(item) for item in items]
    all_exclusive = len(items) > 0 and all(t == "اختصاصی" for t in account_types)

    if all_exclusive:
        common_features["اختصاصی"] = ""

    # 1. اول ویژگی‌های مشترک، «ریجن» و کلیدهای حذفی (مثل نحوه پرداخت) را از زیرمجموعه‌ها حذف کن
    cleaned_variants_features = [
        {
            k: (normalize_console(v) if k == "کنسول" else v)
            for k, v in feat.items()
            if k not in common_features and k not in {"ریجن"} and k not in ignored_keys
        }
        for feat in all_features
    ]

    # 2. سپس کلیدهای حذفی (مثل محصول، کنسول، نحوه پرداخت) را از ویژگی‌های اصلی حذف کن
    common_features = {
        k: v for k, v in common_features.items()
        if k not in ignored_keys
    }

    return common_features, cleaned_variants_features, all_exclusive


def build_variant_title(
    unique_features: dict,
    fallback_title: str,
    all_exclusive: bool = False,
    slug: str = "",
    has_multiple_editions: bool = False,
    is_plus: bool = False
) -> str:
    account_type = ""
    if not all_exclusive:
        if "اختصاصی" in fallback_title:
            account_type = "اختصاصی"
        elif "اشتراکی" in fallback_title:
            account_type = "اشتراکی"

    # تشخیص ادیشن در صورت وجود تفاوت ادیشن بین زیرمجموعه‌ها (فقط برای غیر پلاس)
    edition_label = ""
    if not is_plus:
        if "ادیشن" in unique_features:
            ed_val = unique_features["ادیشن"].strip()
            ed_lower = ed_val.lower()
            if "استاندارد" in ed_val or "standard" in ed_lower:
                edition_label = "Standard"
            elif "دلوکس" in ed_val or "deluxe" in ed_lower:
                edition_label = "Deluxe"
            elif "پرمیوم" in ed_val or "premium" in ed_lower:
                edition_label = "Premium"
            elif "آلتیمیت" in ed_val or "ultimate" in ed_lower:
                edition_label = "Ultimate"
            else:
                edition_label = ed_val
        elif has_multiple_editions:
            combined_check = f"{slug.lower()} {fallback_title.lower()}"
            if "ultimate" in combined_check or "-u-" in slug.lower():
                edition_label = "Ultimate"
            elif "premium" in combined_check or "-p-" in slug.lower():
                edition_label = "Premium"
            elif "deluxe" in combined_check or "-d-" in slug.lower():
                edition_label = "Deluxe"
            else:
                edition_label = "Standard"

    if not unique_features:
        title = fallback_title.split("|")[0].strip()
        title = re.sub(r"/\s*(آنلاین|آفلاین)(\s*و\s*(آنلاین|آفلاین))?", "", title).strip()
        if all_exclusive:
            title = re.sub(r"\bاختصاصی\b", "", title).strip()
        title = re.sub(r"ظرفیت\s*سوم", "ظرفیت\u200cسوم", title)
        return re.sub(r"\s+", " ", normalize_console(title)).strip()

    parts = []
    preferred_order = ["ظرفیت", "کنسول"]

    for key in preferred_order:
        if key in unique_features:
            val = unique_features[key]

            if key == "ظرفیت":
                val = re.sub(r"/\s*(آنلاین|آفلاین)(\s*و\s*(آنلاین|آفلاین))?", "", val).strip()
                # اگر همه اختصاصی بودند، کلمه اختصاصی از کنار ظرفیت پاک شود
                if all_exclusive:
                    val = re.sub(r"\bاختصاصی\b", "", val).strip()
                elif account_type and account_type not in val:
                    val = f"{val} {account_type}"

                # استفاده از نیم‌فاصله (\u200c) برای ظرفیت‌سوم تا بدون اسپیس و جدا از هم باشند
                if val.startswith("سوم"):
                    parts.append(f"{key}\u200c{val}")
                else:
                    parts.append(f"{key} {val}")
            elif key == "کنسول":
                parts.append(normalize_console(val))
            else:
                parts.append(val)

    for key, val in unique_features.items():
        if key not in preferred_order and key != "ادیشن":
            parts.append(f" {key}: {val}")

    # اطمینان از درج PS4 یا PS5 در صورت وجود در اسلاگ یا تیتر خام (برای کنسول‌های غیرترکیبی)
    current_text = "".join(parts)
    if "PS4" not in current_text and "PS5" not in current_text:
        slug_lower = slug.lower()
        title_norm = normalize_console(fallback_title.split("|")[0])
        if "-ps4" in slug_lower or ("PS4" in title_norm and "PS5" not in title_norm):
            parts.append(" PS4")
        elif "-ps5" in slug_lower or ("PS5" in title_norm and "PS4" not in title_norm):
            parts.append(" PS5")

    if edition_label:
        parts.append(f" ({edition_label})")

    return re.sub(r"\s+", " ", "".join(parts)).strip()


def get_variant_sort_key(item: dict) -> tuple:
    """
    تعیین اولویت مرتب‌سازی زیرمجموعه‌ها:
    1. ظرفیت اول
    2. ظرفیت دوم PS4
    3. ظرفیت دوم PS5
    4. ظرفیت سوم
    5. سایر موارد (بر اساس قیمت)
    و در هر ظرفیت (برای غیر پلاس): Standard -> Deluxe -> Premium -> Ultimate
    """
    slug = item.get("slug", "").lower()
    data = item.get("data", {})
    title = data.get("title", "")
    features = data.get("features", {})

    zarfiat = features.get("ظرفیت", "") + " " + title
    console = features.get("کنسول", "") + " " + title

    is_z1 = ("-z1" in slug) or ("اول" in zarfiat)
    is_z2 = ("-z2" in slug) or ("دوم" in zarfiat)
    is_z3 = ("-z3" in slug) or ("سوم" in zarfiat)
    is_ps4 = ("-ps4" in slug) or ("4" in console) or ("۴" in console)
    is_ps5 = ("-ps5" in slug) or ("5" in console) or ("۵" in console)

    if is_z1:
        priority = 1
    elif is_z2 and is_ps4 and not is_ps5:
        priority = 2
    elif is_z2:
        priority = 3
    elif is_z3:
        priority = 4
    else:
        priority = 5

    # رتبه‌بندی ادیشن برای بازی‌ها: Standard (0) -> Deluxe (1) -> Premium (2) -> Ultimate (3)
    edition_rank = 0
    if not is_plus_product(slug, title):
        edition_str = f"{slug} {title.lower()} {features.get('ادیشن', '').lower()}"
        if "ultimate" in edition_str or "آلتیمیت" in edition_str or "-u-" in slug:
            edition_rank = 3
        elif "premium" in edition_str or "پرمیوم" in edition_str or "-p-" in slug:
            edition_rank = 2
        elif "deluxe" in edition_str or "دلوکس" in edition_str or "-d-" in slug:
            edition_rank = 1

    price = data.get("price") or 0
    return priority, edition_rank, price

def get_final_variant_sort_key(variant: dict) -> tuple:
    """
    مرتب‌سازی نهایی لیست variants بر اساس title و price:
    1. ظرفیت اول
    2. ظرفیت دوم PS4
    3. ظرفیت دوم PS5
    4. ظرفیت‌سوم
    5. سایر موارد
    """
    title = variant.get("title", "")
    title_lower = title.lower()

    is_z1 = "اول" in title
    is_z2 = "دوم" in title
    is_z3 = "سوم" in title
    is_ps4 = "ps4" in title_lower
    is_ps5 = "ps5" in title_lower

    if is_z1:
        priority = 1
    elif is_z2 and is_ps4 and not is_ps5:
        priority = 2
    elif is_z2:
        priority = 3
    elif is_z3:
        priority = 4
    else:
        priority = 5

    edition_rank = 0
    if "ultimate" in title_lower:
        edition_rank = 3
    elif "premium" in title_lower:
        edition_rank = 2
    elif "deluxe" in title_lower:
        edition_rank = 1

    options = variant.get("options", [])
    price = options[0].get("price", 0) if options else 0

    return priority, edition_rank, price


def is_same_grouped_product(json_path: Path, new_data: dict) -> bool:
    """
    مقایسه فایل گروهی جدید با فایل ذخیره شده قبلی (بدون در نظر گرفتن کلیدهای وضعیت ارسال و ویرایش)
    """
    if not json_path.exists():
        return False

    with open(json_path, "r", encoding="utf-8") as f:
        saved_data = json.load(f)

    ignore_keys = ("posted", "message_id", "last_sent")

    saved_copy = {k: v for k, v in saved_data.items() if k not in ignore_keys}
    new_copy = {k: v for k, v in new_data.items() if k not in ignore_keys}

    return saved_copy == new_copy


def group_products_by_capacity(source_dir="./list", target_dir="./grouped_list"):
    source_path = Path(source_dir)
    target_path = Path(target_dir)

    if not source_path.exists():
        print(f"❌ پوشه مبدا ({source_dir}) پیدا نشد.")
        return

    grouped = {}

    # 1. خواندن تمام محصولات موجود در پوشه مبدا
    for folder in source_path.iterdir():
        if not folder.is_dir():
            continue

        json_file = folder / "product.json"
        if not json_file.exists():
            continue

        with open(json_file, "r", encoding="utf-8") as f:
            data = json.load(f)

        slug = folder.name
        base_slug = get_base_slug(slug, data.get("title", ""))

        if base_slug not in grouped:
            grouped[base_slug] = []

        grouped[base_slug].append({
            "slug": slug,
            "folder": folder,
            "data": data
        })

    target_path.mkdir(parents=True, exist_ok=True)

    # 2. ساخت داده‌های تجمیعی و مقایسه با نسخه قبلی
    for base_slug, items in grouped.items():
        group_folder = target_path / base_slug
        out_json = group_folder / "product.json"

        # مرتب‌سازی طبق اولویت
        items.sort(key=get_variant_sort_key)
        first_item = items[0]["data"]
        is_plus = is_plus_product(base_slug, first_item.get("title", ""))

        # تعیین مسیر تصویر خروجی
        local_image_path = None
        src_img_to_copy = None
        for item in items:
            src_img = item["data"].get("local_image")
            if src_img and os.path.exists(src_img):
                ext = Path(src_img).suffix
                dest_img = group_folder / f"image{ext}"
                local_image_path = dest_img.as_posix()
                src_img_to_copy = (src_img, dest_img)
                break

        common_features, variant_features_list, all_exclusive = extract_common_features(items)
        has_multiple_editions = any("ادیشن" in uf for uf in variant_features_list)

        variants = []
        seen_expanded = set()

        for item, unique_features in zip(items, variant_features_list):
            d = item["data"]
            cleaned_options = filter_cash_options(d.get("options", []))

            # بررسی اینکه آیا این محصول چندین آپشن غیر primary (مثل کنسول/ظرفیت) داخل options خودش دارد
            extra_options = [
                op for op in cleaned_options
                if op.get("title") and op.get("title") != "primary"
            ]

            if extra_options:
                account_type = "" if all_exclusive else get_variant_account_type(item)
                for op in extra_options:
                    expanded = expand_option_to_variant(
                        d,
                        item["slug"],
                        op,
                        fallback_account_type=account_type
                    )
                    price_val = expanded["options"][0]["price"] if expanded["options"] else None
                    dedup_key = (expanded["title"], price_val)
                    if dedup_key not in seen_expanded:
                        seen_expanded.add(dedup_key)
                        variants.append(expanded)
            else:
                variant_title = build_variant_title(
                    unique_features,
                    d.get("title", ""),
                    all_exclusive=all_exclusive,
                    slug=item["slug"],
                    has_multiple_editions=has_multiple_editions,
                    is_plus=is_plus
                )

                variants.append({
                    "id": d.get("id"),
                    "slug": item["slug"],
                    "title": variant_title,
                    "url": d.get("url"),
                    "options": cleaned_options
                })

        # مرتب‌سازی نهایی تمام واریانت‌ها (شامل واریانت‌های بازشده از options)
        variants.sort(key=get_final_variant_sort_key)

        merged_data = {
            "base_slug": base_slug,
            "title": clean_main_title(
                first_item.get("title", ""),
                has_multiple_editions=has_multiple_editions,
                is_plus=is_plus
            ),
            "description": first_item.get("description"),
            "image": first_item.get("image"),
            "local_image": local_image_path,
            "features": common_features,
            "variants_count": len(variants),
            "variants": variants,
            "posted": False
        }

        # مقایسه فایل جدید با فایل قبلی (به غیر از متغیرهای وضعیت ارسال)
        if is_same_grouped_product(out_json, merged_data):
            print(f"✅ {base_slug}: No Change")
            continue

        # حفظ message_id و last_sent قبلی در صورت وجود تا پست در کانال ویرایش شود
        if out_json.exists():
            with open(out_json, "r", encoding="utf-8") as f:
                old_data = json.load(f)
            if "message_id" in old_data:
                merged_data["message_id"] = old_data["message_id"]
            if "last_sent" in old_data:
                merged_data["last_sent"] = old_data["last_sent"]

        group_folder.mkdir(parents=True, exist_ok=True)

        if src_img_to_copy:
            shutil.copy2(src_img_to_copy[0], src_img_to_copy[1])

        with open(out_json, "w", encoding="utf-8") as f:
            json.dump(merged_data, f, ensure_ascii=False, indent=4)

        print(f"🔄 {base_slug} -> Updated ({len(variants)} variants) & set posted=False.")

    # 3. حذف پوشه‌هایی که کل ظرفیت‌هایشان در پوشه list ناموجود و پاک شده‌اند
    for existing_folder in target_path.iterdir():
        if existing_folder.is_dir() and existing_folder.name not in grouped:
            shutil.rmtree(existing_folder, ignore_errors=True)
            print(f"🗑️ {existing_folder.name}: Removed (All variants out of stock).")


if __name__ == "__main__":
    group_products_by_capacity()