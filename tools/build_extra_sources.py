#!/usr/bin/env python3
"""Build bundled extra recipe collections from open sources.

Sources:
  - TheMealDB public API (full a-z snapshot, all with photos)
  - DummyJSON Recipes (curated dishes with photos)
  - LeaVerou/forkgasm (curated recipes with photos)
  - micahcochran/json-cookbook (schema.org recipes, mostly with photos)
  - tabatkins/recipe-db (structured recipes with times & servings)

Output:
  assets/data/extra-recipes-data.js

No API key required. No third-party Python packages.
"""

import json
import os
import re
import string
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter

ROOT = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(ROOT)
CACHE = os.path.join(REPO, '.extra-sources-cache')
OUT = os.path.join(REPO, 'assets', 'data', 'extra-recipes-data.js')
UA = 'RecipeWhispererCatalog/1.0'

JUNK_TITLE_RE = re.compile(
    r'\b(dog|cat|human|urine|feces|poop|cement|glue|soap|shampoo|detergent|'
    r'store[- ]bought|test recipe|example recipe)\b',
    re.I
)

AREA_CUISINE = {
    'american': 'American', 'british': 'British', 'canadian': 'American',
    'chinese': 'Chinese', 'croatian': 'Mediterranean', 'dutch': 'British',
    'egyptian': 'Egyptian', 'filipino': 'Filipino', 'french': 'French',
    'greek': 'Greek', 'indian': 'Indian', 'irish': 'Irish',
    'italian': 'Italian', 'jamaican': 'Jamaican', 'japanese': 'Japanese',
    'kenyan': 'Kenyan', 'malaysian': 'Malaysian', 'mexican': 'Mexican',
    'moroccan': 'Moroccan', 'polish': 'Russian', 'portuguese': 'Spanish',
    'russian': 'Russian', 'spanish': 'Spanish', 'thai': 'Thai',
    'tunisian': 'Moroccan', 'turkish': 'Turkish', 'ukrainian': 'Russian',
    'vietnamese': 'Vietnamese', 'australian': 'American', 'norwegian': 'British',
    'syrian': 'Middle Eastern', 'saudi arabian': 'Middle Eastern',
    'venezuelan': 'Brazilian', 'uruguayan': 'Argentine', 'bangladeshi': 'Bangladeshi',
    'bengali': 'Bangladeshi', 'pakistani': 'Pakistani', 'sri lankan': 'Sri Lankan',
    'korean': 'Korean', 'indonesian': 'Indonesian', 'lebanese': 'Lebanese',
    'ethiopian': 'Ethiopian', 'nigerian': 'Nigerian', 'brazilian': 'Brazilian',
    'peruvian': 'Peruvian', 'argentine': 'Argentine', 'argentinian': 'Argentine',
    'mediterranean': 'Mediterranean', 'middle eastern': 'Middle Eastern',
    'middle-eastern': 'Middle Eastern', 'caribbean': 'Caribbean',
    'asian': 'Chinese', 'african': 'African', 'swedish': 'British',
    'german': 'British', 'swiss': 'French', 'austrian': 'French',
    'belgian': 'French', 'cajun': 'American', 'tex-mex': 'Mexican',
    'southern': 'American', 'hawaiian': 'American', 'smoothie': 'American',
    'cocktails': 'Other', 'unknown': 'Other',
    'united states': 'American', 'usa': 'American', 'france': 'French',
    'italy': 'Italian', 'spain': 'Spanish', 'germany': 'British',
    'greece': 'Greek', 'turkey': 'Turkish', 'india': 'Indian',
    'china': 'Chinese', 'japan': 'Japanese', 'korea': 'Korean',
    'thailand': 'Thai', 'vietnam': 'Vietnamese', 'mexico': 'Mexican',
    'morocco': 'Moroccan', 'egypt': 'Egyptian', 'lebanon': 'Lebanese',
    'brazil': 'Brazilian', 'peru': 'Peruvian', 'argentina': 'Argentine',
    'ireland': 'Irish', 'uk': 'British', 'united kingdom': 'British',
    'england': 'British', 'scotland': 'British', 'russia': 'Russian',
    'poland': 'Russian', 'ukraine': 'Russian', 'bangladesh': 'Bangladeshi',
    'pakistan': 'Pakistani', 'malaysia': 'Malaysian', 'indonesia': 'Indonesian',
    'philippines': 'Filipino', 'jamaica': 'Jamaican', 'kenya': 'Kenyan',
    'ethiopia': 'Ethiopian', 'nigeria': 'Nigerian', 'canada': 'American',
    'australia': 'American', 'new zealand': 'American',
}


def clean(s):
    if s is None:
        return ''
    return re.sub(r'\s+', ' ', str(s).replace('\r', ' ').replace('\n', ' ').replace('\u00a0', ' ')).strip()


def fetch_json(url, cache_name=None, refresh=False, timeout=25):
    os.makedirs(CACHE, exist_ok=True)
    cp = os.path.join(CACHE, cache_name) if cache_name else None
    if cp and os.path.exists(cp) and not refresh:
        with open(cp, 'r', encoding='utf-8') as f:
            return json.load(f)
    last_err = None
    for attempt in range(4):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept': 'application/json'})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                raw = r.read().decode('utf-8', 'ignore')
            data = json.loads(raw)
            if cp:
                with open(cp, 'w', encoding='utf-8') as f:
                    json.dump(data, f, ensure_ascii=False)
            return data
        except Exception as e:
            last_err = e
            time.sleep(0.8 * (attempt + 1))
    print(f'  WARN failed {url}: {last_err}')
    return None


def norm_cuisine(raw):
    k = clean(raw).lower()
    if not k:
        return 'Other'
    if k in AREA_CUISINE:
        return AREA_CUISINE[k]
    for key, val in AREA_CUISINE.items():
        if key in k:
            return val
    return clean(raw).title()


def parse_iso_duration(val):
    if not val:
        return None
    s = str(val).strip()
    m = re.match(r'^PT?(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?', s, re.I)
    if not m:
        num = re.search(r'(\d+)', s)
        return int(num.group(1)) if num else None
    days = int(m.group(1) or 0)
    hours = int(m.group(2) or 0)
    mins = int(m.group(3) or 0)
    total = days * 1440 + hours * 60 + mins
    return max(5, min(480, total)) if total > 0 else None


def parse_yield(val):
    if val is None:
        return None
    if isinstance(val, list):
        val = val[0] if val else ''
    if isinstance(val, (int, float)):
        n = int(val)
        return n if 1 <= n <= 40 else None
    m = re.search(r'(\d+)', str(val))
    if m:
        n = int(m.group(1))
        return n if 1 <= n <= 40 else None
    return None


def split_steps(raw_text):
    if isinstance(raw_text, list):
        out = []
        for item in raw_text:
            if isinstance(item, str):
                s = clean(item)
                if len(s) > 4:
                    out.append(s)
            elif isinstance(item, dict):
                txt = item.get('text') or item.get('name') or ''
                s = clean(txt)
                if len(s) > 4:
                    out.append(s)
                if isinstance(item.get('itemListElement'), list):
                    out.extend(split_steps(item['itemListElement']))
        return out[:30]
    text = str(raw_text or '').replace('\r\n', '\n').replace('\r', '\n').replace('\u00a0', ' ').strip()
    if not text:
        return []
    blocks = [clean(b) for b in re.split(r'\n+', text)]
    blocks = [b for b in blocks if b and not re.match(r'^(step\s*\d+|method|instructions?|preparation)[:.\s-]*$', b, re.I)]
    blocks = [re.sub(r'^step\s*\d+\s*[:.)-]?\s*', '', b, flags=re.I).strip() for b in blocks]
    out = []
    for b in blocks:
        if len(b) <= 340:
            out.append(b)
        else:
            sents = re.findall(r'[^.!?]+[.!?]+(?:["\')\]]*)|[^.!?]+$', b)
            chunk = ''
            for sent in sents:
                sent = clean(sent)
                if not chunk:
                    chunk = sent
                elif len(chunk) + len(sent) + 1 <= 280:
                    chunk += ' ' + sent
                else:
                    out.append(chunk)
                    chunk = sent
            if chunk:
                out.append(chunk)
    return [s for s in out if len(s) > 4][:24]


def pick_image(val):
    if not val:
        return ''
    if isinstance(val, str):
        u = clean(val)
        return u if u.startswith(('http://', 'https://')) else ''
    if isinstance(val, list):
        for item in val:
            u = pick_image(item)
            if u:
                return u
    if isinstance(val, dict):
        return pick_image(val.get('url') or val.get('contentUrl'))
    return ''


def slug_id(prefix, text):
    s = re.sub(r'[^a-z0-9]+', '-', clean(text).lower()).strip('-')[:56]
    return f'{prefix}-{s}' if s else f'{prefix}-item'


def load_themealdb(refresh=False):
    print('Fetching TheMealDB a-z snapshot...')
    meals = {}
    for ch in string.ascii_lowercase:
        data = fetch_json(
            f'https://www.themealdb.com/api/json/v1/1/search.php?f={ch}',
            f'mealdb-{ch}.json',
            refresh=refresh
        )
        if not data:
            continue
        for m in (data.get('meals') or []):
            mid = clean(m.get('idMeal'))
            if mid and mid not in meals:
                meals[mid] = m
        time.sleep(0.08)

    out = []
    for mid, m in meals.items():
        title = clean(m.get('strMeal'))
        if not title or JUNK_TITLE_RE.search(title):
            continue
        ings = []
        for i in range(1, 21):
            name = clean(m.get(f'strIngredient{i}'))
            meas = clean(m.get(f'strMeasure{i}'))
            if not name or re.match(r'^(unknown|n/a|null)$', name, re.I):
                continue
            line = f'{meas} {name}'.strip() if meas else name
            ings.append(line)
        steps = split_steps(m.get('strInstructions'))
        if len(ings) < 2 or not steps:
            continue
        tags = [clean(t) for t in str(m.get('strTags') or '').split(',') if clean(t)]
        area = clean(m.get('strArea'))
        src = clean(m.get('strSource'))
        yt = clean(m.get('strYoutube'))
        out.append({
            'id': f'mdb-{mid}',
            'mealId': mid,
            'title': title,
            'cuisine': norm_cuisine(area),
            'area': area,
            'category': clean(m.get('strCategory')) or 'Recipe',
            'ingredients': ings,
            'steps': steps,
            'time': None,
            'servings': None,
            'image': pick_image(m.get('strMealThumb')),
            'source': src if src.startswith(('http://', 'https://')) else f'https://www.themealdb.com/meal/{mid}',
            'youtube': yt if yt.startswith(('http://', 'https://')) else '',
            'tags': tags,
            'origin': 'TheMealDB',
        })
    print(f'  TheMealDB: {len(out)} recipes ({sum(1 for r in out if r["image"])} with photos)')
    return out


def load_dummyjson(refresh=False):
    print('Fetching DummyJSON Recipes...')
    data = fetch_json('https://dummyjson.com/recipes?limit=100', 'dummyjson.json', refresh=refresh)
    out = []
    for r in (data or {}).get('recipes', []):
        title = clean(r.get('name'))
        if not title or JUNK_TITLE_RE.search(title):
            continue
        ings = [clean(x) for x in (r.get('ingredients') or []) if clean(x)]
        steps = split_steps(r.get('instructions'))
        if len(ings) < 2 or not steps:
            continue
        prep = int(r.get('prepTimeMinutes') or 0)
        cook = int(r.get('cookTimeMinutes') or 0)
        total = prep + cook
        meal_types = r.get('mealType') or []
        cat = clean(meal_types[0]) if meal_types else 'Recipe'
        tags = [clean(t) for t in (r.get('tags') or []) if clean(t)]
        out.append({
            'id': f'dj-{r.get("id")}',
            'title': title,
            'cuisine': norm_cuisine(r.get('cuisine')),
            'category': cat,
            'ingredients': ings,
            'steps': steps,
            'time': max(5, min(300, total)) if total > 0 else None,
            'servings': parse_yield(r.get('servings')),
            'image': pick_image(r.get('image')),
            'source': f'https://dummyjson.com/recipes/{r.get("id")}',
            'tags': tags,
            'origin': 'DummyJSON',
        })
    print(f'  DummyJSON: {len(out)} recipes ({sum(1 for r in out if r["image"])} with photos)')
    return out


def load_forkgasm(refresh=False):
    print('Fetching LeaVerou/forkgasm...')
    data = fetch_json(
        'https://raw.githubusercontent.com/LeaVerou/forkgasm/master/recipes.json',
        'forkgasm.json',
        refresh=refresh
    )
    items = (data or {}).get('recipe', []) if isinstance(data, dict) else []
    out = []
    for r in items:
        title = clean(r.get('name'))
        if not title or JUNK_TITLE_RE.search(title):
            continue
        ings = []
        for ing in (r.get('ingredient') or []):
            name = clean(ing.get('name'))
            amt = clean(ing.get('amount'))
            prep = clean(ing.get('preparation'))
            if name:
                line = f'{amt} {name}'.strip()
                if prep:
                    line += f', {prep}'
                ings.append(line)
        for grp in (r.get('ingredientGroup') or []):
            for ing in (grp.get('ingredient') or []):
                name = clean(ing.get('name'))
                amt = clean(ing.get('amount'))
                prep = clean(ing.get('preparation'))
                if name:
                    line = f'{amt} {name}'.strip()
                    if prep:
                        line += f', {prep}'
                    ings.append(line)
        steps = []
        for st in (r.get('step') or []):
            desc = clean(st.get('description') if isinstance(st, dict) else st)
            if desc:
                steps.append(desc)
        if len(ings) < 2 or not steps:
            continue
        img = clean(r.get('image'))
        if img and not img.startswith(('http://', 'https://')):
            img = 'https://forkgasm.com/images/' + img.lstrip('/')
        tags = [clean(t) for t in (r.get('tag') or []) if clean(t)]
        rid = slug_id('fg', r.get('id') or title)
        out.append({
            'id': rid,
            'title': title,
            'cuisine': norm_cuisine(tags[0] if tags else 'Mediterranean'),
            'category': 'Recipe',
            'ingredients': ings[:40],
            'steps': steps[:30],
            'time': None,
            'servings': None,
            'image': img,
            'source': f'https://forkgasm.com/recipe/{r.get("id")}' if r.get('id') else 'https://forkgasm.com/',
            'tags': tags,
            'origin': 'Forkgasm',
        })
    print(f'  Forkgasm: {len(out)} recipes ({sum(1 for r in out if r["image"])} with photos)')
    return out


def load_json_cookbook(refresh=False):
    print('Fetching micahcochran/json-cookbook...')
    data = fetch_json(
        'https://raw.githubusercontent.com/micahcochran/json-cookbook/master/cookbook-100.json',
        'json-cookbook-100.json',
        refresh=refresh
    )
    out = []
    for idx, r in enumerate(data or []):
        title = clean(r.get('name'))
        if not title or JUNK_TITLE_RE.search(title):
            continue
        raw_cat = r.get('recipeCategory')
        if isinstance(raw_cat, list):
            cat = clean(raw_cat[0]) if raw_cat else 'Recipe'
        else:
            cat = clean(raw_cat) or 'Recipe'
        raw_cui = r.get('recipeCuisine')
        if isinstance(raw_cui, list):
            cui = clean(raw_cui[0]) if raw_cui else ''
        else:
            cui = clean(raw_cui)
        if re.search(r'cocktail', f'{cat} {cui}', re.I):
            continue
        ings = [clean(x) for x in (r.get('recipeIngredient') or []) if clean(x)]
        steps = split_steps(r.get('recipeInstructions'))
        if len(ings) < 2 or not steps:
            continue
        total_t = parse_iso_duration(r.get('totalTime'))
        if not total_t:
            p_t = parse_iso_duration(r.get('prepTime')) or 0
            c_t = parse_iso_duration(r.get('cookTime')) or 0
            total_t = (p_t + c_t) or None
        kw = r.get('keywords') or ''
        tags = [clean(t) for t in (kw if isinstance(kw, list) else str(kw).split(',')) if clean(t)][:10]
        src = clean(r.get('url'))
        out.append({
            'id': slug_id('jc', title) + (f'-{idx}' if idx > 100 else ''),
            'title': title,
            'cuisine': norm_cuisine(cui),
            'category': cat,
            'ingredients': ings[:40],
            'steps': steps[:30],
            'time': total_t,
            'servings': parse_yield(r.get('recipeYield')),
            'image': pick_image(r.get('image')),
            'source': src if src.startswith(('http://', 'https://')) else 'https://github.com/micahcochran/json-cookbook',
            'tags': tags,
            'origin': 'JSON Cookbook',
        })
    print(f'  JSON Cookbook: {len(out)} recipes ({sum(1 for r in out if r["image"])} with photos)')
    return out


def load_tabatkins(refresh=False):
    print('Fetching tabatkins/recipe-db...')
    data = fetch_json(
        'https://raw.githubusercontent.com/tabatkins/recipe-db/master/db-recipes.json',
        'tabatkins-recipes.json',
        refresh=refresh
    )
    out = []
    values = data.values() if isinstance(data, dict) else (data or [])
    for r in values:
        title = clean(r.get('name'))
        if not title or JUNK_TITLE_RE.search(title):
            continue
        ings = [clean(x) for x in (r.get('ingredients') or []) if clean(x)]
        steps = split_steps(r.get('instructions'))
        if len(ings) < 2 or not steps:
            continue
        prep = int(r.get('preptime') or 0)
        cook = int(r.get('cooktime') or 0)
        wait = int(r.get('waittime') or 0)
        total_sec = prep + cook + wait
        # recipe-db stores times in seconds
        total_min = round(total_sec / 60) if total_sec >= 60 else (round(total_sec) if total_sec > 0 else None)
        if total_min and total_min > 480:
            total_min = 480
        tags = [clean(t) for t in (r.get('tags') or []) if clean(t)]
        cuisine = 'Other'
        for t in tags:
            c = norm_cuisine(t)
            if c != 'Other' and c.lower() in AREA_CUISINE.values() or c in set(AREA_CUISINE.values()):
                cuisine = c
                break
        cat = 'Recipe'
        for t in tags:
            if t.lower() in ('breakfast', 'lunch', 'dinner', 'dessert', 'side', 'snack', 'soup', 'salad', 'bread', 'pasta', 'appetizer', 'starter', 'vegetarian', 'vegan'):
                cat = t.title()
                break
        src = clean(r.get('source'))
        out.append({
            'id': f'trd-{r.get("id")}',
            'title': title,
            'cuisine': cuisine,
            'category': cat,
            'ingredients': ings[:40],
            'steps': steps[:30],
            'time': max(5, total_min) if total_min else None,
            'servings': parse_yield(r.get('servings')),
            'image': '',
            'source': src if src.startswith(('http://', 'https://')) else 'https://github.com/tabatkins/recipe-db',
            'tags': tags[:10],
            'origin': 'RecipeDB',
        })
    print(f'  RecipeDB: {len(out)} recipes (0 with photos - to be enriched)')
    return out


def existing_titles():
    titles = set()
    for fname, marker in [
        ('cookbook-data.js', 'const COOKBOOK_RECIPES = '),
        ('basedcooking-data.js', 'const BASEDCOOKING_RECIPES = '),
        ('opencorpus-data.js', 'const OPENCORPUS_RECIPES = '),
    ]:
        fpath = os.path.join(REPO, 'assets', 'data', fname)
        if not os.path.exists(fpath):
            continue
        raw = open(fpath, 'r', encoding='utf-8').read()
        idx = raw.find(marker)
        if idx < 0:
            continue
        rest = raw[idx + len(marker):]
        end = rest.find(';\n')
        arr = json.loads(rest[:end] if end > 0 else rest.rstrip(';'))
        for r in arr:
            titles.add(re.sub(r'[^a-z0-9]+', '', clean(r.get('title')).lower()))
    return titles


def main():
    refresh = '--refresh' in sys.argv
    raw = []
    raw.extend(load_themealdb(refresh))
    raw.extend(load_dummyjson(refresh))
    raw.extend(load_forkgasm(refresh))
    raw.extend(load_json_cookbook(refresh))
    raw.extend(load_tabatkins(refresh))

    # Deduplicate across extra sources (preferring records with images)
    # Note: keep TheMealDB records even if title matches an imageless cookbook record
    seen_ids = set()
    seen_titles = {}
    for r in raw:
        rid = r['id']
        if rid in seen_ids:
            continue
        seen_ids.add(rid)
        tk = re.sub(r'[^a-z0-9]+', '', clean(r['title']).lower())
        if not tk:
            continue
        prev = seen_titles.get(tk)
        if not prev:
            seen_titles[tk] = r
        elif not prev.get('image') and r.get('image'):
            seen_titles[tk] = r

    recipes = sorted(seen_titles.values(), key=lambda r: (r['cuisine'], r['title'].lower()))

    header = """'use strict';

/* ============================================================
   Additional open-license recipes bundled for instant search.

   Sources:
   - TheMealDB public API snapshot (https://www.themealdb.com/)
   - DummyJSON Recipes (https://dummyjson.com/recipes)
   - Forkgasm open recipes (https://github.com/LeaVerou/forkgasm)
   - JSON Cookbook (https://github.com/micahcochran/json-cookbook)
   - Open RecipeDB (https://github.com/tabatkins/recipe-db)

   Built by tools/build_extra_sources.py.
   ============================================================ */

const EXTRA_SOURCES_LICENSE = {
  name: 'Curated Open Recipe Sources',
  license: 'Mixed open licenses (see ATTRIBUTION.md)',
  url: 'https://www.themealdb.com/'
};

const EXTRA_RECIPES = """

    with open(OUT, 'w', encoding='utf-8') as f:
        f.write(header)
        json.dump(recipes, f, ensure_ascii=False, separators=(',', ':'))
        f.write(';\n')
        f.write("\nif (typeof module !== 'undefined') module.exports = { EXTRA_RECIPES, EXTRA_SOURCES_LICENSE };\n")

    print(f'\nTotal extra unique recipes: {len(recipes)}')
    print(f'With photos: {sum(1 for r in recipes if r.get("image"))}')
    print(f'Missing photos: {sum(1 for r in recipes if not r.get("image"))}')
    print('By origin:', Counter(r['origin'] for r in recipes))
    print('Top cuisines:', Counter(r['cuisine'] for r in recipes).most_common(15))
    print(f'Wrote {OUT} ({os.path.getsize(OUT) // 1024} KB)')


if __name__ == '__main__':
    main()
