import json
import os
import random
import asyncio


async def post_products():

    base_dir = "./list"

    while True:

        products = []

        # =========================
        # دریافت محصولات
        # =========================

        for product_id in os.listdir(base_dir):

            product_dir = os.path.join(
                base_dir,
                product_id
            )

            if not os.path.isdir(product_dir):
                continue

            product_path = os.path.join(
                product_dir,
                "product.json"
            )

            if not os.path.exists(product_path):
                continue

            try:

                with open(
                        product_path,
                        "r",
                        encoding="utf-8"
                ) as f:

                    product = json.load(f)

                if not product.get("posted", False):

                    products.append({
                        "data": product,
                        "path": product_path
                    })

            except Exception as e:

                print(
                    "Error reading:",
                    product_path,
                    e
                )


        # =========================
        # انتخاب محصول
        # =========================

        product_item = (
            random.choice(products)
            if products
            else None
        )


        if not product_item:

            print("All Products Posted.")

            await asyncio.sleep(10)

            exit(-1)


        product = product_item["data"]

        product_path = product_item["path"]

        try:

            # =========================
            # ثبت ارسال
            # =========================

            product["posted"] = True


            with open(
                    product_path,
                    "w",
                    encoding="utf-8"
            ) as f:

                json.dump(
                    product,
                    f,
                    ensure_ascii=False,
                    indent=4
                )


            print(
                "Change Posted:",
                product["title"]
            )


        except Exception as e:

            print(
                "Error:",
                product["title"],
                e
            )

        await asyncio.sleep(1)

asyncio.run(post_products())
