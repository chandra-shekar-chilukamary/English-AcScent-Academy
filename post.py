import asyncio
import csv
import os
import re
import textwrap

import edge_tts
from PIL import Image, ImageDraw, ImageFont
from moviepy.editor import AudioFileClip, ImageClip, concatenate_videoclips

VOICE = "en-GB-RyanNeural"
W, H = 1080, 1920
FONT_PATH = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
BRAND = "English AcScent Academy"
OUT = "out"
CSV_FILE = "lessons.csv"


def load_font(size):
    try:
        return ImageFont.truetype(FONT_PATH, size)
    except OSError:
        return ImageFont.load_default()


def make_slide(text, path):
    img = Image.new("RGB", (W, H), (15, 32, 68))
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, W, 16], fill=(255, 193, 7))

    brand_font = load_font(48)
    bw = d.textlength(BRAND, font=brand_font)
    d.text(((W - bw) / 2, 140), BRAND, font=brand_font, fill=(255, 193, 7))

    font = load_font(72)
    lines = textwrap.wrap(text, 18)
    line_h = 110
    y = (H - line_h * len(lines)) / 2
    for line in lines:
        lw = d.textlength(line, font=font)
        d.text(((W - lw) / 2, y), line, font=font, fill=(255, 255, 255))
        y += line_h

    foot_font = load_font(40)
    foot = "Follow for daily accent tips"
    fw = d.textlength(foot, font=foot_font)
    d.text(((W - fw) / 2, H - 200), foot, font=foot_font, fill=(180, 190, 210))
    img.save(path)


async def build(lesson):
    os.makedirs(OUT, exist_ok=True)
    parts = [s for s in re.split(r"(?<=[.!?])\s+", lesson["script"].strip()) if s]
    sentences = [lesson["title"]] + parts
    clips = []
    for i, sentence in enumerate(sentences):
        mp3 = f"{OUT}/s{i}.mp3"
        png = f"{OUT}/s{i}.png"
        await edge_tts.Communicate(sentence, VOICE, rate="-5%").save(mp3)
        make_slide(sentence, png)
        audio = AudioFileClip(mp3)
        clip = ImageClip(png).set_duration(audio.duration + 0.4).set_audio(audio)
        clips.append(clip)
    video = concatenate_videoclips(clips, method="compose")
    video.write_videofile(
        f"{OUT}/video.mp4", fps=24, codec="libx264", audio_codec="aac"
    )


def upload_youtube(lesson):
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build as yt_build
    from googleapiclient.http import MediaFileUpload

    creds = Credentials(
        None,
        refresh_token=os.environ["YT_REFRESH_TOKEN"],
        token_uri="https://oauth2.googleapis.com/token",
        client_id=os.environ["YT_CLIENT_ID"],
        client_secret=os.environ["YT_CLIENT_SECRET"],
        scopes=["https://www.googleapis.com/auth/youtube.upload"],
    )
    creds.refresh(Request())
    youtube = yt_build("youtube", "v3", credentials=creds)

    tags = [t.strip() for t in lesson["tags"].split(";") if t.strip()]
    hashtags = " ".join("#" + t.replace(" ", "") for t in tags[:4])
    body = {
        "snippet": {
            "title": f"{lesson['title']} #Shorts"[:100],
            "description": f"{lesson['description']}\n\n{hashtags} #Shorts",
            "tags": tags,
            "categoryId": "27",
        },
        "status": {"privacyStatus": "public", "selfDeclaredMadeForKids": False},
    }
    media = MediaFileUpload(f"{OUT}/video.mp4", mimetype="video/mp4", resumable=True)
    request = youtube.videos().insert(part="snippet,status", body=body, media_body=media)
    response = None
    while response is None:
        _, response = request.next_chunk()
    return response["id"]


def main():
    with open(CSV_FILE, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        fields = reader.fieldnames
        rows = list(reader)

    lesson = next((r for r in rows if (r.get("posted") or "").strip().lower() != "yes"), None)
    if lesson is None:
        print("No lessons left. Add more rows to lessons.csv.")
        return

    print("Lesson:", lesson["title"])
    asyncio.run(build(lesson))

    keys = ["YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN"]
    if not all(os.environ.get(k) for k in keys):
        print("YouTube secrets missing: video built, upload skipped.")
        return

    video_id = upload_youtube(lesson)
    print("Uploaded: https://youtu.be/" + video_id)

    lesson["posted"] = "yes"
    with open(CSV_FILE, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    main()