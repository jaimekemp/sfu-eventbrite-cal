import json
import os
import time
from datetime import datetime, timedelta, timezone
from icalendar import Calendar, Event
from playwright.sync_api import sync_playwright

ORGANIZER_URL = "https://www.eventbrite.ca/o/sfu-continuing-studies-114281492581"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
)

cal = Calendar()
cal.add("prodid", "-//SFU Continuing Studies//Eventbrite Sync//EN")
cal.add("version", "2.0")
cal.add("x-wr-calname", "SFU Continuing Studies Events")
cal.add("x-wr-timezone", "America/Vancouver")

saved_count = 0
skipped_urls = []
skipped_blocks = []

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    page = browser.new_page(user_agent=USER_AGENT)

    print(f"Loading organizer page: {ORGANIZER_URL}")
    page.goto(ORGANIZER_URL, wait_until="domcontentloaded", timeout=30000)
    page.wait_for_timeout(4000)
    page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
    page.wait_for_timeout(2000)

    event_urls = sorted(
        set(
            href.split("?")[0]
            for href in page.eval_on_selector_all(
                "a[href*='/e/']", "els => els.map(e => e.href)"
            )
            if href
        )
    )
    print(f"Found {len(event_urls)} event URLs")

    for idx, event_url in enumerate(event_urls, start=1):
        try:
            page.goto(event_url, wait_until="domcontentloaded", timeout=25000)
            page.wait_for_timeout(2000)
            scripts = page.eval_on_selector_all(
                "script[type='application/ld+json']",
                "els => els.map(e => e.textContent)",
            )
        except Exception as e:
            reason = str(e).splitlines()[0] if str(e) else "Unknown error"
            print(f"[SKIPPED URL {idx}/{len(event_urls)}] {event_url} -> {reason}")
            skipped_urls.append((event_url, reason))
            continue

        added_for_url = 0

        for raw_json in scripts:
            try:
                data = json.loads(raw_json)
            except (TypeError, json.JSONDecodeError) as e:
                skipped_blocks.append((event_url, f"Invalid JSON-LD: {e}"))
                continue

            items = data if isinstance(data, list) else [data]
            for item in items:
                if not isinstance(item, dict):
                    continue

                # Some JSON-LD blocks wrap objects inside @graph
                candidates = item["@graph"] if isinstance(item.get("@graph"), list) else [item]

                for entry in candidates:
                    if not isinstance(entry, dict):
                        continue

                    start_raw = entry.get("startDate")
                    name = entry.get("name")
                    if not start_raw or not name:
                        continue

                    try:
                        start_dt = datetime.fromisoformat(start_raw).astimezone(timezone.utc)
                        if entry.get("endDate"):
                            end_dt = datetime.fromisoformat(entry["endDate"]).astimezone(timezone.utc)
                        else:
                            end_dt = start_dt + timedelta(hours=1)
                    except ValueError as e:
                        msg = f"Bad date format '{start_raw}' for '{name}': {e}"
                        print(f"[SKIPPED EVENT] {event_url} -> {msg}")
                        skipped_blocks.append((event_url, msg))
                        continue

                    event = Event()
                    event_id = event_url.rstrip("/").split("-")[-1]
                    event.add("uid", f"{event_id}-{saved_count + 1}@sfu-eventbrite.ca")
                    event.add("summary", str(name).strip())

                    description = str(entry.get("description") or "").strip()
                    event.add(
                        "description",
                        f"{description}\n\nRegister on Eventbrite: {event_url}".strip(),
                    )
                    event.add("url", event_url)
                    event.add("dtstart", start_dt)
                    event.add("dtend", end_dt)

                    location = entry.get("location", {})
                    if isinstance(location, dict):
                        if location.get("@type") == "VirtualLocation":
                            event.add("location", "Online")
                        else:
                            venue_name = location.get("name", "")
                            address = location.get("address", {})
                            street = (
                                address.get("streetAddress", "")
                                if isinstance(address, dict)
                                else ""
                            )
                            locality = (
                                address.get("addressLocality", "")
                                if isinstance(address, dict)
                                else ""
                            )
                            full_loc = ", ".join(filter(None, [venue_name, street, locality]))
                            if full_loc:
                                event.add("location", full_loc)

                    cal.add_component(event)
                    saved_count += 1
                    added_for_url += 1

        if added_for_url == 0:
            msg = "No valid event name/startDate found in page data"
            print(f"[NO EVENT ADDED] {event_url} -> {msg}")
            skipped_blocks.append((event_url, msg))

        # Brief pause between pages to reduce throttling
        time.sleep(0.5)

    browser.close()

os.makedirs("public", exist_ok=True)
output_path = "public/sfu-events.ics"
with open(output_path, "wb") as f:
    f.write(cal.to_ical())

print("=== SYNC SUMMARY ===")
print(f"Event URLs found: {len(event_urls)}")
print(f"Events saved to ICS: {saved_count}")
print(f"URLs skipped due to errors: {len(skipped_urls)}")
print(f"URLs/blocks with missing or skipped event data: {len(skipped_blocks)}")
print(f"Saved file: {output_path}")
