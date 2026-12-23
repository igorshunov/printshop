"""Проверка расчёта в Chromium на отдельной временной базе."""

import argparse
import tempfile
from pathlib import Path
from threading import Thread

from playwright.sync_api import sync_playwright
from werkzeug.serving import make_server

from app import create_app


def verify(screenshots=None, channel=None):
    with tempfile.TemporaryDirectory() as work, sync_playwright() as pw:
        server = make_server("127.0.0.1", 0, create_app(Path(work) / "probe.db"))
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with pw.chromium.launch(channel=channel) as browser:
                page = browser.new_page(
                    viewport={"width": 1180, "height": 820}, locale="ru-RU"
                )
                base = f"http://127.0.0.1:{server.server_port}"
                page.goto(base)
                form = page.locator(".add-form").first
                form.locator("[name=quantity]").fill("25")
                assert "320,00" in form.locator("[data-preview]").inner_text()
                form.locator("button").click()
                assert "320,00" in page.locator(".total").inner_text()
                if screenshots:
                    screenshots.mkdir(parents=True, exist_ok=True)
                    page.screenshot(path=screenshots / "расчет.png")
                page.locator('form[action="/orders"] button').click()
                accepted = page.url
                assert accepted.endswith("/orders/1")
                assert "320,00" in page.locator(".order-total").inner_text()
                page.get_by_role("link", name="Тарифы", exact=True).click()
                tariff = page.locator('form[action="/tariffs/1"]')
                tariff.locator("[name=unit]").fill("10,00")
                tariff.get_by_role("button").click()
                page.goto(accepted)
                assert "320,00" in page.locator(".order-total").inner_text()
                if screenshots:
                    page.screenshot(path=screenshots / "квитанция.png")
                page.goto(base)
                form.locator("[name=quantity]").fill("25")
                form.locator("button").click()
                assert "370,00" in page.locator(".total").inner_text()
                form.locator("[name=quantity]").fill("5")
                assert "420,00" in form.locator("[data-preview]").inner_text()
                page.locator(".remove").click()
                assert not page.locator(".cart-line").count()
                page.set_viewport_size({"width": 375, "height": 812})
                for url in (base, accepted, base + "/tariffs"):
                    page.goto(url)
                    assert page.evaluate(
                        "document.documentElement.scrollWidth <= innerWidth"
                    )
                print(
                    "Заказ № 1: 320,00 ₽. После смены тарифа: в квитанции 320,00 ₽, новый расчёт 370,00 ₽."
                )
                print(
                    "Добавление к позиции: 420,00 ₽. Удаление и три мобильные страницы проверены."
                )
        finally:
            server.shutdown()
            thread.join()
            server.server_close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--screenshots", type=Path)
    parser.add_argument(
        "--channel",
        default=None,
        help="по умолчанию — безоконный chrome-headless-shell из Playwright (окно на экране не появляется); "
        "chromium — полный Chromium из Playwright (для контейнера на Linux)",
    )
    args = parser.parse_args()
    verify(args.screenshots, args.channel)
