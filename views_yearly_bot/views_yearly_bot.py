# -*- coding: utf-8 -*-

import os
import sys
import requests
import time
from bs4 import BeautifulSoup
from collections import Counter
from datetime import date, timedelta, datetime
from dotenv import load_dotenv
from io import BytesIO
from PIL import Image
from urllib.parse import urljoin
from zoneinfo import ZoneInfo

load_dotenv()
BLUESKY_HANDLE = os.getenv("BLUESKY_HANDLE")
BLUESKY_PASSWORD = os.getenv("BLUESKY_PASSWORD")
USER_AGENT = {"User-Agent": "Bot: Bluesky@bestofwikipedia.bsky.social"}
WIKIPEDIA_DID = "did:plc:plla3i7zproko3ekdnkoykhe"
SLEEP_SECONDS = 5
TOTAL_POSTED_ARTICLES = 100
ARTICLES_PER_POST = 5

def bsky_login_session(handle, password):
    resp = requests.post(
        "https://bsky.social/xrpc/com.atproto.server.createSession",
        json={"identifier": handle, "password": password},
        timeout=30)
    resp.raise_for_status()
    data = resp.json()
    return data["did"], data["accessJwt"]

def date_of_interest():
    last_month = date.today().replace(day=1) - timedelta(days=3)
    return last_month.strftime('%B %Y'), last_month.strftime('%Y'), last_month.strftime('%m')

def get_wikipedia_data(date_data, nr):
    year = date_data[1]
    last_month_number = int(date_data[2])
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
    for month_number in range(1, last_month_number + 1):
        req_url = "https://wikimedia.org/api/rest_v1/metrics/pageviews/top/{}.wikipedia.org/all-access/{}/{:02d}/all-days".format(language, year, month_number)
        try:
            resp = requests.get(req_url, headers=USER_AGENT, timeout=30)
            resp.raise_for_status()
            date_specific_data[f"{month_number}"] = resp.json()['items'][0]['articles']
        except requests.exceptions.RequestException as error:
            print(f"Request failed for month {month_number}: {error}")
        except (KeyError, IndexError, ValueError) as error:
            print(f"Unexpected response for month {month_number}: {error!r}")
        time.sleep(SLEEP_SECONDS)
    if len(date_specific_data) < last_month_number:
        print(f"Only {len(date_specific_data)} of {last_month_number} months downloaded, not posting.")
        sys.exit(1)

    totals = Counter()
    for articles in date_specific_data.values():
        for entry in articles:
            totals[entry["article"]] += entry["views"]
    view_totals = totals.most_common(300)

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

def build_message(header, start_position, wikipedia_data):
    list_top_views, list_most_viewed_urls, list_top_titles = wikipedia_data
    character_limit = 300

    def build(suffix):
        text = header
        spans = []
        for position in range(start_position, start_position + ARTICLES_PER_POST):
            text += f"\n{position + 1}. "
            start = len(text.encode("UTF-8"))
            text += list_top_titles[position]
            spans.append({
                "start": start,
                "end": len(text.encode("UTF-8")),
                "url": list_most_viewed_urls[position],
                })
            views = f"{list_top_views[position]:,}".replace(",", ".")
            text += f": {views}{suffix}"
        return text, spans

    print_message, link_spans = build(" hits")
    if len(print_message) > character_limit:
        print_message, link_spans = build("")
        if len(print_message) > character_limit:
            raise ValueError(f"Post starting at rank {start_position + 1} exceeds 300 characters")
    return print_message, link_spans

def text_of_message(date_data, start_position, wikipedia_data):
    year = date_data[1]
    header = f"{year} wrapped!\n\nThe top 100 @wikipedia.org reads for {year}:\n"
    return build_message(header, start_position, wikipedia_data)

def text_subsequent_of_message(start_position, wikipedia_data):
    return build_message("", start_position, wikipedia_data)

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
        img_url = urljoin(url, image_tag["content"])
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

def send_record(session, record):
    did, accessJWT = session
    try:
        resp = requests.post(
            "https://bsky.social/xrpc/com.atproto.repo.createRecord",
            headers={"Authorization": "Bearer " + accessJWT},
            json={"repo": did, "collection": "app.bsky.feed.post", "record": record},
            timeout=30)
        resp.raise_for_status()
        return resp.json()
    except requests.exceptions.HTTPError as error:
        print("Status code: ", error.response.status_code)
        print("Response headers: ", error.response.headers)
        print("Response body: ", error.response.text)
        sys.exit(1)
    except requests.exceptions.RequestException as error:
        print("Request failed: ", error)
        sys.exit(1)

def post_record(text, facets):
    return {
        "$type": "app.bsky.feed.post",
        "text": text,
        "createdAt": datetime.now(ZoneInfo("Europe/Zurich")).isoformat(),
        "langs": ["en-US"],
        "facets": facets,
        }

def create_post(text, session, facets, embed_card):
    record = post_record(text, facets)
    record["embed"] = embed_card
    return send_record(session, record)

def create_subsequent_post(facets, text, session, root_uri, root_cid, parent_uri, parent_cid):
    record = post_record(text, facets)
    record["reply"] = {
        "root": {"uri": root_uri, "cid": root_cid},
        "parent": {"uri": parent_uri, "cid": parent_cid},
        }
    return send_record(session, record)

def workflow(nr):
    date_data = date_of_interest()
    wikipedia_data = get_wikipedia_data(date_data, nr)
    if len(wikipedia_data[2]) < TOTAL_POSTED_ARTICLES:
        sys.exit("Not enough articles.")

    messages = [text_of_message(date_data, 0, wikipedia_data)]
    for start_position in range(ARTICLES_PER_POST, TOTAL_POSTED_ARTICLES, ARTICLES_PER_POST):
        messages.append(text_subsequent_of_message(start_position, wikipedia_data))

    session = bsky_login_session(BLUESKY_HANDLE, BLUESKY_PASSWORD)
    first_text, first_link_spans = messages[0]
    embed_card = fetch_embed_url_card(session, wikipedia_data[1][0])
    root_post = create_post(first_text, session, parse_facets(first_text, first_link_spans), embed_card)
    parent_post = root_post

    for text, link_spans in messages[1:]:
        parent_post = create_subsequent_post(
            parse_facets(text, link_spans), text, session,
            root_post["uri"], root_post["cid"],
            parent_post["uri"], parent_post["cid"])

def main():
    workflow(120)

if __name__ == "__main__":
    main()