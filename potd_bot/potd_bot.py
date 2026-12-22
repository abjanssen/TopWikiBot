# -*- coding: utf-8 -*-

import ffmpeg
import glob
import os
import re 
import requests
import sys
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
    today = date.today() - timedelta(0)
    return today.strftime('%A %-e %B %Y'), today.strftime('%Y'), today.strftime('%m'), today.strftime('%d')

def get_extension(url):
    return os.path.splitext(url.split('?')[0])[1].lower().split('.')[1]
    
def get_wikipedia_data(date_data):
    file_type_movie = False
    movie_cut = False
    _, year, month, day = date_data
    day_isoformat = "{}-{}-{}".format(year, month, day)
    resp = requests.get(url = "https://en.wikipedia.org/w/api.php",
        params = {
           "action": "query",
           "format": "json",
           "formatversion": "2",
           "prop": "images",
           "titles": "Template:POTD/" + day_isoformat
           }, headers = USER_AGENT, timeout=30)
    resp.raise_for_status()
    filename = resp.json()["query"]["pages"][0]["images"][0]["title"]    
    resp = requests.get(url = "https://en.wikipedia.org/w/api.php",
        params = {
           "action": "query",
           "format": "json",
           "prop": "imageinfo",
           "iiurlwidth": 2000,
           "iiprop": "url",
           "titles": filename
           }, headers = USER_AGENT, timeout=30)
    resp.raise_for_status()
    page = next(iter(resp.json()["query"]["pages"].values()))
    image_info = page["imageinfo"][0]
    image_url = image_info["url"]            # original file: used for videos and the "original" link
    extension = get_extension(image_url)     # from the original, since an SVG's thumbnail ends in .svg.png
    if extension in {'jpg', 'png', 'svg', 'webp', 'tiff', 'jpeg'}:
        response = requests.get(image_info["thumburl"], headers = USER_AGENT, timeout=30)   # max 2000px wide, SVG/TIFF already rendered
        response.raise_for_status()
        image = Image.open(BytesIO(response.content))
        if image.mode in ("RGBA", "LA", "P"):
            image = image.convert("RGBA")
            bg = Image.new("RGB", image.size, (255, 255, 255))
            bg.paste(image, mask=image.split()[-1])
            image = bg
        else:
            image = image.convert("RGB")
        image.thumbnail((2000, 2000))
        for quality in range(100, 0, -1):
            buffer = BytesIO()
            image.save(buffer, format="JPEG", optimize=True, quality=quality)
            if buffer.tell() < 1_000_000:
                break
        media = buffer.getvalue()
        dims = image.size
    elif extension in {'webm', 'gif'}:
         file_type_movie = True
         file = f"feat_video.{extension}"
         file_adapt = f"feat_video_adapt.{extension}"
         try:
             probe_data = ffmpeg.probe(image_url, user_agent=USER_AGENT["User-Agent"])
         except ffmpeg.Error as probe_error:
             print(probe_error.stderr.decode(errors="replace"), file=sys.stderr)
             raise
         else:
             duration_seconds = float(probe_data["format"]["duration"])
             movie_cut = duration_seconds > 600
         duration_seconds = float(probe_data["format"]["duration"])
         movie_cut = duration_seconds > 600
         (
             ffmpeg
             .input(image_url, user_agent=USER_AGENT["User-Agent"])
             .output(file, t=599, c="copy")
             .overwrite_output()
             .run()
         )
         if os.path.getsize(file) > 300_000_000: 
                probe_data = ffmpeg.probe(file)
                video_stream = next((stream for stream in probe_data['streams'] if stream['codec_type'] == 'video'), None)
                width = int(video_stream['width'])
                if width > 720: 
                    input_file = ffmpeg.input(file)
                    input_file.filter("scale", 720, -2).output(file_adapt).overwrite_output().run()
                    os.replace(file_adapt, file)
         if os.path.getsize(file) > 300_000_000: 
                 probe_data = ffmpeg.probe(file)
                 audio_stream = next((s for s in probe_data['streams'] if s['codec_type'] == 'audio'), None)
                 audio_bitrate = float(audio_stream.get('bit_rate', 0)) if audio_stream else 0
                 if audio_bitrate > 128_000:
                    input_file = ffmpeg.input(file)
                    ffmpeg.output(input_file, file_adapt, **{'c:v': 'libvpx-vp9', 'c:a': 'libopus', 'b:a': 128_000}).overwrite_output().run()
                    os.replace(file_adapt, file)
         if os.path.getsize(file) > 300_000_000: 
                 probe_data = ffmpeg.probe(file)
                 video_stream = next((s for s in probe_data['streams'] if s['codec_type'] == 'video'), None)
                 video_bitrate = float(video_stream.get('bit_rate', 0)) if video_stream else 0
                 if video_bitrate > 2_500_000:
                    input_file = ffmpeg.input(file)
                    ffmpeg.output(input_file, file_adapt, **{'c:v': 'libvpx-vp9', 'c:a': 'libopus', 'b:v': 2_500_000}).overwrite_output().run()
                    os.replace(file_adapt, file)
         media = file
         dims = None
    else:
        raise Exception(f"Unknown media extension: {image_url}")
    image_page_url = "https://en.wikipedia.org/wiki/Template:POTD/" + day_isoformat
    page_response = requests.get(image_page_url, headers = USER_AGENT, timeout=30)
    page_response.raise_for_status()
    soup = BeautifulSoup(page_response.text, 'html.parser')
    body_text = soup.body.find('div', attrs = {'class':'mw-body-content'}).text
    credit_line = body_text.partition("credit")[2]
    credits = credit_line.partition("\n")[0]
    tot_alt_text = re.sub(r'\s+', ' ', body_text.partition("credit")[0]).strip()
    img_type = tot_alt_text.rsplit('.',1)[1].lower()
    if file_type_movie:
        cleaned_alt_text = tot_alt_text.rsplit(' ',1)[0]
        alt_text = f"{cleaned_alt_text} Type: {img_type}. Credits{credits}."
    else:
        cleaned_alt_text = tot_alt_text.rsplit('.',1)[0]
        marker = "> Picture of the day "
        index_text = cleaned_alt_text.find(marker)
        cleaned_alt_text = cleaned_alt_text[index_text + len(marker):]
        alt_text = f"{cleaned_alt_text}. Type: {img_type}. Credits{credits}."
    if extension == "webm":
        link = soup.select_one('div[style^="padding-top"] i b a')
        title = link.get_text(strip = True) if link else ""
    else:
        description_text = soup.body.find('a', attrs = {'class':'mw-file-description'})
        title = description_text.get("title") if description_text else ""
    return media, title, alt_text, credits, img_type, file_type_movie, movie_cut, image_url, extension, dims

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

def parse_url_link_wikipedia(text, image_url):
    spans = []
    url_regex = rb"original on (Wikipedia)\.$"
    text_bytes = text.encode("UTF-8")
    for url in re.finditer(url_regex, text_bytes):
        spans.append({
            "start": url.start(1),
            "end": url.end(1),
            "url": image_url
            })
    return spans

def parse_facets(text, image_url):
    facets = []
    mention = b"@wikipedia.org"
    start = text.encode("UTF-8").find(mention)
    if start != -1:
        facets.append({
            "index": {"byteStart": start, "byteEnd": start + len(mention)},
            "features": [{"$type": "app.bsky.richtext.facet#mention", "did": WIKIPEDIA_DID}]
            })
    for url in parse_url_link_wikipedia(text, image_url):
        facets.append({
            "index": {"byteStart": url["start"], "byteEnd": url["end"]},
            "features": [{"$type": "app.bsky.richtext.facet#link", "uri": url["url"]}]
            })
    return facets

def create_post(text, wikipedia_data, session_data, facets):
    media = wikipedia_data[0]
    alt = wikipedia_data[2]
    file_type_movie = wikipedia_data[5]
    did, accessJwt = session_data
    extension = wikipedia_data[8]
    if not file_type_movie:
        width, height = wikipedia_data[9]
        resp = requests.post(
            "https://bsky.social/xrpc/com.atproto.repo.uploadBlob",
            headers={
                "Content-Type": "image/jpeg",
                "Authorization": "Bearer " + accessJwt,
            },
            data = media,
            timeout=30,
            )
        resp.raise_for_status()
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
                "Authorization": "Bearer " + accessJwt},
            timeout=30
        )
        resp.raise_for_status()
        with open(media, "rb") as video_file:
            resp = requests.post(
                "https://video.bsky.app/xrpc/app.bsky.video.uploadVideo",
                params = {
                    "did": did,
                    "name": f"video.{extension}",
                },
                headers = {
                    "Authorization": f"Bearer {resp.json()['token']}",
                    "Content-Type": "video/webm" if extension == "webm" else "image/gif",
                    "Content-Length": str(os.path.getsize(media)),
                    },
                data = video_file,
                timeout=300)
        resp.raise_for_status()
        job_status = resp.json()
        job_id = job_status["jobId"]
        for attempt in range(120):
            time.sleep(5)
            status_response = requests.get(
                "https://video.bsky.app/xrpc/app.bsky.video.getJobStatus",
                params={"jobId": job_id}, timeout=30)
            status_response.raise_for_status()
            status = status_response.json()["jobStatus"]
            if status.get("state") == "JOB_STATE_FAILED":
                print("Video processing failed:", status.get("error"), status.get("message"))
                sys.exit(1)
            blob = status.get("blob")
            if blob:
                break
        else:
            print("Video processing timed out after 10 minutes")
            sys.exit(1)
        probe = ffmpeg.probe(media)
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
                "presentation": "default" if extension == "webm" else "gif",
                "aspectRatio": aspect_ratio,
                "alt": alt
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
        },
        timeout=30)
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
    try:
        date_data = date_of_interest()
        wiki_data = get_wikipedia_data(date_data)
        session_data = bsky_login_session(BLUESKY_HANDLE, BLUESKY_PASSWORD)
        text = text_of_message(date_data, wiki_data)
        facets = parse_facets(text, wiki_data[7])
        create_post(text, wiki_data, session_data, facets)
    finally:
        for path in glob.glob("feat_video*"):
            os.remove(path)

def main():
    workflow()
    
if __name__ == "__main__":
    main()