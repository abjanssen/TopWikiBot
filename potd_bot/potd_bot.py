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

BLUESKY_HANDLE = os.getenv("BLUESKY_HANDLE")
BLUESKY_PASSWORD = os.getenv("BLUESKY_PASSWORD")
USER_AGENT = {"User-agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/139.0.0.0 Safari/537.36"}

#Define a function that logs into bluesky, return the access token
def bsky_login_session(handle: str, password: str) -> Dict:
    resp = requests.post(
        "https://bsky.social/xrpc/com.atproto.server.createSession",
        json={"identifier": handle, "password": password})
    resp.raise_for_status()
    resp_data = resp.json()
    return(resp_data["did"], resp_data["accessJwt"])

#Define function to get the date in the printable form needed
def date_of_interest():
    today = date.today() - timedelta(21)
    year = today.strftime("%Y")
    month = today.strftime("%m")
    day = today.strftime("%d")
    day_nonzero = today.strftime("%-e")
    specified_date = datetime(int(year), int(month), int(day))
    day_name = specified_date.strftime('%A')
    month_name = specified_date.strftime('%B')
    print_date = """{} {} {} {}""".format(day_name, day_nonzero, month_name, year)
    return(print_date, year, month, day)

# Detect if URL is image
def is_image_url(url):
    try:
        r = requests.head(url, allow_redirects=True, headers = USER_AGENT)
        content_type = r.headers.get('Content-Type', '')
        return content_type.startswith('image/')
    except requests.RequestException:
        return False
    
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
   resp_data = resp.json() 
   filename = resp_data["query"]["pages"][0]["images"][0]["title"]
   filename_short = filename.split(":", 1)[1].strip()
   extension = os.path.splitext(filename_short)[1][1:]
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
   image_info = page["imageinfo"][0]
   image_url = image_info["url"]
   image_page_url = "https://en.wikipedia.org/wiki/Template:POTD/" + day_isoformat
   output_filename = "feat_picture_resized.jpg"
   quality_counter = 100
        
   if is_image_url(image_url):
       
       if "svg" in extension:
            response = requests.get(image_url, stream=True, headers = USER_AGENT)
            png_data = cairosvg.svg2png(bytestring=response.content)
            image = Image.open(BytesIO(png_data))
            new_width = 2000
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
            new_width = 2000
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
           None
        
   elif image_url.lower().endswith(".webm"):
        file_type_movie = True
        max_bytes = 25 * 5 * 1024 * 1024  

        headers = {
            **USER_AGENT,
            "Range": f"bytes=0-{max_bytes}"
            }

        response = requests.get(image_url, headers=headers, stream=True)

        with open("feat_video.webm", "wb") as file:
            for chunk in response.iter_content(chunk_size=8192):
                file.write(chunk)
        
        print(1)
        probe = ffmpeg.probe("feat_video.webm")
        print(2)
        duration_seconds = float(probe['format']['duration'])
        if duration_seconds > 180:
            movie_cut = True
            input_file = ffmpeg.input("feat_video.webm", ss="00:00:00", to="00:03:00")
            output_file = ffmpeg.output(input_file, "feat_video_adapt.webm", acodec='copy',vcodec='copy')
            output_file.run(overwrite_output=True)
            probe = ffmpeg.probe("feat_video_adapt.webm")
            duration_seconds = float(probe['format']['duration'])
            os.replace("feat_video_adapt.webm", "feat_video.webm")
        print(3)
        if os.path.getsize("feat_video.webm") > 100_000_000: 
            probe = ffmpeg.probe("feat_video.webm")
            video_stream = next((stream for stream in probe['streams'] if stream['codec_type'] == 'video'), None)
            width = int(video_stream['width'])
            height = int(video_stream['height'])
            if width > 720: 
                input_file = ffmpeg.input("feat_video.webm")
                ffmpeg.input("feat_video.webm").filter("scale", 720, -1).output("feat_video_adapt.webm").run()
                os.replace("feat_video_adapt.webm", "feat_video.webm")
        else:
            pass
        print(4)        
        if os.path.getsize("feat_video.webm") > 100_000_000: 
            probe = ffmpeg.probe("feat_video.webm")
            audio_bitrate = float(next((s for s in probe['streams'] if s['codec_type'] == 'audio'), None)['bit_rate'])
            if audio_bitrate > 128_000:
                input = ffmpeg.input("feat_video.webm")
                ffmpeg.output(input, "feat_video_adapt.webm", **{'c:v': 'libvpx-vp9', 'c:a': 'libopus', 'b:a': 128_000}).overwrite_output().run()
                os.replace("feat_video_adapt.webm", "feat_video.webm")
        else:
            pass
        
        if os.path.getsize("feat_video.webm") > 100_000_000: 
            probe = ffmpeg.probe("feat_video.webm")
            video_bitrate = float(next((s for s in probe['streams'] if s['codec_type'] == 'video'), None)['bit_rate'])
            if video_bitrate > 2_500_000:
                input = ffmpeg.input("feat_video.webm")
                ffmpeg.output(input, "feat_video_adapt.webm", **{'c:v': 'libvpx-vp9', 'c:a': 'libopus', 'b:v': 2_500_000}).overwrite_output().run()
                os.replace("feat_video_adapt.webm", "feat_video.webm")
        else:
            pass
                
        final_path = os.getcwd() + "/feat_video.webm"
        response = requests.get(image_page_url, headers = USER_AGENT)
        soup = BeautifulSoup(response.text, 'html.parser')
        body_text = soup.body.find('div', attrs={'class':'mw-body-content'}).text
        credit_line = body_text.partition("credit")[2]
        credits = credit_line.partition("\n")[0]
        tot_alt_text = re.sub(r'\s+', ' ', body_text.partition("credit")[0]).strip()
        cleaned_alt_text = tot_alt_text.rsplit(' ',1)[0]
        img_type = tot_alt_text.rsplit('.',1)[1].lower()
        alt_text = cleaned_alt_text + " Type: " + img_type + ". Credits" + credits + "."
        link = soup.select_one('div[style^="padding-top"] i b a')
        title = link.get_text(strip=True)        
   else:
        pass        

   return(final_path, title, alt_text, credits, img_type, file_type_movie, movie_cut, image_url)

#Define seperate get_url to shorten script
def get_wikipedia_url():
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
   resp_data = resp.json() 
   filename = resp_data["query"]["pages"][0]["images"][0]["title"]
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
   image_info = page["imageinfo"][0]
   image_url = image_info["url"]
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
   return(print_message)

#Define function to parse mentions in the message text into facets
def parse_mentions(text: str) -> List[Dict]:
    spans = []
    mention_regex = rb"[$|\W](@([a-zA-Z0-9]([a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?\.)+[a-zA-Z]([a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?)"
    text_bytes = text.encode("UTF-8")
    for m in re.finditer(mention_regex, text_bytes):
        spans.append(
            {
                "start": m.start(1),
                "end": m.end(1),
                "handle": m.group(1)[1:].decode("UTF-8"),
            }
        )
    return spans

#Define function to parse URLs in the message text into facets
def parse_urls(text: str) -> List[Dict]:
    spans = []
    url_regex = rb"[$|\W](https?:\/\/(www\.)?[-a-zA-Z0-9@:%._\+~#=]{1,256}\.[a-zA-Z0-9()]{1,6}\b([-a-zA-Z0-9()@:%_\+.~#?&//=]*[-a-zA-Z0-9@%_\+~#//=])?)"
    text_bytes = text.encode("UTF-8")
    for m in re.finditer(url_regex, text_bytes):
        spans.append(
            {
                "start": m.start(1),
                "end": m.end(1),
                "url": m.group(1).decode("UTF-8"),
            }
        )
    return spans

#Define function to parse URLs in the message text into facets
def parse_url_link_wikipedia(text: str) -> List[Dict]:
    spans = []
    image_url = get_wikipedia_url()
    url_regex = rb"original on Wikipedia\.$"
    text_bytes = text.encode("UTF-8")
    for m in re.finditer(url_regex, text_bytes):
        spans.append(
            {
                "start": m.start(0)+12,
                "end": m.end(0)-1,
                "url": image_url,
            }
        )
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
        did = resp.json()["did"]
        facets.append(
            {
                "index": {
                    "byteStart": m["start"],
                    "byteEnd": m["end"],
                },
                "features": [{"$type": "app.bsky.richtext.facet#mention", "did": did}],
            }
        )
    for u in parse_urls(text):
        facets.append(
            {
                "index": {
                    "byteStart": u["start"],
                    "byteEnd": u["end"],
                },
                "features": [
                    {
                        "$type": "app.bsky.richtext.facet#link",
                        "uri": u["url"],
                    }
                ],
            }
        )
    for w in parse_url_link_wikipedia(text):
        facets.append(
            {
                "index": {
                    "byteStart": w["start"],
                    "byteEnd": w["end"],
                },
                "features": [
                    {
                        "$type": "app.bsky.richtext.facet#link",
                        "uri": w["url"],
                    }
                ],
            }
        )
    return facets

#Create the post
def create_post(text: str, wikipedia_data):
    image_path = wikipedia_data[0]
    alt = wikipedia_data[2]
    file_type_movie = wikipedia_data[5]
    session = bsky_login_session(BLUESKY_HANDLE, BLUESKY_PASSWORD)
    now = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    language = "en-US"
        
    if not file_type_movie:
        with Image.open(image_path) as file:
            width, height = file.size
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
        resp.raise_for_status()
        blob = resp.json()["blob"]
        post = {
            "$type": "app.bsky.feed.post",
            "text": text,
            "createdAt": now,
            "langs": [language],}
        post["embed"] = {
            "$type": "app.bsky.embed.images",
            "images": [{
                "alt": alt,
                "image": blob,
                "aspectRatio": {
                    "width": width,
                    "height": height
                }
            }],
            }

    else:
        print("CODE5")
        resp = requests.get(
            "https://bsky.social/xrpc/com.atproto.server.getServiceAuth",
            params={
                "aud": "did:web:amanita.us-east.host.bsky.network",
                "lxm": "com.atproto.repo.uploadBlob",
                "exp": int(time.time() + 60 * 30)
            },
            headers={
                "Authorization": f"Bearer " + session[1]     }
        )
        request_token = resp.json()["token"]
        file_size =  os.path.getsize(image_path)
        
        print("CODE6")
        resp = requests.post(
            "https://video.bsky.app/xrpc/app.bsky.video.uploadVideo",
            params={
                "did": session[0],
                "name": "feat_video.webm",
            },
            headers={
                "Authorization": f"Bearer {request_token}",
                "Content-Type": "video/webm",
                "Content-Length": str(file_size),
                },
            data = open(image_path, "rb")
        )
        resp.json()
        resp.raise_for_status()
        print("CODE7")
        job_status = resp.json()
        blob = job_status.get("blob")
        job_id = job_status["jobId"]
                
        while not blob:
            status_response = requests.get(
                "https://video.bsky.app/xrpc/app.bsky.video.getJobStatus",
                params={"jobId": job_id}
                )
            status_response.raise_for_status()
    
            status = status_response.json()['jobStatus']
            print(f"Status: {status['state']} {status.get('progress', '')}")
    
            if status.get('blob'):
                blob = status['blob']
                blob
                break

            time.sleep(1)
        print(8)
        probe = ffmpeg.probe(image_path)
        print(9)
        video_stream = next((s for s in probe['streams'] if s['codec_type'] == 'video'), None)
        if video_stream:
            width = int(video_stream['width'])
            height = int(video_stream['height'])
            aspect_ratio = {"width": width, "height": height}
        else:
            aspect_ratio = {"width": 1920, "height": 1080}  
            
        # blob = resp.json()["blob"]
        post = {
            "$type": "app.bsky.feed.post",
            "text": text,
            "createdAt": now,
            "langs": [language],
            }
        post["embed"] = {
            "$type": "app.bsky.embed.video",
            "video": blob,
            "aspectRatio": aspect_ratio,
            }
        

    if len(text) > 0:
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
        },
    )
    
    try:    
        resp.raise_for_status()
        
    except requests.exceptions.HTTPError as e:
        print("Status code:", e.response.status_code)
        print("Response headers:", e.response.headers)
        print("Response body:", e.response.text)

def main():
    create_post(text_of_message(), get_wikipedia_data())
    
