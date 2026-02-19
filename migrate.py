#!/usr/bin/env python3
"""
Discord -> Fluxer Favorite GIF Migrator
Extracts favorite GIF URLs from Discord's protobuf data and
adds them as favorite memes on Fluxer via POST /users/@me/memes.
"""

import asyncio
import httpx
import base64
import json
import sys
import re
from urllib.parse import urlparse, unquote

FLUXER_API = "https://api.fluxer.app/v1"

# Fluxer rate limit: 20 requests per 60 seconds for this endpoint
BATCH_SIZE = 18  # stay under 20
BATCH_WINDOW = 62  # seconds, slightly over 60 to be safe


def load_config():
    try:
        with open("config.json", "r") as f:
            config = json.load(f)
        token = config.get("fluxer_token", "")
        if not token:
            print("Error: 'fluxer_token' not set in config.json")
            sys.exit(1)
        return token
    except FileNotFoundError:
        print("Error: config.json not found")
        print("Create config.json with: {\"fluxer_token\": \"your_token_here\"}")
        sys.exit(1)


def extract_urls_from_protobuf(data: bytes) -> list[str]:
    try:
        text = data.decode("latin-1")
    except Exception:
        text = data.decode("utf-8", errors="ignore")

    urls = set()
    for match in re.findall(r'https?://[^\s"\'\x00-\x1F<>)\]]+', text):
        match = match.rstrip(".'\"")
        match = match.split("\\x")[0] if "\\x" in match else match
        match = unquote(match)
        if match.startswith(("http://", "https://")) and len(match) > 10:
            urls.add(match)
    return list(urls)


def load_discord_data() -> list[str]:
    try:
        with open("data.json", "r", encoding="utf-8", errors="ignore") as f:
            content = f.read().strip()
    except FileNotFoundError:
        print("Error: data.json not found")
        print("See README.md for how to export your Discord favorites.")
        sys.exit(1)

    try:
        data = json.loads(content)
        content = data.get("settings", "")
        if not content:
            print("Error: JSON doesn't contain 'settings' key")
            sys.exit(1)
    except json.JSONDecodeError:
        pass

    try:
        protobuf_data = base64.b64decode(content)
        print(f"Decoded {len(protobuf_data):,} bytes of protobuf data")
    except Exception:
        protobuf_data = content.encode("utf-8")

    urls = extract_urls_from_protobuf(protobuf_data)
    print(f"Extracted {len(urls)} URLs from Discord data")
    return urls


def filter_media_urls(urls: list[str]) -> list[str]:
    media_urls = []
    media_extensions = {".gif", ".mp4", ".webm", ".webp", ".mov", ".png", ".jpg", ".jpeg"}

    for url in urls:
        parsed = urlparse(url)
        path_lower = parsed.path.lower()

        is_media = any(path_lower.endswith(ext) for ext in media_extensions)
        is_media = is_media or "media.tenor.com" in parsed.netloc
        is_media = is_media or "i.imgur.com" in parsed.netloc
        is_media = is_media or "media.discordapp.net" in parsed.netloc
        is_media = is_media or "cdn.discordapp.com" in parsed.netloc

        if is_media:
            media_urls.append(url)

    return media_urls


async def add_favorite_meme(client: httpx.AsyncClient, headers: dict, url: str) -> tuple[bool, str]:
    try:
        resp = await client.post(
            f"{FLUXER_API}/users/@me/memes",
            headers=headers,
            json={"url": url},
        )

        if resp.status_code == 201:
            meme = resp.json()
            return True, meme.get("name", "ok")
        elif resp.status_code == 429:
            return False, "rate_limited"
        elif resp.status_code == 409:
            return True, "duplicate"
        else:
            body = resp.text[:100]
            return False, f"HTTP {resp.status_code}: {body}"
    except Exception as e:
        return False, str(e)[:50]


async def main():
    print("=" * 50)
    print("Discord -> Fluxer Favorite GIF Migrator")
    print("=" * 50)

    token = load_config()
    print(f"Token: {token[:8]}...")

    async with httpx.AsyncClient(timeout=30.0, follow_redirects=True) as client:
        headers = {"Authorization": token, "Content-Type": "application/json"}

        # Verify token
        resp = await client.get(f"{FLUXER_API}/users/@me", headers=headers)
        if resp.status_code != 200:
            print(f"Error: Token invalid (HTTP {resp.status_code})")
            sys.exit(1)
        user = resp.json()
        print(f"Logged in as: {user.get('username', 'unknown')}")

        # Check existing favorites
        resp = await client.get(f"{FLUXER_API}/users/@me/memes", headers=headers)
        existing_count = 0
        if resp.status_code == 200:
            existing_count = len(resp.json())
            print(f"Existing favorite memes: {existing_count}")

        # Load Discord data
        all_urls = load_discord_data()
        media_urls = filter_media_urls(all_urls)
        print(f"Media URLs to migrate: {len(media_urls)}")

        if not media_urls:
            print("No media URLs found!")
            sys.exit(1)

        # Test mode: only do first 5
        test_mode = "--test" in sys.argv
        if test_mode:
            media_urls = media_urls[:5]
            print(f"\n** TEST MODE: only processing first {len(media_urls)} URLs **")

        print(f"\nStarting migration of {len(media_urls)} GIFs...")
        print(f"Rate limit: {BATCH_SIZE} per {BATCH_WINDOW}s")
        print("-" * 50)

        success = 0
        failed = 0
        duplicates = 0
        errors = []

        for i, url in enumerate(media_urls):
            # Rate limit: pause after each batch
            if i > 0 and i % BATCH_SIZE == 0:
                print(f"\n  Batch done. Waiting {BATCH_WINDOW}s for rate limit reset...")
                await asyncio.sleep(BATCH_WINDOW)

            ok, msg = await add_favorite_meme(client, headers, url)

            if ok:
                if msg == "duplicate":
                    duplicates += 1
                    status = "dup"
                else:
                    success += 1
                    status = "ok"
            else:
                if msg == "rate_limited":
                    print(f"\n  Rate limited at #{i+1}, waiting 65s...")
                    await asyncio.sleep(65)
                    ok, msg = await add_favorite_meme(client, headers, url)
                    if ok:
                        success += 1
                        status = "ok (retry)"
                    else:
                        failed += 1
                        status = "fail"
                        errors.append((url, msg))
                else:
                    failed += 1
                    status = "fail"
                    errors.append((url, msg))

            short_url = url[:60] + "..." if len(url) > 60 else url
            print(f"  [{i+1}/{len(media_urls)}] {status} | {short_url}")

        # Summary
        print("\n" + "=" * 50)
        print("MIGRATION COMPLETE")
        print("=" * 50)
        print(f"Added:      {success}")
        print(f"Duplicates: {duplicates}")
        print(f"Failed:     {failed}")
        print(f"Total:      {len(media_urls)}")

        if errors:
            print(f"\nFailed URLs:")
            for url, err in errors[:10]:
                print(f"  {url[:70]}")
                print(f"    -> {err}")
            if len(errors) > 10:
                print(f"  ... and {len(errors) - 10} more")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\n\nInterrupted")
        sys.exit(0)
    except Exception as e:
        print(f"\nError: {e}")
        sys.exit(1)
