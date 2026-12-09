# Finds YouTube videos about a book or product, with the YouTube Data API.
#
# Setting (in .env and on Render):
#   YOUTUBE_API_KEY   a Google Cloud API key with "YouTube Data API v3"
#                     enabled (console.cloud.google.com -> APIs & Services)
# Without it, no videos are looked up and the pages simply don't show any.
#
# Quota: Google gives 10,000 units a day, and ONE search costs 100 units,
# so about 100 searches a day. That's why hello.py saves each search's
# results in the database and reuses them for 30 days.

import html
import json
import os
import re
from urllib.parse import urlencode

import urllib3

SEARCH_URL = "https://www.googleapis.com/youtube/v3/search"
http = urllib3.PoolManager()

# A YouTube video id is 11 letters, digits, "-" or "_", such as dQw4w9WgXcQ.
# Checked before saving, so nothing else can end up in a video address.
VIDEO_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")


class YouTubeError(Exception):
    """YouTube couldn't be asked, or said no (bad key, quota used up...)."""


def youtube_enabled():
    return bool(os.environ.get("YOUTUBE_API_KEY", "").strip())


def search_videos(query, how_many=3):
    """Search YouTube and return up to how_many videos as dictionaries:
        {"id": "dQw4w9WgXcQ", "title": "...", "channel": "...",
         "thumbnail": "https://i.ytimg.com/..."}
    Raises YouTubeError if it can't."""
    params = {
        "part": "snippet",            # titles, channel names, pictures
        "q": query,
        "type": "video",              # no channels or playlists
        "maxResults": how_many,
        "videoEmbeddable": "true",    # only videos allowed on other sites
        "safeSearch": "strict",
        "relevanceLanguage": "en",
        "key": os.environ.get("YOUTUBE_API_KEY", "").strip(),
    }
    try:
        response = http.request("GET", SEARCH_URL + "?" + urlencode(params),
                                timeout=8.0, retries=False)
    except urllib3.exceptions.HTTPError as error:
        raise YouTubeError(f"couldn't reach YouTube ({error})") from error

    data = json.loads(response.data or b"{}")
    if response.status != 200:
        # Google explains the problem in error.message, e.g. "API key not
        # valid" or "The request cannot be completed because you have
        # exceeded your quota."
        message = data.get("error", {}).get("message", "")
        raise YouTubeError(f"YouTube answered {response.status}: {message}")

    videos = []
    for item in data.get("items", []):
        video_id = item.get("id", {}).get("videoId", "")
        if not VIDEO_ID.match(video_id):
            continue
        snippet = item.get("snippet", {})
        pictures = snippet.get("thumbnails", {})
        picture = (pictures.get("high") or pictures.get("medium")
                   or pictures.get("default") or {})
        videos.append({
            "id": video_id,
            # YouTube sends titles with HTML codes, e.g. "Rock &amp; Roll".
            # Turn them back into plain text; the page escapes it again.
            "title": html.unescape(snippet.get("title", ""))[:200],
            "channel": html.unescape(snippet.get("channelTitle", ""))[:100],
            "thumbnail": picture.get("url", f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg"),
        })
    return videos
