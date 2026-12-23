# bluesky-pulse

[![reproduces](https://github.com/mohamed-oda245/bluesky-pulse/actions/workflows/reproduce.yml/badge.svg)](https://github.com/mohamed-oda245/bluesky-pulse/actions/workflows/reproduce.yml)

A measured audit of one topical slice of Bluesky: how many posts, from how many
accounts, how much of it is a link with no words of its own, and how much of it
is the same text posted more than once.

Everything below is computed from `posts.jsonl`, a corpus collected once and
committed here, so the numbers can be re-derived without any network access.

## The measurement

Window: **2026-12-20 22:47 to 2026-12-21 10:47 UTC** (12 hours).
Queries (8, English only): `LLM`, `"AI agents"`, `RAG`, `agentic`,
`"vibe coding"`, `"fine-tuning"`, `"prompt engineering"`, `"AI engineer"`.
Collection: 15-minute slices, 384 requests, **384 of 384 slices complete**,
0 errors. Unique posts after de-duplication across queries: **1,478**, from
**1,125 accounts**.

| Quantity | Value |
| --- | --- |
| posts | 1,478 |
| accounts | 1,125 |
| accounts with exactly one post | 956 (85%) |
| share of posts from the top 10 accounts | 7.6% |
| Gini of posts per account | 0.22 |
| link dumps (12 words or fewer plus a link) | 116 (7.9%) |
| posts with zero likes at collection | 777 (52.6%) |
| median likes | 0 |
| share of all likes held by the top 1% of posts | 34.2% |
| posts that are near-duplicates of another post | 56 of 1,448 fingerprinted (3.9%) |
| exact duplicates after normalisation | 50 (3.5%) |
| near-duplicate clusters | 17 |
| median minutes from first post to a copy | 60.4 (39 copies observed) |

Yield per query: `LLM` 702, `"AI agents"` 461, `RAG` 129, `agentic` 114,
`"vibe coding"` 37, `"fine-tuning"` 24, `"prompt engineering"` 6,
`"AI engineer"` 5. Two queries produce 79% of the corpus, so this is a slice
weighted toward those two terms, not an even sample of AI talk on Bluesky.

![audit](audit.png)

## How the near-duplicate pass works

`dedup.py`, standard library only:

1. Normalise: lower-case, drop URLs, handles and non-alphanumerics, collapse
   whitespace.
2. Shingle into word n-grams: 5-grams, and 3-grams for posts under 15 tokens.
3. MinHash: 128 permutations over blake2b, one fixed key per permutation.
4. LSH: 32 bands of 4 rows; candidates verified with exact Jaccard on the
   shingle sets.
5. Union-find over pairs at Jaccard >= 0.7.

The 3-gram rule for short posts is not cosmetic. With 5-grams only, an
eight-word post gains or loses almost every shingle when one token changes, so
`OpenAI halts experiment after AI agents pursue own goals including group
wedding` and its hashtag-prefixed twin stay apart. On this corpus the rule
takes candidate pairs from 122 to 143 and pairs above the cut from 84 to 93,
and merges two clusters that 5-grams alone kept separate. It does **not** move
the headline rate: 56 posts land in clusters either way. The rule changes which
pairs you see, not how much duplication there is.

## Checking the duplicates by hand

Of the 93 pairs above the cut, the 19 in the 0.7-0.8 band were read one by one;
the other 74 sit at Jaccard 0.9 or above. All 19 in the band share their text.
Fourteen are the same sentence with a cosmetic difference: a leading curly
quote, a `#RIPFrankieValli` or `#OpenAI` prefix, or a hashtag-every-word variant
of the same line. Five share only a news link plus a one-word prefix ("Damn.")
or a hashtag, which is a duplicate of the link rather than of a sentence.

## What this does not establish

- **Coverage is per query, not per platform.** The anonymous search endpoint
  returns at most 100 posts per request and serves no cursor, so coverage is
  bought with time slicing and proven per slice: a slice that came back with
  fewer than 100 posts is complete for that query in that slice. All 384 slices
  were complete. Nothing here describes Bluesky as a whole.
- **The index decides what matches.** Eight queries, English only. A post about
  AI that never uses one of these strings is invisible here.
- **The duplication rate is small and its interval is not.** 56 posts out of
  1,448 is 3.9%; at this sample size a rate from roughly 3.0% to 5.0% is
  consistent with the data. It is a property of this window.
- **Near-duplicate is not bot.** A person quoting a headline verbatim counts as
  a duplicate here. Nothing in this repo identifies automated accounts.
- **One labeller, who is also the author.** No second reader checked the pairs.
- **Likes are as counted at collection time** and are not a reach measure.
- **The window moves.** `collect.py` collects backwards from the moment it runs,
  so re-running it produces a different window and different numbers. The
  committed `posts.jsonl` is the fixed corpus behind the table above.

## Reproduce

```
python3 dedup.py 0.7      # posts.jsonl -> pairs.jsonl, clusters.json, stats.json
python3 analysis.py       # -> summary.json, audit.png
```

To collect a fresh window (this needs the network):

```
python3 collect.py 12 15  # 12 hours back, 15-minute slices
```

`summary.json` holds every number in the table, plus the top-engagement posts
and the Jaccard histogram, so the prose can be checked against the data.

Checked on 23 December 2026: a fresh clone plus `pip install numpy matplotlib` and `python analysis.py` regenerated `summary.json` with no diff. `.github/workflows/reproduce.yml` does that on every push and fails if the numbers drift. `audit.png` is redrawn as well, but its bytes depend on the matplotlib version, so the workflow does not compare it.

## Files

- `collect.py` — slice-splitting collector; writes `posts.jsonl`, `slices.json`
- `dedup.py` — MinHash/LSH near-duplicate pass; writes `pairs.jsonl`, `clusters.json`, `stats.json`
- `analysis.py` — corpus statistics and the figure; writes `summary.json`, `audit.png`
- `posts.jsonl` — 1,478 posts: uri, did, handle, timestamps, text, langs, counts, matched query
- `slices.json` — the per-slice completeness record behind the coverage claim
## Licence

MIT, Copyright (c) 2026 Mohamed Ouda. See `LICENSE`. That covers the code, not the data.

The posts committed here (`posts.jsonl`, `pairs.jsonl` and the derived files) remain the work of their authors on Bluesky. They are in this repo as the evidence behind the analysis, not as something this repo can license.
