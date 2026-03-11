# -*- coding: utf-8 -*-

import requests
from datetime import date, timedelta, datetime, timezone
import re 
import os
from typing import Dict, List
from bs4 import BeautifulSoup
from PIL import Image
import ffmpeg
import cairosvg
from io import BytesIO
import time
from zoneinfo import ZoneInfo
import glob

BLUESKY_HANDLE = os.getenv("BLUESKY_HANDLE")
BLUESKY_PASSWORD = os.getenv("BLUESKY_PASSWORD")
USER_AGENT = {"User-agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/139.0.0.0 Safari/537.36"}

#Define a function that logs into bluesky, return the access token
def bsky_login_session(handle: str, password: str) -> Dict:
    resp = requests.post(
        "https://bsky.social/xrpc/com.atproto.server.createSession",
        json={"identifier": handle, "password": password})
    return(resp.json()["did"], resp.json()["accessJwt"])

#Define function to get the date in the printable form needed
def date_of_interest():
    today = date.today() - timedelta(0)
    return today.strftime('%A %-e %B %Y'), today.strftime('%Y'), today.strftime('%m'), today.strftime('%d')

# Detect if URL is image
def is_image_url(url):
    ext = os.path.splitext(url.split('?')[0])[1].lower()
    return ext in {'.jpg', '.png', '.svg', '.webp', '.tiff', '.jpeg'}
    
#Define the function that returns the wikipedia data needed for the post
def get_wikipedia_data():
   file_type_movie = False
   movie_cut = False
   current_year, current_month, current_day = date_of_interest()[1:4]
   day_isoformat = "{}-{}-{}".format(current_year, current_month, current_day)
   params = {
       "action": "query",
       "format": "json",
       "formatversion": "2",
       "prop": "images",
       "titles": "Template:POTD/" + day_isoformat
       }
   resp = requests.Session().get(url = "https://en.wikipedia.org/w/api.php", params=params, headers = USER_AGENT)
   filename = resp.json()["query"]["pages"][0]["images"][0]["title"]
   extension = os.path.splitext(filename.split(":", 1)[1].strip())[1][1:]
   params = {
       "action": "query",
       "format": "json",
       "prop": "imageinfo",
       "iiprop": "url",
       "titles": filename
       }
   resp = requests.Session().get(url = "https://en.wikipedia.org/w/api.php", params=params, headers = USER_AGENT, allow_redirects=True)
   page = next(iter(resp.json()["query"]["pages"].values()))
   image_info = page["imageinfo"][0]
   image_url = image_info["url"]
   image_page_url = "https://en.wikipedia.org/wiki/Template:POTD/" + day_isoformat
   output_filename = "feat_picture_resized.jpg"
   quality_counter = 100
   new_width = 2000
     
   if is_image_url(image_url):
       if "svg" in extension:
            response = requests.get(image_url, stream=True, headers = USER_AGENT)
            png_data = cairosvg.svg2png(bytestring=response.content)
            image = Image.open(BytesIO(png_data))
            ratio = image.width / image.height
            new_height = int(new_width / ratio)
            image = image.resize((new_width, new_height))
            if image.mode in ("RGBA", "LA"):
                bg = Image.new("RGB", image.size, (255, 255, 255))
                bg.paste(image, mask=image.split()[-1])
                image = bg
            image.save(output_filename, optimize=True, quality=quality_counter)
            while os.path.getsize(output_filename) > 1_000_000: 
                quality_counter -= 1
                image.save(output_filename, optimize=True, quality = quality_counter)
            
       else:
            with open(output_filename, "wb") as file:
                response = requests.get(image_url, stream=True, headers = USER_AGENT)
                file.write(response.content)
            image = Image.open(output_filename)
            width, height = image.size
            ratio = width / height
            new_height = int(new_width / ratio)
            resized_image = image.resize((new_width, new_height))
            resized_image.save(output_filename, optimize=True, quality=quality_counter)
            while os.path.getsize(output_filename) > 1_000_000:
                quality_counter -= 1
                resized_image.save(output_filename, optimize=True, quality=quality_counter)
        
       final_path = os.path.join(os.getcwd(), output_filename)
       page_response = requests.get(image_page_url, headers=USER_AGENT)
       soup = BeautifulSoup(page_response.text, 'html.parser')
       body_text = soup.body.find('div', attrs={'class':'mw-body-content'}).text
       credit_line = body_text.partition("credit")[2]
       credits = credit_line.partition("\n")[0]
       tot_alt_text = re.sub(r'\s+', ' ', body_text.partition("credit")[0]).strip()
       cleaned_alt_text = tot_alt_text.rsplit(' ',1)[0]
       img_type = tot_alt_text.rsplit(' ',1)[1].lower()
       alt_text = f"{cleaned_alt_text} Type: {img_type}. Credits: {credits}."
       description_text = soup.body.find('a', attrs={'class':'mw-file-description'})
       if description_text:
           title = description_text.get("title")
       else:
           title = ""
        
   elif image_url.lower().endswith(".webm") or image_url.lower().endswith(".gif"):
        file_type_movie = True
        max_bytes = 25 * 5 * 1024 * 1024  

        headers = {
            **USER_AGENT,
            "Range": f"bytes=0-{max_bytes}"
            }

        response = requests.get(image_url, headers=headers, stream=True)
        file = f"feat_video.{extension}"
        file_adapt = f"feat_video_adapt.{extension}"
        with open(file, "wb") as f:
            for chunk in response.iter_content(chunk_size=8192):
                f.write(chunk)
        
        probe = ffmpeg.probe(file)
        duration_seconds = float(probe['format']['duration'])
        
        if duration_seconds > 180:
            movie_cut = True
            input_file = ffmpeg.input(file, ss="00:00:00", to="00:03:00")
            output_file = ffmpeg.output(input_file, file_adapt, acodec='copy',vcodec='copy')
            output_file.run(overwrite_output=True)
            probe = ffmpeg.probe(file_adapt)
            duration_seconds = float(probe['format']['duration'])
            os.replace(file_adapt, file)
        if os.path.getsize(file) > 100_000_000: 
            probe = ffmpeg.probe(file)
            video_stream = next((stream for stream in probe['streams'] if stream['codec_type'] == 'video'), None)
            width = int(video_stream['width'])
            height = int(video_stream['height'])
            if width > 720: 
                input_file = ffmpeg.input(file)
                ffmpeg.input(file).filter("scale", 720, -1).output(file_adapt).run()
                os.replace(file_adapt, file)
        
        if os.path.getsize(file) > 100_000_000: 
            probe = ffmpeg.probe(file)
            audio_bitrate = float(next((s for s in probe['streams'] if s['codec_type'] == 'audio'), None)['bit_rate'])
            if audio_bitrate > 128_000:
                input = ffmpeg.input(file)
                ffmpeg.output(input, file_adapt, **{'c:v': 'libvpx-vp9', 'c:a': 'libopus', 'b:a': 128_000}).overwrite_output().run()
                os.replace(file_adapt, file)
        
        if os.path.getsize(file) > 100_000_000: 
            probe = ffmpeg.probe(file)
            video_bitrate = float(next((s for s in probe['streams'] if s['codec_type'] == 'video'), None)['bit_rate'])
            if video_bitrate > 2_500_000:
                input = ffmpeg.input(file)
                ffmpeg.output(input, file_adapt, **{'c:v': 'libvpx-vp9', 'c:a': 'libopus', 'b:v': 2_500_000}).overwrite_output().run()
                os.replace(file_adapt, file)
                
        final_path = os.getcwd() + f"/{file}"
        response = requests.get(image_page_url, headers = USER_AGENT)
        soup = BeautifulSoup(response.text, 'html.parser')
        body_text = soup.body.find('div', attrs={'class':'mw-body-content'}).text
        credit_line = body_text.partition("credit")[2]
        credits = credit_line.partition("\n")[0]
        tot_alt_text = re.sub(r'\s+', ' ', body_text.partition("credit")[0]).strip()
        cleaned_alt_text = tot_alt_text.rsplit(' ',1)[0]
        img_type = tot_alt_text.rsplit('.',1)[1].lower()
        alt_text = cleaned_alt_text + " Type: " + img_type + ". Credits" + credits + "."
        
        if extension == "webm":
            link = soup.select_one('div[style^="padding-top"] i b a')
            if link:
                title = link.get_text(strip=True)
            else:
                title = ""      

        elif extension == "gif":
                   description_text = soup.body.find('a', attrs={'class':'mw-file-description'})
                   if description_text:
                       title = description_text.get("title")
                   else:
                       title = ""
        else:
            raise Exception("Error in video extraction code")
                
        print("FILE SIZE")
        print(os.path.getsize(file))
                   
   else:
        raise Exception("Unknown media extension")
                
   return(final_path, title, alt_text, credits, img_type, file_type_movie, movie_cut, image_url)

#Define seperate get_url to shorten script
def get_wikipedia_url():
   year, month, day = date_of_interest()[1:4]
   day_isoformat = f"{year}-{month}-{day}"
   params = {
       "action": "query",
       "format": "json",
       "formatversion": "2",
       "prop": "images",
       "titles": "Template:POTD/" + day_isoformat
       }
   resp = requests.Session().get(url = "https://en.wikipedia.org/w/api.php", params=params, headers = USER_AGENT)
   filename = resp.json()["query"]["pages"][0]["images"][0]["title"]
   params = {
       "action": "query",
       "format": "json",
       "prop": "imageinfo",
       "iiprop": "url",
       "titles": filename
       }
   resp = requests.Session().get(url = "https://en.wikipedia.org/w/api.php", params=params, headers = USER_AGENT)
   resp_data = resp.json()
   page = next(iter(resp_data["query"]["pages"].values()))
   image_url = page["imageinfo"][0]["url"]
   return image_url

#Define the text of the post
def text_of_message():
   date_it = date_of_interest()[0]
   wikipedia_data = get_wikipedia_data()
   title = wikipedia_data[1]
   credits = wikipedia_data[3]
   movie_cut = wikipedia_data[6]
   if not movie_cut:
       print_message = f"""The Picture of the Day of {date_it} on @wikipedia.org is: {title}.\n\nCredits{credits}."""
   elif movie_cut:
       print_message = f"""The Picture of the Day of {date_it} on @wikipedia.org is: {title}.\n\nCredits{credits}.\n\nThis is a snippet, view the full length original on Wikipedia."""
   
   print_message = re.sub(r'\n{3,}', '\n\n', print_message)
   return(print_message)

#Define function to parse mentions in the message text into facets
def parse_mentions(text: str) -> List[Dict]:
    spans = []
    mention_regex = rb"[$|\W](@([a-zA-Z0-9]([a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?\.)+[a-zA-Z]([a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?)"
    text_bytes = text.encode("UTF-8")
    for m in re.finditer(mention_regex, text_bytes):
        spans.append({
                "start": m.start(1),
                "end": m.end(1),
                "handle": m.group(1)[1:].decode("UTF-8"),
            })
    return spans

#Define function to parse URLs in the message text into facets
def parse_urls(text: str) -> List[Dict]:
    spans = []
    url_regex = rb"[$|\W](https?:\/\/(www\.)?[-a-zA-Z0-9@:%._\+~#=]{1,256}\.[a-zA-Z0-9()]{1,6}\b([-a-zA-Z0-9()@:%_\+.~#?&//=]*[-a-zA-Z0-9@%_\+~#//=])?)"
    text_bytes = text.encode("UTF-8")
    for m in re.finditer(url_regex, text_bytes):
        spans.append({
                "start": m.start(1),
                "end": m.end(1),
                "url": m.group(1).decode("UTF-8"),
            })
    return spans

#Define function to parse URLs in the message text into facets
def parse_url_link_wikipedia(text: str) -> List[Dict]:
    spans = []
    image_url = get_wikipedia_url()
    url_regex = rb"original on Wikipedia\.$"
    text_bytes = text.encode("UTF-8")
    for m in re.finditer(url_regex, text_bytes):
        spans.append({
                "start": m.start(0)+12,
                "end": m.end(0)-1,
                "url": image_url,
            })
    return spans

#Define function to turn facets into bluesky objects text and return list of bluesky objects
def parse_facets(text: str) -> List[Dict]:
    facets = []
    for m in parse_mentions(text):
        resp = requests.get(
            "https://bsky.social/xrpc/com.atproto.identity.resolveHandle",
            params={"handle": m["handle"]},)
        if resp.status_code == 400:
            continue
        facets.append({
                "index": {"byteStart": m["start"],"byteEnd": m["end"]},
                "features": [{"$type": "app.bsky.richtext.facet#mention", "did": resp.json()["did"]}]
            })
    for u in parse_urls(text):
        facets.append({
                "index": {"byteStart": u["start"], "byteEnd": u["end"]},
                "features": [{"$type": "app.bsky.richtext.facet#link","uri": u["url"]}]
            })
    for w in parse_url_link_wikipedia(text):
        facets.append({
                "index": {"byteStart": w["start"],"byteEnd": w["end"]},
                "features": [{"$type": "app.bsky.richtext.facet#link","uri": w["url"]}]
            })
    return facets

#Create the post
def create_post(text: str, wikipedia_data):
    image_path = wikipedia_data[0]
    alt = wikipedia_data[2]
    file_type_movie = wikipedia_data[5]
    session = bsky_login_session(BLUESKY_HANDLE, BLUESKY_PASSWORD)
        
    if not file_type_movie:
        width, height = Image.open(image_path).size
        with open(image_path, "rb") as file:
            img_bytes = file.read()
        resp = requests.post(
            "https://bsky.social/xrpc/com.atproto.repo.uploadBlob",
            headers={
                "Content-Type": "image/jpg",
                "Authorization": "Bearer " + session[1],
            },
            data=img_bytes,
            ) 
        post = {
            "$type": "app.bsky.feed.post",
            "text": text,
            "createdAt": datetime.now(ZoneInfo("Europe/Zurich")).isoformat(),
            "langs": ["en-US"]}
        post["embed"] = {
            "$type": "app.bsky.embed.images",
            "images": [{
                "alt": alt,
                "image": resp.json()["blob"],
                "aspectRatio": {
                    "width": width,
                    "height": height}
                }],
            }

    else:
        resp = requests.get(
            "https://bsky.social/xrpc/com.atproto.server.getServiceAuth",
            params={
                "aud": "did:web:amanita.us-east.host.bsky.network",
                "lxm": "com.atproto.repo.uploadBlob",
                "exp": int(time.time() + 60 * 30)
            },
            headers={
                "Authorization": "Bearer " + session[1]}
        )
        resp = requests.post(
            "https://video.bsky.app/xrpc/app.bsky.video.uploadVideo",
            params={
                "did": session[0],
                "name": glob.glob("feat_video.*"),
            },
            headers={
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
                params={"jobId": job_status["jobId"]}
                )
            status_response.raise_for_status()
            status = status_response.json()['jobStatus']    
            if status.get('blob'):
                blob = status['blob']
                break
            time.sleep(1)
        
        probe = ffmpeg.probe(image_path)
        video_stream = next((s for s in probe['streams'] if s['codec_type'] == 'video'), None)
        if video_stream:
            width = int(video_stream['width'])
            height = int(video_stream['height'])
            aspect_ratio = {"width": width, "height": height}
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
        
    facets = parse_facets(post["text"])
    if facets:
        post["facets"] = facets
        
    resp = requests.post(
        "https://bsky.social/xrpc/com.atproto.repo.createRecord",
        headers={"Authorization": "Bearer " + session[1]},
        json={
            "repo": session[0],
            "collection": "app.bsky.feed.post",
            "record": post,
        })
    
    try:    
        resp.raise_for_status()
        
    except requests.exceptions.HTTPError as e:
        print("Status code:", e.response.status_code)
        print("Response headers:", e.response.headers)
        print("Response body:", e.response.text)

def main():
    create_post(text_of_message(), get_wikipedia_data())
