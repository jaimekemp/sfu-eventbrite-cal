import os
import json
from datetime import datetime, timedelta, timezone
from icalendar import Calendar, Event
from playwright.sync_api import sync_playwright

ORGANIZER_URL = "https://www.eventbrite.ca/o/sfu-continuing-studies-114281492581"
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"

cal = Calendar()
cal.add("prodid", "-//SFU Continuing Studies//Eventbrite Sync//EN")
cal.add("version", "2.0")
cal.add("x-wr-calname", "SFU Continuing Studies Events")
cal.add("x-wr-timezone", "America/Vancouver")

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    page = browser.new_page(user_agent=USER_AGENT)
    page.goto(ORGANIZER_URL, wait_until="domcontentloaded", timeout=30000)
    page.wait_for_timeout(4000)
    page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
    page.wait_for_timeout(2000)

    event_urls = sorted(set(
        href.split("?")[0]
        for href in page.eval_on_selector_all("a[href*='/e/']", "els => els.map(e => e.href)")
    ))
    print(f"Found {len(event_urls)} event URLs")

    for event_url in event_urls:
        try:
            page.goto(event_url, wait_until="domcontentloaded", timeout=20000)
            page.wait_for_timeout(1500)
            scripts = page.eval_on_selector_all(
                "script[type='application/ld+json']",
                "els => els.map(e => e.textContent)"
            )
        except Exception as e:
            print(f"Skipped {event_url}: {e}")
            continue

        for raw_json in scripts:
            try:
                data = json.loads(raw_json)
            except (TypeError, json.JSONDecodeError):
                continue

            items = data if isinstance(data, list) else [data]
            for item in items:
                if item.get("@type") != "Event":
                    continue

                event = Event()
                event_id = event_url.split("-")[-1]
                event.add("uid", f"{event_id}@sfu-eventbrite.ca")
                event.add("summary", item.get("name", "SFU Continuing Studies Event"))

                description = item.get("description", "").strip()
                event.add("description", f"{description}\n\nRegister on Eventbrite: {event_url}")
                event.add("url", event_url)

                if item.get("startDate"):
                    start_dt = datetime.fromisoformat(item["startDate"]).astimezone(timezone.utc)
                    event.add("dtstart", start_dt)
                    if item.get("endDate"):
                        end_dt = datetime.fromisoformat(item["endDate"]).astimezone(timezone.utc)
                        event.add("dtend", end_dt)
                    else:
                        event.add("dtend", start_dt + timedelta(hours=1))

                location = item.get("location", {})
                if isinstance(location, dict):
                    if location.get("@type") == "VirtualLocation":
                        event.add("location", "Online")
                    else:
                        venue_name = location.get("name", "")
                        address = location.get("address", {})
                        street = address.get("streetAddress", "") if isinstance(address, dict) else ""
                        locality = address.get("addressLocality", "") if isinstance(address, dict) else ""
                        full_loc = ", ".join(filter(None, [venue_name, street, locality]))
                        if full_loc:
                            event.add("location", full_loc)

                cal.add_component(event)
                break

    browser.close()

os.makedirs("public", exist_ok=True)
with open("public/sfu-events.ics", "wb") as f:
    f.write(cal.to_ical())

# end of script
