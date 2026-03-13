# -*- coding: utf-8 -*-

import os
import re 
import requests
from bs4 import BeautifulSoup
from datetime import date, timedelta, datetime
from dotenv import load_dotenv
from PIL import Image
from zoneinfo import ZoneInfo

load_dotenv()
BLUESKY_HANDLE = os.getenv("BLUESKY_HANDLE")
BLUESKY_PASSWORD = os.getenv("BLUESKY_PASSWORD")
USER_AGENT = {"User-agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/139.0.0.0 Safari/537.36"}
   
def bsky_login_session(handle, password):
    resp = requests.post(
        "https://bsky.social/xrpc/com.atproto.server.createSession",
        json={"identifier": handle, "password": password})
    data = resp.json()
    return data["did"], data["accessJwt"]

def date_of_interest():
    today = date.today() - timedelta(0)
    return today.strftime('%A %-e %B %Y'), today.strftime('%Y'), today.strftime('%m'), today.strftime('%d')

def get_wikipedia_data(date_data):
    day_isoformat = "{}/{}/{}".format(*date_data[1:4])
    req_url = f"https://en.wikipedia.org/api/rest_v1/feed/featured/{day_isoformat}"
    today_feat_article = requests.get(req_url, headers = USER_AGENT).json()["tfa"]
    title = today_feat_article["normalizedtitle"]
    url = today_feat_article["content_urls"]["desktop"]["page"]
    text = today_feat_article["extract"].split(".")
    title_url = today_feat_article["title"]
    page_info_req_url = "https://en.wikipedia.org/w/api.php?action=query&prop=pageimages&format=json&piprop=original&titles={}".format(title_url)
    page_info_resp = requests.get(page_info_req_url, headers = USER_AGENT).json()
    number_dict = page_info_resp["query"]["pages"]
    number = list(number_dict.keys())[0]
    if 'original' in page_info_resp['query']['pages'][number]:
        page_picture_url = page_info_resp["query"]["pages"][number]["original"]["source"]
    else:
        page_picture_url = None
    return(title, url, page_picture_url, text)

def text_of_message(date_data, wikipedia_data):
    date = date_data[0]
    character_limit = 300
    title = wikipedia_data[0]
    text = wikipedia_data[3]
    print_message = f"""The Featured Article of {date} on @wikipedia.org is: {title}.\n\n"""
    for i in range(len(text)):
        addition = text[i]
        if len(print_message + addition + ".") < character_limit:
            print_message = print_message + addition + "."
        else:
            break
    print_message = re.sub(r'\n{3,}', '\n\n', print_message)
    return(print_message)

def fix_url_format(url):
    match = re.search(r'en\.wikipedia\.org\/.*', url)
    if match:
        extracted_part = match.group(0)
        url = "https://" + extracted_part
    return(url)
    
def parse_mentions(text):
    spans = []
    mention_regex = rb"[$|\W](@([a-zA-Z0-9]([a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?\.)+[a-zA-Z]([a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?)"
    text_bytes = text.encode("UTF-8")
    for mention in re.finditer(mention_regex, text_bytes):
        spans.append(
            {
                "start": mention.start(1),
                "end": mention.end(1),
                "handle": mention.group(1)[1:].decode("UTF-8")
            }
        )
    return spans

def parse_urls(text):
    spans = []
    url_regex = rb"[$|\W](https?:\/\/(www\.)?[-a-zA-Z0-9@:%._\+~#=]{1,256}\.[a-zA-Z0-9()]{1,6}\b([-a-zA-Z0-9()@:%_\+.~#?&//=]*[-a-zA-Z0-9@%_\+~#//=])?)"
    text_bytes = text.encode("UTF-8")
    for url in re.finditer(url_regex, text_bytes):
        spans.append(
            {
                "start": url.start(1),
                "end": url.end(1),
                "url": url.group(1).decode("UTF-8")
            }
        )
    return spans
        
def parse_facets(text):
    facets = []
    for mention in parse_mentions(text):
        resp = requests.get(
            "https://bsky.social/xrpc/com.atproto.identity.resolveHandle",
            params={"handle": mention["handle"]},)
        if resp.status_code == 400:
            continue
        facets.append(
            {
                "index": {
                    "byteStart": mention["start"],
                    "byteEnd": mention["end"]
                },
                "features": [{"$type": "app.bsky.richtext.facet#mention", "did": resp.json()["did"]}]
            }
        )
    for url in parse_urls(text):
        facets.append(
            {
                "index": {
                    "byteStart": url["start"],
                    "byteEnd": url["end"]
                },
                "features": [
                    {
                        "$type": "app.bsky.richtext.facet#link",
                        "uri": url["url"]
                    }
                ]
            }
        )
    return facets

def fetch_embed_url_card(session, wikipedia_data):
    accessJWT = session[1]
    url = fix_url_format(wikipedia_data[1])
    image_mimetype = "image/png"
    card = {
        "uri": url,
        "title": "",
        "description": ""
    }
    resp = requests.get(url, headers = USER_AGENT)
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
        resp = requests.get(img_url,headers = USER_AGENT)

        blob_resp = requests.post(
            "https://bsky.social/xrpc/com.atproto.repo.uploadBlob",
            headers={
                "Content-Type": image_mimetype,
                "Authorization": "Bearer " + accessJWT
            },
            data=resp.content,
        )
        if blob_resp.json()["blob"]["size"] < 1_000_000:
            blob_resp.raise_for_status()
            card["thumb"] = blob_resp.json()["blob"]
        else:
            with open("feat_picture.jpg", 'w+b') as file:
                response = requests.get(image_tag["content"], stream=True, headers = USER_AGENT)
                file.write(response.content)
            image = Image.open("feat_picture.jpg")
            if image.mode in ("RGBA", "P"):  # P is paletted PNG
                image = image.convert("RGB")
            width, height = image.size
            new_width = 2000
            ratio = width / height
            new_height = new_width / ratio
            resized_image = image.resize((new_width, round(new_height)))
            quality_counter = 100 
            resized_image.save("feat_picture_resized.jpg",optimize = True, quality = quality_counter)
            while os.path.getsize("feat_picture_resized.jpg") > 1_000_000 and quality_counter > 0: 
                quality_counter -= 1
                resized_image.save("feat_picture_resized.jpg", optimize=True, quality = quality_counter)
            with open("feat_picture_resized.jpg", 'rb') as file:
                img_bytes= file.read()
                blob_resp = requests.post(
                    "https://bsky.social/xrpc/com.atproto.repo.uploadBlob",
                    headers={
                        "Content-Type": image_mimetype,
                        "Authorization": "Bearer " + accessJWT,
                        },
                    data=img_bytes,
                    )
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
              }
        )   
        resp.raise_for_status() 
    except requests.exceptions.HTTPError as error:
        print("Status code: ", error.response.status_code)
        print("Response headers: ", error.response.headers)
        print("Response body: ", error.response.text)
    except requests.exceptions.RequestException as error:
        print("Request failed: ", error)
        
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