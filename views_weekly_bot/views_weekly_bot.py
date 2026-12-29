# -*- coding: utf-8 -*-

import os
import sys
import time
import requests
from bs4 import BeautifulSoup
from collections import Counter
from datetime import date, timedelta, datetime
from dotenv import load_dotenv
from io import BytesIO
from PIL import Image
from zoneinfo import ZoneInfo

load_dotenv()
BLUESKY_HANDLE = os.getenv("BLUESKY_HANDLE")
BLUESKY_PASSWORD = os.getenv("BLUESKY_PASSWORD")
USER_AGENT = {"User-Agent": "Bot: Bluesky@bestofwikipedia.bsky.social"}
WIKIPEDIA_DID = "did:plc:plla3i7zproko3ekdnkoykhe"
SLEEP_SECONDS = 5

def bsky_login_session(handle, password):
    resp = requests.post(
        "https://bsky.social/xrpc/com.atproto.server.createSession",
        json={"identifier": handle, "password": password},
        timeout=30)
    resp.raise_for_status()
    data = resp.json()
    return data["did"], data["accessJwt"]

def previous_week():
    today = datetime.now(ZoneInfo("Europe/Zurich")).date()
    last_monday = today - timedelta(days=today.weekday() + 7)
    week_days = [last_monday + timedelta(days=day_offset) for day_offset in range(7)]
    return [
        (
            week_day.strftime('%-e %B %Y'),
            week_day.strftime('%Y'),
            week_day.strftime('%m'),
            week_day.strftime('%d'),
        )
        for week_day in week_days
    ]

def get_wikipedia_data(date_data, nr):
    list_top_views = []
    list_top_titles = []
    list_most_viewed_urls = []
    language = "en"
    list_of_filtered_pages_aprox = [
        "Wikipedia:",
        "File:",
        "Help:",
        "Portal:",
        "Special:",
        "Category:",
        "Deaths_in"
        ]
    list_of_filtered_pages_exact = {
        "main_page", "pornhub", "onlyfans", "youtube", "youporn", "xvideos",
        "xnxx", ".xxx", "xhamster", "beeg", "dog_sex", "rule_34",
        "sexual_intercourse", "sex_worker", "nhentai", "pornography",
        "mia_khalifa", "sex", "human_penis", "69_(sex_position)",
        "erotic_photography",
        }
    date_specific_data = {}
    for datequestion in date_data:
        year, month, day = datequestion[1:4]
        req_url = "https://wikimedia.org/api/rest_v1/metrics/pageviews/top/{}.wikipedia.org/all-access/{}/{}/{}".format(language, year, month, day)
        try:
            resp = requests.get(req_url, headers=USER_AGENT, timeout=30)
            resp.raise_for_status()
            date_specific_data[f"{year}-{month}-{day}"] = resp.json()['items'][0]['articles']
        except requests.exceptions.RequestException as e:
            print(f"Request failed for {year}-{month}-{day}: {e}")
        except (KeyError, IndexError, ValueError) as e:
            print(f"Unexpected response for {year}-{month}-{day}: {e!r}")
        time.sleep(SLEEP_SECONDS)
    if len(date_specific_data) < len(date_data):
        print(f"Only {len(date_specific_data)} of {len(date_data)} days downloaded, not posting a partial week.")
        sys.exit(1)

    totals = Counter()
    for articles in date_specific_data.values():
        for entry in articles:
            totals[entry["article"]] += entry["views"]
    view_totals = totals.most_common(50)

    for article, views in view_totals:
        if article.startswith(tuple(list_of_filtered_pages_aprox)):
            continue
        if article.lower() in list_of_filtered_pages_exact:
            continue
        list_top_views.append(views)
        list_most_viewed_urls.append("https://{}.wikipedia.org/wiki/{}".format(language, article))
        list_top_titles.append(article.replace("_", " "))
        if len(list_top_titles) == nr:
            break
    return list_top_views, list_most_viewed_urls, list_top_titles

def text_of_message(date_data, nr, wikipedia_data):
    date = date_data[0][0]
    list_top_views, list_most_viewed_urls, list_top_titles = wikipedia_data
    character_limit = 300

    def build(suffix):
        text = f"Weekly recap!\n\nTop {nr} @wikipedia.org reads for the week of {date}:\n"
        spans = []
        for i in range(nr):
            text += f"\n{i + 1}. "
            start = len(text.encode("UTF-8"))
            text += list_top_titles[i]
            spans.append({
                "start": start,
                "end": len(text.encode("UTF-8")),
                "url": list_most_viewed_urls[i],
                })
            views = f"{list_top_views[i]:,}".replace(",", ".")
            text += f": {views}{suffix}"
        return text, spans

    print_message, link_spans = build(" hits")
    if len(print_message) > character_limit:
        print_message, link_spans = build("")
        if len(print_message) > character_limit:
            raise ValueError("Message still exceeds 300 characters after trimming")
    return print_message, link_spans

def parse_facets(text, link_spans):
    facets = []
    mention = b"@wikipedia.org"
    start = text.encode("UTF-8").find(mention)
    if start != -1:
        facets.append({
            "index": {"byteStart": start, "byteEnd": start + len(mention)},
            "features": [{"$type": "app.bsky.richtext.facet#mention", "did": WIKIPEDIA_DID}],
            })
    for url in link_spans:
        facets.append({
            "index": {"byteStart": url["start"], "byteEnd": url["end"]},
            "features": [{"$type": "app.bsky.richtext.facet#link", "uri": url["url"]}],
            })
    return facets

def fetch_embed_url_card(session, url):
    accessJwt = session[1]
    resp = requests.get(url, headers = USER_AGENT, timeout=30)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "html.parser")
    title_tag = soup.find("meta", property="og:title")
    description_tag = soup.find("meta", property="og:description")
    image_tag = soup.find("meta", property="og:image")
    card = {
        "uri": url,
        "title": "",
        "description": ""
    }
    if title_tag:
        card["title"] = title_tag["content"]
    if description_tag:
        card["description"] = description_tag["content"]
    if image_tag:
        img_url = image_tag["content"]
        if "://" not in img_url:
            img_url = url + img_url
        resp = requests.get(img_url, headers = USER_AGENT, timeout=30)
        resp.raise_for_status()
        image = Image.open(BytesIO(resp.content))
        if image.mode != "RGB":
            image = image.convert("RGB")
        image.thumbnail((2000, 2000))
        for quality in range(90, 0, -5):
            buffer = BytesIO()
            image.save(buffer, format="JPEG", optimize=True, quality=quality)
            if buffer.tell() < 1_000_000:
                break
        blob_resp = requests.post(
            "https://bsky.social/xrpc/com.atproto.repo.uploadBlob",
            headers = {
                "Content-Type": "image/jpeg",
                "Authorization": "Bearer " + accessJwt,
            },
            data = buffer.getvalue(),
            timeout=30,
        )
        blob_resp.raise_for_status()
        card["thumb"] = blob_resp.json()["blob"]
    return {
        "$type": "app.bsky.embed.external",
        "external": card,
        }

def create_post(text, session, facets, embed_card):
    did, accessJWT = session
    try:
        resp = requests.post(
        "https://bsky.social/xrpc/com.atproto.repo.createRecord",
        headers={"Authorization": "Bearer " + accessJWT},
        json = {
            "repo": did,
            "collection": "app.bsky.feed.post",
            "record": {
                "$type": "app.bsky.feed.post",
                "text": text,
                "createdAt": datetime.now(ZoneInfo("Europe/Zurich")).isoformat(),
                "langs": ["en-US"],
                "facets": facets,
                "embed": embed_card
                }
              },
        timeout=30
        )
        resp.raise_for_status()
    except requests.exceptions.HTTPError as error:
        print("Status code: ", error.response.status_code)
        print("Response headers: ", error.response.headers)
        print("Response body: ", error.response.text)
        sys.exit(1)
    except requests.exceptions.RequestException as error:
        print("Request failed: ", error)
        sys.exit(1)

def workflow(nr):
    date_data = date_data = previous_week()
    wikipedia_data = get_wikipedia_data(date_data, nr)
    text, link_spans = text_of_message(date_data, nr, wikipedia_data)
    session = bsky_login_session(BLUESKY_HANDLE, BLUESKY_PASSWORD)
    embed_card = fetch_embed_url_card(session, wikipedia_data[1][0])
    facets = parse_facets(text, link_spans)
    create_post(text, session, facets, embed_card)

def main():
    workflow(5)

if __name__ == "__main__":
    main()