#!/usr/bin/env python3
"""Prove real Google audio against a running server, English and Arabic: speak a sentence (/api/tts), then
transcribe that same audio (/api/voice). Makes 4 paid Google calls. Standard library only.

Usage: python scripts/prove_google.py http://127.0.0.1:8191 [ACCESS_CODE]"""
import http.cookiejar
import json
import sys
import urllib.error
import urllib.request
import uuid

SENTENCES = {"en": "How many paid grants did Ahmed Al Mansoori get this year?",
             "ar": "كم مبلغ المساعدات الطبية في أبريل ٢٠٢٥؟"}


def main(base, code=None):
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    if code:        # the gate sets a Secure cookie; send it by hand so plain http on this machine works too
        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *a):
                return None
        try:
            urllib.request.build_opener(NoRedirect).open(f"{base}/?k={code}", timeout=60)
        except urllib.error.HTTPError as e:
            cookie = (e.headers.get("Set-Cookie") or "").split(";")[0]
            if not cookie:
                sys.exit(f"access code refused (HTTP {e.code})")
            opener.addheaders = [("Cookie", cookie)]
    ok = True
    for lang, sentence in SENTENCES.items():
        req = urllib.request.Request(f"{base}/api/tts", json.dumps({"text": sentence, "lang": lang}).encode(),
                                     {"Content-Type": "application/json"})
        with opener.open(req, timeout=60) as r:
            status, audio = r.status, r.read()
        print(f"{lang} speak : HTTP {status}, {len(audio)} bytes, engine {r.headers.get('X-TTS-Engine')}")
        if status != 200:
            print(f"{lang} FAILED: no audio from Google text-to-speech (see the server log for its status)")
            ok = False
            continue
        edge = uuid.uuid4().hex
        body = (f'--{edge}\r\nContent-Disposition: form-data; name="lang"\r\n\r\n{lang}\r\n'
                f'--{edge}\r\nContent-Disposition: form-data; name="audio"; filename="q.mp3"\r\n'
                f'Content-Type: audio/mpeg\r\n\r\n').encode() + audio + f"\r\n--{edge}--\r\n".encode()
        req = urllib.request.Request(f"{base}/api/voice", body, {"Content-Type": f"multipart/form-data; boundary={edge}"})
        try:
            with opener.open(req, timeout=60) as r:
                heard = json.loads(r.read())
            print(f"{lang} listen: engine {heard['engine']}, heard: {heard['text']}")
        except urllib.error.HTTPError as e:
            print(f"{lang} FAILED listen: HTTP {e.code} {e.read().decode()[:200]}")
            ok = False
    print("PASS" if ok else "FAIL")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    sys.stdout.reconfigure(encoding="utf-8")
    main(sys.argv[1].rstrip("/"), *sys.argv[2:3])
