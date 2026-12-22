# -*- coding: utf-8 -*-

import os
import sys
import requests
from bs4 import BeautifulSoup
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
   
def bsky_login_session(handle, password):
    resp = requests.post(
        "https://bsky.social/xrpc/com.atproto.server.createSession",
        json={"identifier": handle, "password": password},
        timeout=30)
    resp.raise_for_status()
    data = resp.json()
    return data["did"], data["accessJwt"]

def date_of_interest():
    today = date.today() - timedelta(1)
    return today.strftime('%A %-e %B %Y'), today.strftime('%Y'), today.strftime('%m'), today.strftime('%d')

def get_wikipedia_data(date_data, nr):
    year, month, day = date_data[1:4]
    list_top_views = []
    list_top_titles = []
    list_most_viewed_urls = []
    counter = 0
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
    req_url = "https://wikimedia.org/api/rest_v1/metrics/pageviews/top/{}.wikipedia.org/all-access/{}/{}/{}".format(language, year, month, day)
    resp = requests.get(req_url, headers = USER_AGENT, timeout=30)
    resp.raise_for_status()
    resp_data = resp.json()
    nr_for_loop = nr + 20
    for i in range(nr_for_loop):
        test_page = resp_data["items"][0]["articles"][i]['article']
        if test_page.startswith(tuple(list_of_filtered_pages_aprox)):
            continue
        if test_page.lower() in list_of_filtered_pages_exact:
            continue
        list_top_views.append(resp_data["items"][0]["articles"][i]['views'])
        list_most_viewed_urls.append("https://{}.wikipedia.org/wiki/{}".format(language, test_page))
        list_top_titles.append(test_page.replace("_", " "))
        counter += 1
        if counter == nr:
            break
    return list_top_views, list_most_viewed_urls, list_top_titles
        
def text_of_message(date_data, nr, wikipedia_data):
    date = date_data[0]
    list_top_views, list_most_viewed_urls, list_top_titles = wikipedia_data
    character_limit = 300

    def build(suffix):
        text = f"The top {nr} @wikipedia.org reads from {date}:\n"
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
    date_data = date_of_interest()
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