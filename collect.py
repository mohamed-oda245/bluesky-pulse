#!/usr/bin/env python3
"""Complete-coverage collection of Bluesky posts for a fixed window.

The public search endpoint returns at most 100 posts per request and does not
serve cursors to anonymous callers. So coverage is bought with time slicing:
each query is asked one slice at a time, and any slice that comes back full is
split in half and asked again. A slice that returns fewer than the cap is
treated as complete for that slice. Slices that stay full at the floor width
are marked incomplete and excluded from analysis.

Usage: python3 collect.py [hours_back] [slice_minutes]
"""
import json, sys, time, urllib.request, urllib.parse, datetime as dt, os

ENDPOINT = "https://api.bsky.app/xrpc/app.bsky.feed.searchPosts"
UA = {"User-Agent": "bluesky-duplication-audit/1.0"}
QUERIES = ['"AI agents"', '"prompt engineering"', '"vibe coding"', '"AI engineer"',
           "agentic", '"fine-tuning"', "LLM", "RAG"]
CAP = 100
FLOOR_MIN = 2.5
REQUESTS = {"n": 0, "err": 0}
MAX_REQUESTS = 400


def iso(t):
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def ask(q, start, end):
    params = {"q": q, "limit": str(CAP), "since": iso(start), "until": iso(end),
              "sort": "latest", "lang": "en"}
    url = ENDPOINT + "?" + urllib.parse.urlencode(params)
    delay = 1.0
    for attempt in range(4):
        REQUESTS["n"] += 1
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=25) as r:
                return json.load(r).get("posts", [])
        except Exception as e:
            REQUESTS["err"] += 1
            if attempt == 3:
                print(f"  fail {q} {iso(start)}..{iso(end)}: {e!r}", file=sys.stderr)
                return None
            time.sleep(delay); delay *= 2
    return None


def flatten(p, q):
    rec = p.get("record") or {}
    au = p.get("author") or {}
    emb = rec.get("embed") or {}
    return {
        "uri": p.get("uri"), "cid": p.get("cid"),
        "did": au.get("did"), "handle": au.get("handle"),
        "created_at": rec.get("createdAt"), "indexed_at": p.get("indexedAt"),
        "text": rec.get("text") or "",
        "langs": rec.get("langs") or [],
        "like": p.get("likeCount") or 0, "repost": p.get("repostCount") or 0,
        "reply": p.get("replyCount") or 0, "quote": p.get("quoteCount") or 0,
        "embed_type": emb.get("$type", ""),
        "query": q,
    }


def collect(q, start, end, width, out, slices_log):
    if REQUESTS["n"] >= MAX_REQUESTS:
        return
    posts = ask(q, start, end)
    time.sleep(0.3)
    if posts is None:
        slices_log.append({"q": q, "start": iso(start), "end": iso(end),
                           "n": None, "status": "error"})
        return
    if len(posts) >= CAP and width > FLOOR_MIN:
        mid = start + (end - start) / 2
        collect(q, start, mid, width / 2, out, slices_log)
        collect(q, mid, end, width / 2, out, slices_log)
        return
    status = "complete" if len(posts) < CAP else "incomplete"
    slices_log.append({"q": q, "start": iso(start), "end": iso(end),
                       "n": len(posts), "status": status})
    for p in posts:
        out.append(flatten(p, q))


def main():
    hours = float(sys.argv[1]) if len(sys.argv) > 1 else 4.0
    width = float(sys.argv[2]) if len(sys.argv) > 2 else 10.0
    end = dt.datetime.now(dt.timezone.utc).replace(second=0, microsecond=0)
    start = end - dt.timedelta(hours=hours)
    posts, log = [], []
    print(f"window {iso(start)} .. {iso(end)}  slice {width}min  queries {len(QUERIES)}")
    for q in QUERIES:
        t = start
        while t < end:
            nxt = min(t + dt.timedelta(minutes=width), end)
            collect(q, t, nxt, width, posts, log)
            t = nxt
        done = [s for s in log if s["q"] == q]
        print(f"  {q:22s} slices={len(done):3d} posts={sum(s['n'] or 0 for s in done):4d} "
              f"incomplete={sum(1 for s in done if s['status'] != 'complete')}")

    seen, uniq = set(), []
    for p in posts:
        if p["uri"] in seen:
            continue
        seen.add(p["uri"]); uniq.append(p)
    uniq.sort(key=lambda p: p["created_at"] or "")
    here = os.path.dirname(os.path.abspath(__file__))
    prefix = os.environ.get("OUT_PREFIX", "posts")
    with open(os.path.join(here, prefix + ".jsonl"), "w") as f:
        for p in uniq:
            f.write(json.dumps(p, ensure_ascii=False) + "\n")
    with open(os.path.join(here, prefix + "-slices.json"), "w") as f:
        json.dump({"window": {"start": iso(start), "end": iso(end)},
                   "slice_minutes": width, "queries": QUERIES,
                   "requests": REQUESTS, "slices": log}, f, indent=1)
    comp = [s for s in log if s["status"] == "complete"]
    print(f"raw={len(posts)} unique={len(uniq)} requests={REQUESTS['n']} "
          f"errors={REQUESTS['err']} complete_slices={len(comp)}/{len(log)}")


if __name__ == "__main__":
    main()
