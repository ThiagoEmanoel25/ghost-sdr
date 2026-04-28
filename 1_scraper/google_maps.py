import asyncio
import csv
import os
from urllib.parse import quote_plus

from dotenv import load_dotenv
from playwright.async_api import async_playwright

load_dotenv()

QUERY = "clínica de estética Salvador"
MAX_RESULTS = 50
OUTPUT_FILE = "data/leads_raw.csv"


async def scrape_google_maps(query: str, max_results: int) -> list[dict]:
    results: list[dict] = []
    seen_hrefs: set[str] = set()

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        try:
            page = await browser.new_page()
            url = f"https://www.google.com/maps/search/{quote_plus(query)}"
            await page.goto(url, wait_until="domcontentloaded")
            await asyncio.sleep(3)

            listings_selector = 'a[href*="/maps/place/"]'
            scraped = 0

            while scraped < max_results:
                listings = await page.query_selector_all(listings_selector)

                for listing in listings:
                    if scraped >= max_results:
                        break

                    try:
                        href = (await listing.get_attribute("href")) or ""
                        if not href or href in seen_hrefs:
                            continue
                        seen_hrefs.add(href)

                        await listing.click()
                        await asyncio.sleep(2)

                        name = await get_text(page, "h1.DUwDvf")
                        address = await get_text(page, 'button[data-item-id="address"]')
                        phone = await get_text(page, 'button[data-item-id^="phone"]')
                        website = await get_attr(
                            page, 'a[data-item-id="authority"]', "href"
                        )
                        rating = await get_text(
                            page, 'div.F7nice span[aria-hidden="true"]'
                        )
                        reviews = await get_text(
                            page, 'button[jsaction*="reviewChart"] span'
                        )

                        if name:
                            results.append(
                                {
                                    "nome": name,
                                    "endereco": address,
                                    "telefone": phone,
                                    "site": website,
                                    "avaliacao": rating,
                                    "num_reviews": reviews,
                                    "pitch": "",
                                    "status": "novo",
                                    "observacoes": "",
                                }
                            )
                            scraped += 1
                            print(f"[{scraped}] {name}")

                    except Exception as e:
                        print(f"Erro ao processar listing: {e}")
                        continue

                await page.evaluate(
                    """() => {
                        const feed = document.querySelector('div[role="feed"]');
                        if (feed) feed.scrollBy(0, 3000);
                    }"""
                )
                await asyncio.sleep(2)

                end_marker = await page.query_selector("span.HlvSq")
                if end_marker:
                    print("Fim dos resultados do Maps.")
                    break
        finally:
            await browser.close()

    return results


async def get_text(page, selector: str) -> str:
    try:
        el = await page.query_selector(selector)
        if el:
            return (await el.inner_text()).strip()
    except Exception:
        pass
    return ""


async def get_attr(page, selector: str, attr: str) -> str:
    try:
        el = await page.query_selector(selector)
        if el:
            return await el.get_attribute(attr) or ""
    except Exception:
        pass
    return ""


def save_to_csv(data: list[dict], filepath: str) -> None:
    directory = os.path.dirname(filepath)
    if directory:
        os.makedirs(directory, exist_ok=True)
    if not data:
        print("Nenhum dado para salvar.")
        return

    with open(filepath, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(data[0].keys()))
        writer.writeheader()
        writer.writerows(data)

    print(f"\n✓ {len(data)} leads salvos em {filepath}")


if __name__ == "__main__":
    leads = asyncio.run(scrape_google_maps(QUERY, MAX_RESULTS))
    save_to_csv(leads, OUTPUT_FILE)
