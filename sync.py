import os
import re
import json
import requests
from bs4 import BeautifulSoup
from datetime import datetime, timedelta
from icalendar import Calendar, Event

ORGANIZER_URL = "https://eventbrite.ca"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Accept-Language": "en-CA,en;q=0.9",
}

response = requests.get(ORGANIZER_URL, headers=HEADERS, timeout=20)
response.raise_for_status()
html = response.text
soup = BeautifulSoup(html, "html.parser")

cal = Calendar()
cal.add("prodid", "-//SFU Continuing Studies//Eventbrite Sync//EN")
cal.add("version", "2.0")
cal.add("x-wr-calname", "SFU Continuing Studies Events")
cal.add("x-wr-timezone", "America/Vancouver")

event_urls = set()

# 1. Grab every unique event link on the organizer page
for a in soup.find_all("a", href=True):
    href = a["href"].split("?")[0]
    if "/e/" in href:
        if href.startswith("/"):
            href = "https://eventbrite.ca" + href
        event_urls.add(href)

print(f"Found {len(event_urls)} event links on organizer page.")

# 2. Visit each event page to pull exact JSON-LD details (title, start/end, location, description)
for event_url in sorted(event_urls):
    try:
        ev_resp = requests.get(event_url, headers=HEADERS, timeout=15)
        ev_resp.raise_for_status()
        ev_soup = BeautifulSoup(ev_resp.text, "html.parser")
    except Exception as e:
        print(f"Skipping {event_url}: {e}")
        continue

    for script in ev_soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(script.string)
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
                start_dt = datetime.fromisoformat(item["startDate"])
                event.add("dtstart", start_dt)
                if item.get("endDate"):
                    event.add("dtend", datetime.fromisoformat(item["endDate"]))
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

os.makedirs("public", exist_ok=True)
with open("public/sfu-events.ics", "wb") as f:
    f.write(cal.to_ical())

print("Finished generating public/sfu-events.ics")
