import argparse
import csv
import re
import time
from playwright.sync_api import sync_playwright


def auto_scroll(page, link_selector, settle_rounds=4, pause_ms=1500):
    """Scroll until no new card tiles load for `settle_rounds` passes in a row."""
    count_js = f"() => document.querySelectorAll({link_selector!r}).length"
    last, stable = -1, 0
    while stable < settle_rounds:
        page.mouse.wheel(0, 20000)
        page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
        page.wait_for_timeout(pause_ms)
        n = page.evaluate(count_js)
        stable = stable + 1 if n == last else 0
        last = n
    print(f"🔽 Finished scrolling: {last} card tiles loaded.")


def scrape_portfolio(game="pokemon", url="https://rarecandy.com/", headless=False,
                     session_dir="./playwright_session", auto=False,
                     csv_filename="tcgplayer_import_with_prices.csv"):
    with sync_playwright() as p:
        browser_context = p.chromium.launch_persistent_context(
            user_data_dir=session_dir,
            headless=headless
        )

        page = browser_context.new_page()
        page.goto(url, wait_until="networkidle", timeout=60000)

        if auto:
            auto_scroll(page, "div.grid > div a[href*='/sets/']")
        else:
            input("Did you login and load full page? (Press Enter when ready): ")

        print("📊 Extracting all card data and prices from the fully loaded page...")

        scraped_items = page.evaluate("""(game) => {
            const tiles = document.querySelectorAll("div.grid > div");
            const items = [];

            tiles.forEach(tile => {
                const link = tile.querySelector(`a[href*='/${game}/sets/']`);
                if (!link) return;
                
                const href = link.getAttribute('href');
                
                const img = tile.querySelector('img');
                let altText = img ? (img.getAttribute('alt') || '') : '';
                // No alt text yet (image still loading): use the tile's own
                // text, whose first line is the card name, plus its "#number" line.
                if (!altText.trim()) {
                    const lines = tile.innerText.split('\\n').map(s => s.trim()).filter(Boolean);
                    const num = lines.find(l => l.startsWith('#'));
                    altText = lines.length ? lines[0] + (num ? ' ' + num : '') : '';
                }
                
                // Extract price
                let price = 0.0;
                try {
                    const priceSpan = tile.querySelector('span[class*="text-lime"]');
                    if (priceSpan) {
                        const priceText = priceSpan.innerText.replace('$', '').trim();
                        const parsedPrice = parseFloat(priceText);
                        if (!isNaN(parsedPrice)) {
                            price = parsedPrice;
                        }
                    }
                } catch (e) {}

                // Extract quantity
                let qty = 1;
                try {
                    const stackIcon = tile.querySelector('svg[data-icon="cards-blank"]') || tile.querySelector('svg.fa-cards-blank');
                    if (stackIcon && stackIcon.nextElementSibling) {
                        const parsed = parseInt(stackIcon.nextElementSibling.innerText.trim(), 10);
                        if (!isNaN(parsed) && parsed > 0 && parsed < 1000) {
                            qty = parsed;
                        }
                    }
                } catch (e) {}
                
                items.push({
                    href: href,
                    alt: altText,
                    quantity: qty,
                    price: price
                });
            });
            return items;
        }""", game)

        unique_cards = {}
        for item in scraped_items:
            href = item["href"]
            qty = item["quantity"]
            # Rare Candy alt text can read "Sol Ring #263 – Commander 2021 Magic: The Gathering card"
            # or "Bronzor #061/081 – Abyss Eye Pokémon card (Japanese)"; keep the card name and
            # number, plus a trailing language tag if there is one.
            alt_text = (item["alt"] or "").strip()
            suffix = re.match(r"^(.*?)\s+[–-]\s+.*\bcard\b\s*(\(.*\))?$", alt_text)
            if suffix:
                alt_text = suffix.group(1) + (" " + suffix.group(2) if suffix.group(2) else "")
            price = item["price"]

            if href:
                if href in unique_cards:
                    if qty > unique_cards[href]["Quantity"]:
                        unique_cards[href]["Quantity"] = qty
                    if price > unique_cards[href]["Price"]:
                        unique_cards[href]["Price"] = price
                    if alt_text and not unique_cards[href]["Product Name"]:
                        unique_cards[href]["Product Name"] = alt_text
                else:
                    href_parts = href.split("/")
                    set_slug = href_parts[3] if len(href_parts) > 3 else "Unknown Set"
                    set_name = set_slug.replace("-", " ").title()

                    unique_cards[href] = {
                        "Quantity": qty,
                        "Product Name": alt_text,
                        "Set Name": set_name,
                        "Condition": "Near Mint",
                        "Price": price
                    }

        # Calculate total portfolio value
        total_portfolio_value = sum(card["Quantity"] * card["Price"] for card in unique_cards.values())

        print(f"📊 Extracted {len(unique_cards)} unique card types.")
        print(f"💰 Total Estimated Portfolio Value: ${total_portfolio_value:,.2f}")
        print("Writing to CSV...")

        csv_columns = ["Quantity", "Product Name", "Set Name", "Condition", "Price"]
        
        with open(csv_filename, mode="w", newline="", encoding="utf-8") as csv_file:
            writer = csv.DictWriter(csv_file, fieldnames=csv_columns)
            writer.writeheader()
            for card_data in unique_cards.values():
                writer.writerow(card_data)

        print(f"✅ Success! Data successfully exported to {csv_filename}")
        browser_context.close()

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Export a Rare Candy portfolio to CSV.")
    parser.add_argument("--game", default="pokemon",
                        help="URL segment of the game to export: pokemon, magicthegathering, lorcana, ...")
    parser.add_argument("--url", default="https://rarecandy.com/",
                        help="Page to open, e.g. https://rarecandy.com/profile/<username>?tab=portfolio")
    parser.add_argument("--headless", action="store_true", help="Run the browser without a window.")
    parser.add_argument("--auto", action="store_true",
                        help="Scroll the page automatically instead of waiting for Enter (needs a logged-in session).")
    parser.add_argument("--session-dir", default="./playwright_session")
    parser.add_argument("--out", default="tcgplayer_import_with_prices.csv")
    args = parser.parse_args()
    scrape_portfolio(game=args.game, url=args.url, headless=args.headless,
                     session_dir=args.session_dir, auto=args.auto, csv_filename=args.out)