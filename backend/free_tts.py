"""Standard Gemini speech only, after read-only proof the key's project is unbilled."""

import base64
import json
import os
import re
import shutil
import subprocess
import wave
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import build_opener, HTTPRedirectHandler, Request

from .storage import StudioError, Waiting

# Standard input and audio output both listed as free on the published free tier.
MODEL = "gemini-3.8-flash-tts"


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def request(url, headers, body=None):
    req = Request(
        url,
        data=json.dumps(body).encode() if body is not None else None,
        headers={**headers, "Content-Type": "application/json"},
    )
    try:
        with build_opener(NoRedirect()).open(req, timeout=90) as response:
            return json.load(response)
    except HTTPError as e:
        if e.code == 429:
            raise Waiting(
                "Đã hết hạn mức miễn phí. Chờ hạn mức được đặt lại."
            ) from None
        raise Waiting(
            f"Google từ chối yêu cầu (HTTP {e.code}). Kiểm tra quyền hoặc cấu hình miễn phí."
        ) from None
    except (OSError, ValueError):
        raise Waiting("Chưa xác minh được phản hồi từ Google.") from None


def configured():
    return bool(os.getenv("STORY_STUDIO_FREE_TTS_KEY") and shutil.which("gcloud"))


def verified_key():
    if not configured():
        raise Waiting(
            "Chờ khóa TTS của dự án miễn phí và gcloud để kiểm tra thanh toán."
        )
    key = os.environ["STORY_STUDIO_FREE_TTS_KEY"]
    r = subprocess.run(
        ["gcloud", "auth", "print-access-token", "--quiet"],
        capture_output=True,
        timeout=20,
    )
    if r.returncode or not r.stdout.strip():
        raise Waiting("Chưa xác thực gcloud để kiểm tra dự án.")
    headers = {"Authorization": "Bearer " + r.stdout.decode().strip()}
    lookup = request(
        "https://apikeys.googleapis.com/v2/keys:lookupKey?"
        + urlencode({"keyString": key}),
        headers,
    )
    owner = re.fullmatch(
        r"(projects/[0-9]+)/locations/global", lookup.get("parent", "")
    )
    if not owner or not lookup.get("name", "").startswith(lookup["parent"] + "/keys/"):
        raise Waiting("Chưa xác minh được dự án sở hữu khóa.")
    info = request(
        "https://cloudbilling.googleapis.com/v1/" + owner[1] + "/billingInfo", headers
    )
    if (
        not info.get("name", "").endswith("/billingInfo")
        or info.get("billingEnabled") is not False
        or info.get("billingAccountName")
    ):
        raise Waiting(
            "Dự án có thanh toán hoặc chưa xác minh được gói miễn phí. Đã chặn tạo âm thanh."
        )
    return key


def synthesize(path, prompt, voice):
    key = verified_key()
    result = request(
        f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent",
        {"x-goog-api-key": key},
        {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {
                "responseModalities": ["AUDIO"],
                "speechConfig": {
                    "voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice}}
                },
            },
        },
    )
    parts = (
        next(iter(result.get("candidates", [])), {}).get("content", {}).get("parts", [])
    )
    for part in parts:
        blob = part.get("inlineData", {})
        mime = blob.get("mimeType", "")
        rate = re.fullmatch(r"audio/(?:L16|pcm);(?:codec=pcm;)?rate=(\d+)", mime, re.I)
        if rate and blob.get("data"):
            pcm = base64.b64decode(blob["data"], validate=True)
            if not pcm or len(pcm) % 2:
                break
            with wave.open(str(path), "wb") as f:
                f.setparams((1, 2, int(rate[1]), 0, "NONE", ""))
                f.writeframes(pcm)
            return
    raise StudioError("Google chưa trả về dữ liệu PCM hợp lệ.")
