# Discord -> Fluxer Favorite GIF Migrator

Migrates your favorite GIFs from Discord to [Fluxer](https://fluxer.app).

## Setup

```
pip install -r requirements.txt
```

## Step 1: Get your Discord favorites data

1. Open Discord in your browser and press **F12** (dev tools)
2. Go to the **Network** tab
3. Refresh the page (**Ctrl+R**)
4. Open the GIF picker and click the **Favorites** tab
5. In the Network tab, find the **`{;} 2`** request and select it
6. Copy the response body — it looks like: `{"settings": "CgUI..."}`
7. Save it as **`data.json`** in this folder

## Step 2: Get your Fluxer token

1. Open [web.fluxer.app](https://web.fluxer.app) and press **F12**
2. Go to **Application** > **Local Storage** > `https://web.fluxer.app`
3. Find and copy your token (starts with `flx_`)

## Step 3: Create config.json

Create **`config.json`** in this folder:

```json
{
    "fluxer_token": "flx_your_token_here"
}
```

## Step 4: Run

Test with 5 GIFs first:

```
python migrate.py --test
```

If that works, run the full migration:

```
python migrate.py
```

## Notes

- Rate limited to 18 GIFs per minute (Fluxer's limit is 20/min)
- 500 GIFs takes ~30 minutes
- Duplicates are skipped automatically
- Safe to re-run if interrupted
