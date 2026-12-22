#!/usr/bin/env python3
"""Clean junk records and enrich missing recipe photos across bundled datasets.

Looks up authentic dish photos from English Wikipedia pageimages and Wikimedia
Commons bitmap search, caching all lookups in .photo-cache/photos.json.

Run:
    python3 tools/enrich_photos.py
    python3 tools/enrich_photos.py --check-existing
"""

import concurrent.futures
import json
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(ROOT)
DATA_DIR = os.path.join(REPO, 'assets', 'data')
CACHE_DIR = os.path.join(REPO, '.photo-cache')
CACHE_FILE = os.path.join(CACHE_DIR, 'photos.json')
DEAD_FILE = os.path.join(CACHE_DIR, 'dead_urls.json')

UA = 'RecipeWhispererPhotoEnricher/1.0 (https://github.com/mononmahmood/Recipe-Whisperer)'

JUNK_TITLE_RE = re.compile(
    r'\b(grilled dog|dog meat|cat meat|store[- ]bought|test recipe|example recipe)\b',
    re.I
)

BAD_IMG_RE = re.compile(
    r'(flag_of|coat_of_arms|map_of|locator|logo|icon|symbol|commons-logo|'
    r'wiki|question_book|stub|no_image|placeholder|ambox|emblem|seal_of|'
    r'portrait|headshot|painting|drawing|sketch|illustration|diagram|'
    r'stamp|coin|banknote|signature|manuscript|page_\d|cover|\.svg|\.tif|\.pdf|\.djvu)',
    re.I
)

STOP_WORDS = {
    'recipe', 'easy', 'best', 'quick', 'simple', 'homemade', 'classic',
    'traditional', 'authentic', 'style', 'style)', 'the', 'a', 'an', 'and',
    'with', 'in', 'of', 'for', 'or', 'my', 'grandma', 'grandmas', 'mom',
    'moms', 'quick', 'perfect', 'delicious', 'vegan', 'vegetarian', 'gluten',
    'free', 'dairy', 'low', 'carb', 'healthy', 'spicy', 'crispy', 'creamy',
    'baked', 'fried', 'grilled', 'roasted', 'boiled', 'steamed', 'braised',
    'slow', 'cooker', 'instant', 'pot', 'one', 'pan', 'skillet', 'sheet',
}

FILES = [
    ('cookbook-data.js', 'const COOKBOOK_RECIPES = '),
    ('basedcooking-data.js', 'const BASEDCOOKING_RECIPES = '),
    ('opencorpus-data.js', 'const OPENCORPUS_RECIPES = '),
    ('extra-recipes-data.js', 'const EXTRA_RECIPES = '),
]

cache_lock = threading.Lock()
rate_lock = threading.Lock()
last_req_ts = [0.0]


def polite_wait(min_gap=0.06):
    with rate_lock:
        now = time.monotonic()
        wait = min_gap - (now - last_req_ts[0])
        if wait > 0:
            time.sleep(wait)
        last_req_ts[0] = time.monotonic()


def clean_title(title):
    s = re.sub(r'\s+', ' ', str(title or '')).strip()
    return s


def search_queries(title, cuisine=''):
    base = clean_title(title)
    if not base:
        return []
    queries = []
    # Strip trailing parentheticals: "Kwek-Kwek (Deep-Fried Quail Eggs)" -> "Kwek-Kwek"
    no_paren = re.sub(r'\s*\([^)]*\)', '', base).strip(' -,')
    # Extract parenthetical if it describes the dish in English
    paren_match = re.search(r'\(([^)]{3,40})\)', base)
    paren = paren_match.group(1).strip() if paren_match else ''

    c = clean_title(cuisine)
    if c.lower() in ('other', 'recipe', 'unknown', 'international'):
        c = ''

    for q in [
        no_paren,
        f'{no_paren} food' if len(no_paren.split()) <= 2 else '',
        f'{no_paren} {c}' if c and len(no_paren.split()) <= 2 else '',
        paren if paren and len(paren.split()) >= 2 else '',
        base if base != no_paren else '',
    ]:
        q = re.sub(r'\s+', ' ', q).strip()
        if q and q.lower() not in [x.lower() for x in queries]:
            queries.append(q)

    # Also build a simplified 2-3 keyword fallback query
    words = [w for w in re.sub(r'[^a-zA-Z0-9\s-]', ' ', no_paren).split()
             if len(w) > 2 and w.lower() not in STOP_WORDS]
    if len(words) >= 2:
        short_q = ' '.join(words[-2:]) + ' dish'
        if short_q.lower() not in [x.lower() for x in queries]:
            queries.append(short_q)
    elif words:
        short_q = f'{words[0]} dish'
        if short_q.lower() not in [x.lower() for x in queries]:
            queries.append(short_q)

    return queries[:4]


def fetch_json(url, timeout=12):
    for attempt in range(3):
        polite_wait(0.05)
        try:
            req = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept': 'application/json'})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read().decode('utf-8', 'ignore'))
        except urllib.error.HTTPError as e:
            if e.code in (429, 503, 504):
                retry = int(e.headers.get('Retry-After') or 0) or (2 * (attempt + 1))
                time.sleep(min(retry, 10))
                continue
            return None
        except Exception:
            time.sleep(0.5 * (attempt + 1))
    return None


def score_match(query, page_title, img_url):
    if not img_url or BAD_IMG_RE.search(img_url) or BAD_IMG_RE.search(page_title):
        return -10
    if not re.search(r'\.(jpe?g|png|webp)(\?|$)', img_url, re.I):
        return -10
    q_words = set(re.findall(r'[a-z]{3,}', query.lower())) - {'food', 'dish', 'recipe'}
    t_words = set(re.findall(r'[a-z]{3,}', (page_title + ' ' + img_url).lower()))
    if not q_words:
        return 1
    overlap = len(q_words & t_words)
    if overlap == 0:
        return -1
    return overlap * 10 - max(0, len(page_title) - 30) * 0.05


def lookup_wikipedia(query):
    params = urllib.parse.urlencode({
        'action': 'query',
        'generator': 'search',
        'gsrsearch': query,
        'gsrlimit': '3',
        'prop': 'pageimages',
        'pithumbsize': '640',
        'pilimit': '3',
        'format': 'json',
    })
    data = fetch_json(f'https://en.wikipedia.org/w/api.php?{params}')
    pages = list(((data or {}).get('query') or {}).get('pages', {}).values())
    best = None
    best_score = 0
    for p in pages:
        thumb = (p.get('thumbnail') or {}).get('source') or ''
        title = p.get('title') or ''
        sc = score_match(query, title, thumb)
        if sc > best_score:
            best_score = sc
            best = thumb
    return best


def lookup_commons(query):
    params = urllib.parse.urlencode({
        'action': 'query',
        'generator': 'search',
        'gsrnamespace': '6',
        'gsrsearch': f'{query} filetype:bitmap',
        'gsrlimit': '4',
        'prop': 'imageinfo',
        'iiprop': 'url|mime|size',
        'iiurlwidth': '640',
        'format': 'json',
    })
    data = fetch_json(f'https://commons.wikimedia.org/w/api.php?{params}')
    pages = list(((data or {}).get('query') or {}).get('pages', {}).values())
    best = None
    best_score = 0
    for p in pages:
        ii = (p.get('imageinfo') or [{}])[0]
        mime = (ii.get('mime') or '').lower()
        if mime not in ('image/jpeg', 'image/png', 'image/webp'):
            continue
        w = int(ii.get('width') or 0)
        h = int(ii.get('height') or 0)
        if w < 250 or h < 180:
            continue
        # Reject extreme skinny banners or tall portrait scans
        ratio = w / max(1, h)
        if ratio < 0.6 or ratio > 2.8:
            continue
        url = ii.get('thumburl') or ii.get('url') or ''
        title = p.get('title') or ''
        sc = score_match(query, title, url)
        if sc > best_score:
            best_score = sc
            best = url
    return best


def find_photo(title, cuisine=''):
    queries = search_queries(title, cuisine)
    for q in queries[:2]:
        url = lookup_wikipedia(q)
        if url:
            return url
    for q in queries[:2]:
        url = lookup_commons(q)
        if url:
            return url
    for q in queries[2:]:
        url = lookup_commons(q)
        if url:
            return url
    return ''


def load_data_file(filename, marker):
    fpath = os.path.join(DATA_DIR, filename)
    if not os.path.exists(fpath):
        return None
    raw = open(fpath, 'r', encoding='utf-8').read()
    idx = raw.find(marker)
    if idx < 0:
        return None
    prefix = raw[:idx + len(marker)]
    rest = raw[idx + len(marker):]
    end = rest.find(';\n')
    if end < 0:
        end = rest.rfind(';')
    json_str = rest[:end]
    suffix = rest[end:]
    data = json.loads(json_str)
    return {'path': fpath, 'prefix': prefix, 'suffix': suffix, 'recipes': data}


def save_data_file(info):
    with open(info['path'], 'w', encoding='utf-8') as f:
        f.write(info['prefix'])
        json.dump(info['recipes'], f, ensure_ascii=False, separators=(',', ':'))
        f.write(info['suffix'])


def check_url_alive(url):
    try:
        req = urllib.request.Request(
            url,
            headers={'User-Agent': UA},
            method='HEAD'
        )
        with urllib.request.urlopen(req, timeout=8) as r:
            ct = (r.headers.get('Content-Type') or '').lower()
            return r.status == 200 and ('image' in ct or not ct)
    except urllib.error.HTTPError as e:
        if e.code == 405:
            # Try tiny GET if HEAD not allowed
            try:
                req = urllib.request.Request(url, headers={'User-Agent': UA, 'Range': 'bytes=0-64'})
                with urllib.request.urlopen(req, timeout=8) as r:
                    return r.status in (200, 206)
            except Exception:
                return False
        return e.code in (403, 429)  # Rate-limit/WAF != permanently dead
    except Exception:
        return False


def main():
    check_existing = '--check-existing' in sys.argv
    os.makedirs(CACHE_DIR, exist_ok=True)
    cache = {}
    if os.path.exists(CACHE_FILE):
        cache = json.load(open(CACHE_FILE, 'r', encoding='utf-8'))

    datasets = {}
    for fname, marker in FILES:
        info = load_data_file(fname, marker)
        if info:
            before = len(info['recipes'])
            info['recipes'] = [r for r in info['recipes'] if not JUNK_TITLE_RE.search(str(r.get('title') or ''))]
            removed = before - len(info['recipes'])
            if removed:
                print(f'{fname}: removed {removed} junk record(s)')
            datasets[fname] = info

    # Optional dead-link check on existing images
    if check_existing:
        existing_urls = sorted({
            r['image'] for info in datasets.values() for r in info['recipes']
            if r.get('image') and 'themealdb.com' not in r['image']
            and 'wikimedia.org' not in r['image']
        })
        print(f'Checking {len(existing_urls)} non-MealDB/non-Wikimedia existing image URLs...')
        dead = set()
        if os.path.exists(DEAD_FILE):
            dead = set(json.load(open(DEAD_FILE, 'r', encoding='utf-8')))
        to_check = [u for u in existing_urls if u not in dead]
        with concurrent.futures.ThreadPoolExecutor(max_workers=12) as ex:
            for url, alive in zip(to_check, ex.map(check_url_alive, to_check)):
                if not alive:
                    dead.add(url)
        json.dump(sorted(dead), open(DEAD_FILE, 'w', encoding='utf-8'))
        cleared = 0
        for info in datasets.values():
            for r in info['recipes']:
                if r.get('image') in dead:
                    r['image'] = ''
                    cleared += 1
        print(f'  Dead URLs: {len(dead)}, cleared from {cleared} records')

    # Gather unique missing titles
    missing = {}
    for fname, info in datasets.items():
        for r in info['recipes']:
            img = (r.get('image') or '').strip()
            if img.startswith(('http://', 'https://')):
                continue
            key = clean_title(r.get('title')).lower()
            if key and key not in cache and key not in missing:
                missing[key] = (r.get('title'), r.get('cuisine') or '')

    print(f'Missing photos to look up (not cached): {len(missing)}')
    if missing:
        keys = list(missing.keys())
        found_count = 0
        done = 0

        def worker(k):
            t, c = missing[k]
            return k, find_photo(t, c)

        with concurrent.futures.ThreadPoolExecutor(max_workers=10) as ex:
            for k, url in ex.map(worker, keys):
                with cache_lock:
                    cache[k] = url
                    if url:
                        found_count += 1
                    done += 1
                    if done % 100 == 0 or done == len(keys):
                        print(f'  progress {done}/{len(keys)} (found {found_count})')
                        json.dump(cache, open(CACHE_FILE, 'w', encoding='utf-8'), ensure_ascii=False)

    # Apply cached photos back to all datasets and save
    print('\nApplying photos and saving files...')
    total_all = 0
    total_with = 0
    for fname, info in datasets.items():
        with_img = 0
        for r in info['recipes']:
            img = (r.get('image') or '').strip()
            if not img.startswith(('http://', 'https://')):
                key = clean_title(r.get('title')).lower()
                url = cache.get(key) or ''
                if url:
                    r['image'] = url
                    img = url
            if img.startswith(('http://', 'https://')):
                with_img += 1
        save_data_file(info)
        n = len(info['recipes'])
        total_all += n
        total_with += with_img
        print(f'  {fname}: {with_img}/{n} with real photos ({round(100 * with_img / max(1, n))}%) - {os.path.getsize(info["path"]) // 1024} KB')

    print(f'\nTOTAL: {total_with}/{total_all} recipes with real photos ({round(100 * total_with / max(1, total_all))}%)')


if __name__ == '__main__':
    main()
