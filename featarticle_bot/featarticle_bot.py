# -*- coding: utf-8 -*-

import os
import re 
import requests
import sys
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
SENTENCE_END = re.compile(
    r"(?<!\b[A-Z]\.)(?<!\bSt\.)(?<!\bMr\.)(?<!\bMs\.)(?<!\bDr\.)(?<!\bJr\.)(?<!\bvs\.)"
    r"(?<=[.!?])\s+(?=[A-Z\"'(])"
)
   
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

def get_wikipedia_data(date_data):
    day_isoformat = "{}/{}/{}".format(*date_data[1:4])
    req_url = f"https://en.wikipedia.org/api/rest_v1/feed/featured/{day_isoformat}"
    resp = requests.get(req_url, headers=USER_AGENT, timeout=30)
    resp.raise_for_status()
    today_feat_article = resp.json()["tfa"]
    title = today_feat_article["normalizedtitle"]
    url = today_feat_article["content_urls"]["desktop"]["page"]
    text = SENTENCE_END.split(today_feat_article["extract"])
    return title, url, text

def text_of_message(date_data, wikipedia_data):
    date = date_data[0]
    character_limit = 300
    title = wikipedia_data[0]
    text = wikipedia_data[2]
    print_message = f"""The Featured Article of {date} on @wikipedia.org is: {title}.\n\n"""
    for sentence in text:
        candidate = print_message + sentence if print_message.endswith("\n") else print_message + " " + sentence
        if len(candidate) <= character_limit:
            print_message = candidate
        else:
            break
    print_message = re.sub(r'\n{2,}$', '', print_message)
    return(print_message)

def parse_facets(text):
    mention = b"@wikipedia.org"
    start = text.encode("UTF-8").find(mention)
    if start == -1:
        return []
    facets = [{
        "index": {"byteStart": start, "byteEnd": start + len(mention)},
        "features": [{"$type": "app.bsky.richtext.facet#mention", "did": WIKIPEDIA_DID}],
    }]
    return facets

def fetch_embed_url_card(session, wikipedia_data):
    accessJWT = session[1]
    url = wikipedia_data[1]
    card = {
        "uri": url,
        "title": "",
        "description": ""
    }
    resp = requests.get(url, headers = USER_AGENT, timeout=30)
    soup = BeautifulSoup(resp.text, "html.parser")
    title_tag = soup.find("meta", property="og:title")
    description_tag = soup.find("meta", property="og:description")
    image_tag = soup.find("meta", property="og:image")
    if title_tag:
        card["title"] = title_tag["content"]
    if description_tag:
        card["description"] = description_tag["content"]
    if image_tag:
        img_url = image_tag["content"]
        if "://" not in img_url:
            img_url = url + img_url
        resp = requests.get(img_url, headers=USER_AGENT, timeout=30)
        resp.raise_for_status()
        image = Image.open(BytesIO(resp.content))
        if image.mode != "RGB":
            image = image.convert("RGB")
        image.thumbnail((2000, 2000))
        for quality in range(100, 0, -1):
            buffer = BytesIO()
            image.save(buffer, format="JPEG", optimize=True, quality=quality)
            if buffer.tell() < 1_000_000:
                break
        blob_resp = requests.post(
            "https://bsky.social/xrpc/com.atproto.repo.uploadBlob",
            headers={"Content-Type": "image/jpeg", "Authorization": "Bearer " + accessJWT},
            data=buffer.getvalue(),
            timeout=30,
        )
        blob_resp.raise_for_status()
        card["thumb"] = blob_resp.json()["blob"]
    return {
        "$type": "app.bsky.embed.external",
        "external": card,
        }

def create_post(text, session, facets, embed_card):
    did, accesJWT = session
    try: 
        resp = requests.post(
        "https://bsky.social/xrpc/com.atproto.repo.createRecord",
        headers={"Authorization": "Bearer " + accesJWT},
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
        
def workflow():
    date_data = date_of_interest()
    wikipedia_data = get_wikipedia_data(date_data)
    session = bsky_login_session(BLUESKY_HANDLE,BLUESKY_PASSWORD)
    text = text_of_message(date_data, wikipedia_data)
    facets = parse_facets(text)
    embed_card = fetch_embed_url_card(session, wikipedia_data)
    create_post(text, session, facets, embed_card)
    
def main():
    workflow()

if __name__ == "__main__":
    main()