import json
import os
import re
import random
import asyncio
from datetime import datetime, timezone, timedelta

from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import Message, FSInputFile
from dotenv import load_dotenv

from aiogram import Bot, Dispatcher
import Receive_Products as rec
import grouping_z as gp

rec.receive()
gp.group_products_by_capacity()

load_dotenv()
BOT_TOKEN = os.getenv("BOT_TOKEN_DEMONTEST")
if not BOT_TOKEN:
    raise ValueError("❌ توکن پیدا نشد!")
CHANNEL_ID = "@game_nest_babol"
# CHANNEL_ID = "@GNest_Test"

PROXY = "socks5://127.0.0.1:10808"
session = AiohttpSession(proxy=PROXY)

bot = Bot(
    token=BOT_TOKEN,
    session=session
)

dp = Dispatcher(storage=MemoryStorage())


@dp.message()
async def freetext(message: Message):
    print(message.chat.id)
    print(message.text)


def format_price(amount: int) -> str:
    return f"{amount:,}".replace(",", ".")


def split_variant_title(v_title: str) -> tuple[str, str]:
    """
    جدا کردن بخش اصلی ظرفیت + PS4/PS5 (برای نمایش قبل از قیمت)
    از ادامه عنوان مثل اختصاصی، اشتراکی، (Standard)، (Ultimate) و... (برای نمایش بعد از قیمت)
    """
    text = v_title.strip()

    # استخراج PS4 یا PS5 در صورت وجود در هر جای عنوان و حذف آن از متن باقی‌مانده
    console_match = re.search(r"\b(PS[45])\b", text, flags=re.IGNORECASE)
    console_str = f" {console_match.group(1).upper()}" if console_match else ""
    if console_match:
        text = re.sub(r"\bPS[45]\b", "", text, flags=re.IGNORECASE).strip()
        text = re.sub(r"\s+", " ", text)

    match = re.match(
        r"^(ظرفیت[\s\u200c]*(?:اول|دوم|سوم|۱|۲|۳|1|2|3))\s*(.*)$",
        text,
        flags=re.IGNORECASE
    )
    if match:
        main_part = f"{match.group(1).strip()}{console_str}"
        suffix_part = match.group(2).strip()
        return main_part, suffix_part

    return f"{text}{console_str}".strip(), ""


async def post_products():

    base_dir = "./grouped_list"

    while True:

        products = []

        # =========================
        # دریافت محصولات گروهی
        # =========================

        if os.path.exists(base_dir):
            for base_slug in os.listdir(base_dir):

                product_dir = os.path.join(base_dir, base_slug)
                if not os.path.isdir(product_dir):
                    continue

                product_path = os.path.join(product_dir, "product.json")
                if not os.path.exists(product_path):
                    continue

                try:
                    with open(product_path, "r", encoding="utf-8") as f:
                        product = json.load(f)

                    if not product.get("posted", False):
                        products.append({
                            "data": product,
                            "path": product_path
                        })

                except Exception as e:
                    print("Error reading:", product_path, e)

        # =========================
        # انتخاب محصول
        # =========================

        product_item = random.choice(products) if products else None

        if not product_item:
            print("All Products Posted.")
            await asyncio.sleep(10)
            break

        product = product_item["data"]
        product_path = product_item["path"]

        title = str(product.get("title", "")).strip()

        # =========================
        # ساخت بخش ابتدایی Caption
        # =========================

        caption = (
            "#اکانت_قانونی #اقساط\n"
            f"<b>{title}</b>\n\n"
        )

        if product.get("description"):
            caption += f"⚠️ {product['description']}\n\n"

        # =========================
        # ویژگی‌های مشترک (مثل ریجن، کنسول و...)
        # =========================

        if product.get("features"):
            for key, value in product["features"].items():
                if "سطح" in key:
                    continue

                if not value:
                    if key == "اختصاصی":
                        caption += f"<b>{key}</b>\n"
                    else:
                        caption += f"{key}\n"
                elif key == "ریجن":
                    caption += f"{key} {value}\n"
                else:
                    caption += f"{key}: {value}\n"
            caption += "\n\n"

        # =========================
        # لیست ظرفیت‌ها (Variants)
        # =========================

        z3_spaced = False

        for variant in product.get("variants", []):
            v_title = variant.get("title", "")

            # ایجاد یک فاصله فقط قبل از اولین ظرفیت سوم
            if ("ظرفیت سوم" in v_title or "ظرفیت\u200cسوم" in v_title or "ظرفیتسوم" in v_title) and not z3_spaced:
                caption += "\n"
                z3_spaced = True

            # جدا کردن ظرفیت اصلی از توضیحات تکمیلی (اختصاصی، اشتراکی، ادیشن و...)
            main_cap, suffix_info = split_variant_title(v_title)

            if suffix_info:
                suffix_info = (
                    suffix_info
                    .replace("اختصاصی", "<b>اختصاصی</b>")
                    .replace("اشتراکی", "<b>اشتراکی</b>")
                )

            v_url = variant.get("url", "")
            options = variant.get("options", [])

            extra_options = [op for op in options if op.get("title") and op.get("title") != "primary"]

            if extra_options:
                for op in extra_options:
                    op_price = format_price(op["price"])
                    after_price = f" {suffix_info} ({op['title']})" if suffix_info else f" ({op['title']})"
                    line_text = f"{main_cap} \u200F⏪\u200F <b>{op_price}</b>\u200F{after_price}"
                    if v_url:
                        caption += f'\u200F▪️ <a href="{v_url}">{line_text}</a>\n'
                    else:
                        caption += f"\u200F▪️ {line_text}\n"
            else:
                raw_price = variant.get("price")
                if raw_price is None and options:
                    raw_price = options[0].get("price")

                if raw_price is not None:
                    formatted_p = format_price(raw_price)
                    after_price = f" {suffix_info}" if suffix_info else ""
                    line_text = f"{main_cap} \u200F⏪\u200F <b>{formatted_p}</b>\u200F{after_price}"
                else:
                    line_text = f"{main_cap} {suffix_info}".strip()

                if v_url:
                    caption += f'\u200F▪️ <a href="{v_url}">{line_text}</a>\n'
                else:
                    caption += f"\u200F▪️ {line_text}\n"

        caption += "\n\n"

        # =========================
        # بخش پایانی Caption (قوانین و پشتیبانی)
        # =========================

        caption += (
            "⇠ برای خرید از <b>سایت</b> ظرفیت مورد نظر را لمس کنید.\n"
            'قبل از خرید <a href="https://game-nest.ir/rules"><b>قوانین</b></a> را مشاهده کنید.\n\n'
            "👨‍💻 پشتیبانی و خرید:\n"
            "@Admin_Game_Nest\n"
        )

        # =========================
        # بررسی شرایط ویرایش پیام قبلی (کمتر از ۷ روز)
        # =========================

        now = datetime.now(timezone.utc)
        last_sent = product.get("last_sent")
        message_id = product.get("message_id")
        update_previous = False

        if last_sent and message_id:
            try:
                last_sent_time = datetime.fromisoformat(last_sent)
                if now - last_sent_time < timedelta(days=7):
                    update_previous = True
            except ValueError:
                update_previous = False

        try:
            if update_previous:
                # =========================
                # ویرایش کپشن پست قبلی
                # =========================
                try:
                    await bot.edit_message_caption(
                        chat_id=CHANNEL_ID,
                        message_id=message_id,
                        caption=caption,
                        parse_mode="HTML"
                    )
                    print("Updated:", product["title"])

                except Exception as edit_err:
                    if "message is not modified" in str(edit_err).lower():
                        print("No Caption Change (Ignored):", product["title"])
                    else:
                        # اگر پیام قبلی در کانال پاک شده بود، پیام جدید بفرستد
                        print("Edit failed, sending new message:", product["title"], edit_err)
                        update_previous = False

            if not update_previous:
                # =========================
                # ارسال پست جدید
                # =========================
                local_image = product.get("local_image")

                if local_image and os.path.exists(local_image):
                    photo = FSInputFile(local_image)
                else:
                    photo = product.get("image")

                msg = await bot.send_photo(
                    chat_id=CHANNEL_ID,
                    photo=photo,
                    caption=caption,
                    parse_mode="HTML"
                )

                product["message_id"] = msg.message_id
                product["last_sent"] = now.isoformat()
                print("Posted:", product["title"])

            # =========================
            # ثبت وضعیت در JSON
            # =========================
            product["posted"] = True

            with open(product_path, "w", encoding="utf-8") as f:
                json.dump(product, f, ensure_ascii=False, indent=4)

        except Exception as e:
            print("Error:", product["title"], e)

        await asyncio.sleep(1)


async def main():
    try:
        await post_products()
    finally:
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())