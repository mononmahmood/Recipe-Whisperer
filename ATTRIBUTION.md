# Attribution and data licenses

## Code

The application code in this repository is available under the MIT License (see `LICENSE`), unless a file states otherwise.

## Bundled recipe shelves

### Wikibooks Cookbook (`cookbook-data.js`)

- Source: https://en.wikibooks.org/wiki/Cookbook:Recipes
- License for the reused recipe text: **Creative Commons Attribution-ShareAlike 4.0 International (CC BY-SA 4.0)** — https://creativecommons.org/licenses/by-sa/4.0/
- Attribution: each recipe record includes a `source` link to its original Wikibooks page, where the page history provides author credit.

If you redistribute or adapt this cookbook data, you must follow the terms of CC BY-SA 4.0 for that data (including attribution and ShareAlike where applicable).

### based.cooking (`basedcooking-data.js`)

- Source: https://based.cooking/ (repository: https://github.com/LukeSmithxyz/based.cooking)
- License: **The Unlicense / public domain dedication** (see the project’s LICENSE).
- Attribution: each recipe record includes a `source` link to its original page.

### open-recipe-corpus (`opencorpus-data.js`)

- Source: https://github.com/Rippy1911/open-recipe-corpus
- Data license: **Creative Commons Attribution-ShareAlike 4.0 International (CC BY-SA 4.0)** — https://creativecommons.org/licenses/by-sa/4.0/
- Notes: bundled English recipe texts joined from the corpus; recipes originate from Wikibooks/Wikisource-based sources with provenance recorded by the corpus. Some English text in the source corpus may be machine-translated. Each recipe record includes a provenance/source link.

### Extra open recipe collections (`extra-recipes-data.js`)

- **TheMealDB snapshot**: https://www.themealdb.com/ — full public API meal records with photos, publisher links, and videos.
- **DummyJSON Recipes**: https://dummyjson.com/recipes — structured dishes with times and images.
- **Forkgasm**: https://github.com/LeaVerou/forkgasm — community-curated recipes and images.
- **JSON Cookbook**: https://github.com/micahcochran/json-cookbook — schema.org recipe records (see source repository `licenses-100.md` for per-publisher terms).
- **Open RecipeDB**: https://github.com/tabatkins/recipe-db — structured recipes with times, servings, and tags.

### Recipe photos

Where an original recipe source does not include a photo, `tools/enrich_photos.py` resolves dish photographs from English Wikipedia (`pageimages`) and Wikimedia Commons bitmap search, subject to each file's respective Commons/Wikipedia license. Broken or unreachable images gracefully fall back to generated dish title cards.

## Live recipe records

The app can fetch recipe records at runtime from [TheMealDB](https://www.themealdb.com/). Those records, images, and any publisher/video links belong to their respective owners and are subject to TheMealDB's terms and the original publishers' rights. The app links to original sources rather than republishing full publisher pages.

## Images and third-party links

Publisher sites, YouTube channels, Reddit communities, and other linked resources are owned by their respective creators. Links are provided for convenience.
