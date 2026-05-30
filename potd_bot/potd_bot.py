# -*- coding: utf-8 -*-

import cairosvg
import ffmpeg
import os
import re 
import requests
import time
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

def bsky_login_session(handle, password):
    resp = requests.post(
        "https://bsky.social/xrpc/com.atproto.server.createSession",
        json={"identifier": handle, "password": password})
    data = resp.json()
    return data["did"], data["accessJwt"]

def date_of_interest():
    today = date.today() - timedelta(0)
    return today.strftime('%A %-e %B %Y'), today.strftime('%Y'), today.strftime('%m'), today.strftime('%d')

def is_image_url(url):
    ext = os.path.splitext(url.split('?')[0])[1].lower()
    return ext in {'.jpg', '.png', '.svg', '.webp', '.tiff', '.jpeg'}
    
def get_wikipedia_data(date_data):
    file_type_movie = False
    movie_cut = False
    day_isoformat = "{}-{}-{}".format(*date_data[1:4])
    session = requests.Session()
    session.headers.update(USER_AGENT)
    resp = session.get(url = "https://en.wikipedia.org/w/api.php", 
        params = {
           "action": "query",
           "format": "json",
           "formatversion": "2",
           "prop": "images",
           "titles": "Template:POTD/" + day_isoformat
           })
    filename = resp.json()["query"]["pages"][0]["images"][0]["title"]
    extension = os.path.splitext(filename.split(":", 1)[1].strip())[1][1:].lower()
    resp = session.get(url = "https://en.wikipedia.org/w/api.php",
        params = {
           "action": "query",
           "format": "json",
           "prop": "imageinfo",
           "iiprop": "url",
           "titles": filename
           }, allow_redirects = True)
    page = next(iter(resp.json()["query"]["pages"].values()))
    image_url = page["imageinfo"][0]["url"]
    output_filename = "feat_picture.jpg"
    if is_image_url(image_url):
        if "svg" in extension:
            response = session.get(image_url, stream=True, headers=USER_AGENT)
            png_data = cairosvg.svg2png(bytestring=response.content)
            image = Image.open(BytesIO(png_data))
            if image.mode in ("RGBA", "LA"):
                bg = Image.new("RGB", image.size, (255, 255, 255))
                bg.paste(image, mask=image.split()[-1])
                image = bg
        else:
            response = requests.get(image_url, stream=True, headers=USER_AGENT)
            Image.MAX_IMAGE_PIXELS = None
            image = Image.open(BytesIO(response.content))
        new_width = 2000
        new_height = int(new_width / (image.width / image.height))
        image = image.resize((new_width, new_height))
        image.save(output_filename, optimize=True, quality = 100)
        quality_counter = 100
        while os.path.getsize(output_filename) > 1_000_000 and quality_counter > 0:
            quality_counter -= 1
            image.save(output_filename, optimize=True, quality = quality_counter)
        final_path = os.path.join(os.getcwd(), output_filename)
        image_page_url = "https://en.wikipedia.org/wiki/Template:POTD/" + day_isoformat
        page_response = requests.get(image_page_url, headers = USER_AGENT)
        soup = BeautifulSoup(page_response.text, 'html.parser')
        body_text = soup.body.find('div', attrs = {'class':'mw-body-content'}).text
        credit_line = body_text.partition("credit")[2]
        credits = credit_line.partition("\n")[0]
        tot_alt_text = re.sub(r'\s+', ' ', body_text.partition("credit")[0]).strip()
        cleaned_alt_text = tot_alt_text.rsplit('.',1)[0]
        marker = "> Picture of the day "
        index_text = cleaned_alt_text.find(marker)
        cleaned_alt_text = cleaned_alt_text[index_text + len(marker):]
        img_type = tot_alt_text.rsplit('.',1)[1].lower()
        alt_text = f"{cleaned_alt_text}. Type: {img_type}. Credits{credits}."
        description_text = soup.body.find('a', attrs = {'class':'mw-file-description'})
        if description_text:
             title = description_text.get("title")
        else:
             title = ""
    elif image_url.lower().endswith(".webm") or image_url.lower().endswith(".gif"):
         file_type_movie = True
         max_bytes = 100 * 5 * 1024 * 1024  
         headers = {
             **USER_AGENT,
             "Range": f"bytes=0-{max_bytes}"
             }
         response = requests.get(url = image_url, headers = headers, stream = True)
         file = f"feat_video.{extension}"
         file_adapt = f"feat_video_adapt.{extension}"
         with open(file, "wb") as file1:
             for chunk in response.iter_content(chunk_size=8192):
                 file1.write(chunk)
         probe_data = ffmpeg.probe(file)
         duration_seconds = float(probe_data['format']['duration'])
         if duration_seconds > 180:
                movie_cut = True
                input_file = ffmpeg.input(file, ss="00:00:00", to="00:03:00")
                output_file = ffmpeg.output(input_file, file_adapt, acodec='copy',vcodec='copy')
                output_file.run(overwrite_output=True)
                os.replace(file_adapt, file)
         if os.path.getsize(file) > 100_000_000: 
                probe_data = ffmpeg.probe(file)
                video_stream = next((stream for stream in probe_data['streams'] if stream['codec_type'] == 'video'), None)
                width = int(video_stream['width'])
                if width > 720: 
                    input_file = ffmpeg.input(file)
                    input_file.filter("scale", 720, -1).output(file_adapt).run()
                    os.replace(file_adapt, file)
         if os.path.getsize(file) > 100_000_000: 
                 probe_data = ffmpeg.probe(file)
                 audio_bitrate = float(next((s for s in probe_data['streams'] if s['codec_type'] == 'audio'), None)['bit_rate'])
                 if audio_bitrate > 128_000:
                     input_file = ffmpeg.input(file)
                     ffmpeg.output(input_file, file_adapt, **{'c:v': 'libvpx-vp9', 'c:a': 'libopus', 'b:a': 128_000}).overwrite_output().run()
                     os.replace(file_adapt, file)
         if os.path.getsize(file) > 100_000_000: 
                 probe_data = ffmpeg.probe(file)
                 video_bitrate = float(next((s for s in probe_data['streams'] if s['codec_type'] == 'video'), None)['bit_rate'])
                 if video_bitrate > 2_500_000:
                     input_file = ffmpeg.input(file)
                     ffmpeg.output(input_file, file_adapt, **{'c:v': 'libvpx-vp9', 'c:a': 'libopus', 'b:v': 2_500_000}).overwrite_output().run()
                     os.replace(file_adapt, file)
         final_path = os.path.join(os.getcwd(), file)
         image_page_url = "https://en.wikipedia.org/wiki/Template:POTD/" + day_isoformat
         response = requests.get(image_page_url, headers = USER_AGENT)
         soup = BeautifulSoup(response.text, 'html.parser')
         body_text = soup.body.find('div', attrs = {'class':'mw-body-content'}).text
         credit_line = body_text.partition("credit")[2]
         credits = credit_line.partition("\n")[0]
         tot_alt_text = re.sub(r'\s+', ' ', body_text.partition("credit")[0]).strip()
         cleaned_alt_text = tot_alt_text.rsplit(' ',1)[0]
         img_type = tot_alt_text.rsplit('.',1)[1].lower()
         alt_text = cleaned_alt_text + " Type: " + img_type + ". Credits" + credits + "."
         if extension == "webm":
             link = soup.select_one('div[style^="padding-top"] i b a')
             if link:
                 title = link.get_text(strip = True)
             else:
                 title = ""      
         elif extension == "gif":
                    description_text = soup.body.find('a', attrs = {'class':'mw-file-description'})
                    if description_text:
                        title = description_text.get("title")
                    else:
                        title = ""
         else:
             raise Exception("Error in video extraction")
    else:
        raise Exception("Unknown media extension")
    return final_path, title, alt_text, credits, img_type, file_type_movie, movie_cut, image_url

def get_wikipedia_url():
    day_isoformat = "{}-{}-{}".format(*date_of_interest()[1:4])
    resp = requests.Session().get("https://en.wikipedia.org/w/api.php", headers=USER_AGENT, params={
        "action": "query",
        "format": "json",
        "formatversion": "2",
        "prop": "images",
        "titles": "Template:POTD/" + day_isoformat
    })
    filename = resp.json()["query"]["pages"][0]["images"][0]["title"]
    resp = requests.Session().get("https://en.wikipedia.org/w/api.php", headers=USER_AGENT, params={
        "action": "query",
        "format": "json",
        "prop": "imageinfo",
        "iiprop": "url",
        "titles": filename
    })
    page = next(iter(resp.json()["query"]["pages"].values()))
    image_url = page["imageinfo"][0]["url"]
    return image_url

def text_of_message(date_data, wikipedia_data):
    date = date_data[0]
    title = wikipedia_data[1]
    credits = wikipedia_data[3]
    movie_cut = wikipedia_data[6]
    if not movie_cut:
        print_message = f"""The Picture of the Day of {date} on @wikipedia.org is: {title}.\n\nCredits{credits}."""
    elif movie_cut:
        print_message = f"""The Picture of the Day of {date} on @wikipedia.org is: {title}.\n\nCredits{credits}.\n\nThis is a snippet, view the full length original on Wikipedia."""
    print_message = re.sub(r'\n{2,}$', '', print_message)
    return print_message

def parse_mentions(text):
    spans = []
    mention_regex = rb"[$|\W](@([a-zA-Z0-9]([a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?\.)+[a-zA-Z]([a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?)"
    text_bytes = text.encode("UTF-8")
    for mentions in re.finditer(mention_regex, text_bytes):
        spans.append({
            "start": mentions.start(1),
            "end": mentions.end(1),
            "handle": mentions.group(1)[1:].decode("UTF-8")
            })
    return spans

def parse_urls(text):
    spans = []
    url_regex = rb"[$|\W](https?:\/\/(www\.)?[-a-zA-Z0-9@:%._\+~#=]{1,256}\.[a-zA-Z0-9()]{1,6}\b([-a-zA-Z0-9()@:%_\+.~#?&//=]*[-a-zA-Z0-9@%_\+~#//=])?)"
    text_bytes = text.encode("UTF-8")
    for url in re.finditer(url_regex, text_bytes):
        spans.append({
            "start": url.start(1),
            "end": url.end(1),
            "url": url.group(1).decode("UTF-8")
            })
    return spans

def parse_url_link_wikipedia(text):
    spans = []
    image_url = get_wikipedia_url()
    url_regex = rb"original on Wikipedia\.$"
    text_bytes = text.encode("UTF-8")
    for url in re.finditer(url_regex, text_bytes):
        spans.append({
            "start": url.start(0)+12,
            "end": url.end(0)-1,
            "url": image_url
            })
    return spans

def parse_facets(text):
    facets = []
    for mention in parse_mentions(text):
        resp = requests.get(
            "https://bsky.social/xrpc/com.atproto.identity.resolveHandle",
            params={"handle": mention["handle"]},)
        if resp.status_code == 400:
            continue
        facets.append({
            "index": {"byteStart": mention["start"],"byteEnd": mention["end"]},
            "features": [{"$type": "app.bsky.richtext.facet#mention", "did": resp.json()["did"]}]
            })
    for url in parse_urls(text) + parse_url_link_wikipedia(text):
        facets.append({
            "index": {"byteStart": url["start"], "byteEnd": url["end"]},
            "features": [{"$type": "app.bsky.richtext.facet#link", "uri": url["url"]}]
        })
    return facets

def create_post(text, wikipedia_data, session_data, facets):
    image_path = wikipedia_data[0]
    alt = wikipedia_data[2]
    file_type_movie = wikipedia_data[5]
    did, accessJwt = session_data
    if not file_type_movie:
        width, height = Image.open(image_path).size
        with open(image_path, "rb") as file:
            img_bytes = file.read()
        resp = requests.post(
            "https://bsky.social/xrpc/com.atproto.repo.uploadBlob",
            headers={
                "Content-Type": "image/jpg",
                "Authorization": "Bearer " + accessJwt,
            },
            data = img_bytes,
            ) 
        post = {
            "$type": "app.bsky.feed.post",
            "text": text,
            "createdAt": datetime.now(ZoneInfo("Europe/Zurich")).isoformat(),
            "langs": ["en-US"],
            "embed": {
                "$type": "app.bsky.embed.images",
                "images": [{
                    "alt": alt,
                    "image": resp.json()["blob"],
                    "aspectRatio": {
                        "width": width,
                        "height": height}
                }]
            }
        }
    else:
        resp = requests.get(
            "https://bsky.social/xrpc/com.atproto.server.getServiceAuth",
            params = {
                "aud": "did:web:amanita.us-east.host.bsky.network",
                "lxm": "com.atproto.repo.uploadBlob",
                "exp": int(time.time() + 60 * 30)
            },
            headers={
                "Authorization": "Bearer " + accessJwt}
        )
        resp = requests.post(
            "https://video.bsky.app/xrpc/app.bsky.video.uploadVideo",
            params = {
                "did": did,
                "name": os.path.basename(image_path),
            },
            headers = {
                "Authorization": f"Bearer {resp.json()['token']}",
                "Content-Type": "video/webm",
                "Content-Length": str(os.path.getsize(image_path)),
                },
            data = open(image_path, "rb"))
        job_status = resp.json()
        blob = job_status.get("blob")
        while not blob:
            status_response = requests.get(
                "https://video.bsky.app/xrpc/app.bsky.video.getJobStatus",
                params = {"jobId": job_status["jobId"]}
                )
            status_response.raise_for_status()
            status = status_response.json()['jobStatus']    
            blob = status.get("blob")
            time.sleep(5)
        probe = ffmpeg.probe(image_path)
        video_stream = next((s for s in probe['streams'] if s['codec_type'] == 'video'), None)
        if video_stream:
            aspect_ratio = {"width": int(video_stream['width']), "height": int(video_stream['height'])}
        else:
            aspect_ratio = {"width": 1920, "height": 1080}  
        post = {
            "$type": "app.bsky.feed.post",
            "text": text,
            "createdAt": datetime.now(ZoneInfo("Europe/Zurich")).isoformat(),
            "langs": ["en-US"],
            "embed": {
                "$type": "app.bsky.embed.video",
                "video": blob,
                "aspectRatio": aspect_ratio,
                }}
    if facets:
        post["facets"] = facets
    try:    
        resp = requests.post(
        "https://bsky.social/xrpc/com.atproto.repo.createRecord",
        headers = {"Authorization": "Bearer " + accessJwt},
        json={
            "repo": did,
            "collection": "app.bsky.feed.post",
            "record": post,
        })
        resp.raise_for_status()
    except requests.exceptions.HTTPError as error:
        print("Status code: ", error.response.status_code)
        print("Response headers: ", error.response.headers)
        print("Response body: ", error.response.text)
    except requests.exceptions.RequestException as error:
        print("Request failed: ", error)

def workflow():
    date_data = date_of_interest()
    session_data = bsky_login_session(BLUESKY_HANDLE, BLUESKY_PASSWORD)
    wiki_data = get_wikipedia_data(date_data)
    text = text_of_message(date_data, wiki_data)
    facets = parse_facets(text)
    create_post(text, wiki_data, session_data, facets)

def main():
    workflow()