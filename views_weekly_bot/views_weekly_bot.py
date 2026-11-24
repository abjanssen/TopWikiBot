# -*- coding: utf-8 -*-

import os
import re
import requests
import time
from bs4 import BeautifulSoup
from datetime import date, timedelta, datetime
from dotenv import load_dotenv
from PIL import Image
from zoneinfo import ZoneInfo

load_dotenv()
BLUESKY_HANDLE = os.getenv("BLUESKY_HANDLE")
BLUESKY_PASSWORD = os.getenv("BLUESKY_PASSWORD")
USER_AGENT = {"User-Agent": "Bot: Bluesky@bestofwikipedia.bsky.social"}
SLEEP_SECONDS = 5
   
def bsky_login_session(handle, password):
    resp = requests.post(
        "https://bsky.social/xrpc/com.atproto.server.createSession",
        json={"identifier": handle, "password": password})
    data = resp.json()
    return data["did"], data["accessJwt"]

def previous_seven_days():
    today = date.today()
    dates = [
        (
            (today - timedelta(days=i)).strftime('%-e %B %Y'),
            (today - timedelta(days=i)).strftime('%Y'),
            (today - timedelta(days=i)).strftime('%m'),
            (today - timedelta(days=i)).strftime('%d'),
        )
        for i in reversed(range(1, 8))
    ]
    return dates

def get_wikipedia_data(date_data, nr):
    list_top_pages = []
    list_top_views = []
    list_top_titles = []
    list_picture_urls = []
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
        ]
    list_of_filtered_pages_exact = [
        "Main_Page",
        "Pornhub",
        "Onlyfans",
        "YouTube",
        "YouPorn",
        "XVideos",
        "XNXX",
        ".xxx",
        "xHamster",
        "XHamster",
        "OnlyFans",
        "Beeg",
        "Dog_sex",
        "Rule_34",
        "Sexual_intercourse",
        "Sex_worker",
        "NHentai",
        "Pornography",
        "Mia_Khalifa",
        "Sex",
        "Human_penis",
        "69_(sex_position)",
        "Erotic_photography"
        ]
    date_specific_data = {}
    for datequestion in date_data:
        year, month, day = datequestion[1:4]
        req_url = "https://wikimedia.org/api/rest_v1/metrics/pageviews/top/{}.wikipedia.org/all-access/{}/{}/{}".format(language, year, month, day)
        try:
            resp = requests.get(req_url, headers=USER_AGENT)
            resp.raise_for_status()
            date_specific_data[f"{day}"] = resp.json()['items'][0]['articles']
        except requests.exceptions.RequestException as e:
            print(f"Request failed for {year}-{month}-{day}: {e}")
        except (KeyError, IndexError, ValueError) as e:
            print(f"Unexpected response for {year}-{month}-{day}: {e!r}")
        time.sleep(SLEEP_SECONDS)
    all_articles = set(
        entry['article']
        for day, resp_data in date_specific_data.items()
        for entry in resp_data
    )
    view_totals = {}
    for article in all_articles:
        total = 0
        for resp_data in date_specific_data.values():
            for entry in resp_data:
                if entry['article'] == article:
                    total += entry['views']
        view_totals[article] = total
    view_totals = dict(sorted(view_totals.items(), key=lambda x: x[1], reverse=True))
    view_totals = list(view_totals.items())[:50]
    
    nr_for_loop = nr + 40
    for i in range(nr_for_loop):
        test_page = view_totals[i]
        if any(page in test_page[0] for page in list_of_filtered_pages_aprox):
            continue
        if test_page[0] in list_of_filtered_pages_exact:
            continue
        list_top_pages.append(test_page[0])
        list_top_views.append(test_page[1])
        list_most_viewed_urls.append("https://{}.wikipedia.org/wiki/{}".format(language, test_page[0]))
        page_info_req_url = "https://{}.wikipedia.org/w/api.php?action=query&prop=pageimages&format=json&piprop=original&titles={}".format(language, test_page[0])
        page_info_response_data = requests.get(page_info_req_url, headers = USER_AGENT).json()
        time.sleep(SLEEP_SECONDS)
        number = list(page_info_response_data["query"]["pages"].keys())[0]
        page = page_info_response_data["query"]["pages"][number]
        list_top_titles.append(page.get("title"))
        list_picture_urls.append(page.get("original", {}).get("source"))
        counter += 1
        if counter == nr:
            break
    return list_top_pages, list_top_views, list_most_viewed_urls, list_top_titles, list_picture_urls
        
def text_of_message(date_data, nr, wikipedia_data):
    date = date_data[0][0]
    list_top_views = wikipedia_data[1]
    list_top_titles = wikipedia_data[3]   
    print_message = f"""Weekly recap!\n\nTop {nr} @wikipedia.org reads for the week of {date}:\n"""
    for i in range(nr):
        page = list_top_titles[i]
        views = f"{list_top_views[i]:,}".replace(",", ".")
        rank = 1+i
        text_to_add = f"""\n{rank}. {page}: {views} hits"""
        print_message += text_to_add
    print_message = re.sub(r'\n{2,}$', '', print_message)
    character_limit = 300
    if len(print_message) > character_limit:
        print_message = re.sub(' hits','',print_message)
        if len(print_message) > character_limit:
            raise ValueError("Message still exceeds 300 characters after trimming")
    return print_message 

def fix_url_format(url):
    match = re.search(r'en\.wikipedia\.org\/.*', url)
    if match:
        extracted_part = match.group(0)
        url = "https://" + extracted_part
    return url
    
def parse_mentions(text):
    spans = []
    mention_regex = rb"[$|\W](@([a-zA-Z0-9]([a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?\.)+[a-zA-Z]([a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?)"
    text_bytes = text.encode("UTF-8")
    for m in re.finditer(mention_regex, text_bytes):
        spans.append(
            {
                "start": m.start(1),
                "end": m.end(1),
                "handle": m.group(1)[1:].decode("UTF-8")
            }
        )
    return spans

def parse_urls(text):
    spans = []
    url_regex = rb"[$|\W](https?:\/\/(www\.)?[-a-zA-Z0-9@:%._\+~#=]{1,256}\.[a-zA-Z0-9()]{1,6}\b([-a-zA-Z0-9()@:%_\+.~#?&//=]*[-a-zA-Z0-9@%_\+~#//=])?)"
    text_bytes = text.encode("UTF-8")
    for m in re.finditer(url_regex, text_bytes):
        spans.append(
            {
                "start": m.start(1),
                "end": m.end(1),
                "url": m.group(1).decode("UTF-8")
            }
        )
    return spans

def parse_facets(parsed_mentions, parsed_urls):
    facets = []
    for mention in parsed_mentions:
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
    for url in parsed_urls:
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

def fetch_embed_url_card(session, url):
    accessJwt = session[1]
    resp = requests.get(url, headers = USER_AGENT)
    time.sleep(SLEEP_SECONDS)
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
        resp = requests.get(img_url,headers = USER_AGENT)
        time.sleep(SLEEP_SECONDS)
        blob_resp = requests.post(
            "https://bsky.social/xrpc/com.atproto.repo.uploadBlob",
            headers = {
                "Content-Type": "image/png",
                "Authorization": "Bearer " + accessJwt,
            },
            data = resp.content,
        )
        if blob_resp.json()["blob"]["size"] < 1_000_000:
            blob_resp.raise_for_status()
            card["thumb"] = blob_resp.json()["blob"]
        else:
            with open("feat_picture.jpg", 'w+b') as file:
                file.write(resp.content)
            image = Image.open("feat_picture.jpg")
            if image.mode in ("RGBA", "P"): 
                image = image.convert("RGB")
            width, height = image.size
            new_width = 2000
            new_height = new_width / (width / height)
            resized_image = image.resize((new_width, int(new_height)))
            quality_counter = 100 
            resized_image.save("feat_picture.jpg",optimize = True, quality = quality_counter)
            while os.path.getsize("feat_picture.jpg") > 1_000_000 and quality_counter > 0:
                quality_counter -= 1
                resized_image.save("feat_picture.jpg", optimize = True, quality = quality_counter)
            with open("feat_picture.jpg", 'rb') as file:
                img_bytes= file.read()
                blob_resp = requests.post(
                    "https://bsky.social/xrpc/com.atproto.repo.uploadBlob",
                    headers={
                        "Content-Type": "image/png",
                        "Authorization": "Bearer " + accessJwt,
                        },
                    data = img_bytes,
                    )
            card["thumb"] = blob_resp.json()["blob"]
    return {
        "$type": "app.bsky.embed.external",
        "external": card,
        }

def parse_url_link_top_entries(wikipedia_data, text, nr):
    url_entries = wikipedia_data[2]
    names_entries = wikipedia_data[3]
    spans = []
    text_bytes = text.encode("UTF-8")
    for i in range(nr):
        text_search = names_entries[i]
        url_search = url_entries[i]
        url_regex = re.escape(text_search.encode("UTF-8"))
        for url in re.finditer(url_regex, text_bytes):
            spans.append({
                "start": url.start(0),
                "end": url.end(0),
                "url": url_search
                })
    return spans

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
              }
        )   
        resp.raise_for_status() 
    except requests.exceptions.HTTPError as error:
        print("Status code: ", error.response.status_code)
        print("Response headers: ", error.response.headers)
        print("Response body: ", error.response.text)
    except requests.exceptions.RequestException as error:
        print("Request failed: ", error)

def workflow(nr):
    date_data = previous_seven_days()
    wikipedia_data = get_wikipedia_data(date_data, nr)
    text = text_of_message(date_data, nr, wikipedia_data)
    session = bsky_login_session(BLUESKY_HANDLE, BLUESKY_PASSWORD)
    url = fix_url_format(wikipedia_data[2][0])
    embed_card = fetch_embed_url_card(session, url)
    parsed_urls_entries = parse_url_link_top_entries(wikipedia_data, text, nr)
    parsed_url = parse_urls(text)
    parsed_mentions = parse_mentions(text)
    facets = parse_facets(parsed_mentions, parsed_urls_entries + parsed_url)
    create_post(text, session, facets, embed_card)

def main():
    workflow(5)