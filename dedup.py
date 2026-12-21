#!/usr/bin/env python3
"""Near-duplicate audit of the collected posts.

Pipeline: normalise -> word 5-gram shingles -> 128 MinHash permutations
(blake2b, fixed seed) -> LSH banding (32 bands x 4 rows) -> exact Jaccard on
candidate pairs -> union-find clusters at a Jaccard threshold.

Everything is standard library. Outputs pairs.jsonl, clusters.json, stats.json.
Usage: python3 dedup.py [threshold]
"""
import json, re, sys, hashlib, collections, os

HERE = os.path.dirname(os.path.abspath(__file__))
NUM_HASH = 128
BANDS, ROWS = 32, 4
K = 5
K_SHORT = 3      # short posts: a single extra token shifts every 5-gram
SHORT_TOKENS = int(os.environ.get("SHORT_TOKENS", "15"))
MASK = (1 << 64) - 1
URL = re.compile(r"https?://\S+")
HANDLE = re.compile(r"@[\w.\-]+")
NONWORD = re.compile(r"[^a-z0-9\s]+")


def norm(text):
    t = text.lower()
    t = URL.sub(" ", t)
    t = HANDLE.sub(" ", t)
    t = NONWORD.sub(" ", t)
    return " ".join(t.split())


def shingles(tokens):
    k = K if len(tokens) >= SHORT_TOKENS else K_SHORT
    if len(tokens) <= k:
        return {" ".join(tokens)} if tokens else set()
    return {" ".join(tokens[i:i + k]) for i in range(len(tokens) - k + 1)}


def minhash(sh):
    sig = [MASK] * NUM_HASH
    for s in sh:
        b = s.encode()
        for i in range(NUM_HASH):
            h = int.from_bytes(hashlib.blake2b(b, digest_size=8,
                                               key=str(i).encode()).digest(), "big")
            if h < sig[i]:
                sig[i] = h
    return sig


def jaccard(a, b):
    if not a or not b:
        return 0.0
    inter = len(a & b)
    return inter / (len(a) + len(b) - inter)


def load():
    out = []
    with open(os.path.join(HERE, "posts.jsonl")) as f:
        for line in f:
            p = json.loads(line)
            n = norm(p["text"])
            toks = n.split()
            if len(toks) < 4:          # too short to fingerprint honestly
                continue
            p["_norm"] = n
            p["_sh"] = shingles(toks)
            out.append(p)
    return out


def main():
    thr = float(sys.argv[1]) if len(sys.argv) > 1 else 0.7
    posts = load()
    for p in posts:
        p["_sig"] = minhash(p["_sh"])

    buckets = collections.defaultdict(list)
    for idx, p in enumerate(posts):
        sig = p["_sig"]
        for b in range(BANDS):
            key = (b, tuple(sig[b * ROWS:(b + 1) * ROWS]))
            buckets[key].append(idx)

    cand = set()
    for members in buckets.values():
        if len(members) < 2:
            continue
        for i in range(len(members)):
            for j in range(i + 1, len(members)):
                cand.add((members[i], members[j]))

    pairs = []
    for i, j in cand:
        jac = jaccard(posts[i]["_sh"], posts[j]["_sh"])
        pairs.append({"i": posts[i]["uri"], "j": posts[j]["uri"], "jac": round(jac, 4)})
    pairs.sort(key=lambda x: -x["jac"])

    parent = list(range(len(posts)))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[max(ra, rb)] = min(ra, rb)

    idx_of = {p["uri"]: i for i, p in enumerate(posts)}
    for pr in pairs:
        if pr["jac"] >= thr:
            union(idx_of[pr["i"]], idx_of[pr["j"]])

    groups = collections.defaultdict(list)
    for i, p in enumerate(posts):
        groups[find(i)].append(p)

    clusters = []
    for members in groups.values():
        if len(members) < 2:
            continue
        members.sort(key=lambda p: p["created_at"] or "")
        first = members[0]["created_at"]
        clusters.append({
            "size": len(members),
            "accounts": len({m["did"] for m in members}),
            "first": first,
            "first_uri": members[0]["uri"],
            "first_handle": members[0]["handle"],
            "text": members[0]["text"][:280],
            "spread_minutes": [round(_mins(first, m["created_at"]), 1) for m in members],
            "uris": [m["uri"] for m in members],
        })
    clusters.sort(key=lambda c: (-c["size"], c["first"] or ""))

    dup_posts = sum(c["size"] for c in clusters)
    exact = collections.Counter(p["_norm"] for p in posts)
    exact_dup = sum(v for v in exact.values() if v > 1)

    with open(os.path.join(HERE, "pairs.jsonl"), "w") as f:
        for pr in pairs:
            f.write(json.dumps(pr) + "\n")
    with open(os.path.join(HERE, "clusters.json"), "w") as f:
        json.dump(clusters, f, indent=1, ensure_ascii=False)

    stats = {
        "threshold": thr, "k": f"5-gram, 3-gram under {SHORT_TOKENS} tokens",
        "posts_fingerprinted": len(posts),
        "candidate_pairs": len(pairs),
        "pairs_at_or_above_threshold": sum(1 for p in pairs if p["jac"] >= thr),
        "clusters": len(clusters),
        "posts_in_clusters": dup_posts,
        "share_in_clusters": round(dup_posts / len(posts), 4),
        "exact_duplicate_posts": exact_dup,
        "exact_share": round(exact_dup / len(posts), 4),
        "largest_cluster": clusters[0]["size"] if clusters else 0,
        "accounts_in_largest": clusters[0]["accounts"] if clusters else 0,
        "jac_hist": _hist([p["jac"] for p in pairs]),
    }
    with open(os.path.join(HERE, "stats.json"), "w") as f:
        json.dump(stats, f, indent=1)
    print(json.dumps(stats, indent=1))
    print("\ntop clusters:")
    for c in clusters[:8]:
        print(f"  n={c['size']} accts={c['accounts']} first={c['first'][:16]} "
              f"+{c['spread_minutes'][:6]} | {c['text'][:90]!r}")


def _mins(a, b):
    import datetime as dt
    if not a or not b:
        return 0.0
    fa = a.replace("Z", "+00:00")
    fb = b.replace("Z", "+00:00")
    try:
        return (dt.datetime.fromisoformat(fb) - dt.datetime.fromisoformat(fa)).total_seconds() / 60
    except ValueError:
        return 0.0


def _hist(vals):
    bins = [0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0001]
    out = {}
    for lo, hi in zip(bins, bins[1:]):
        out[f"{lo:.1f}-{hi:.1f}"] = sum(1 for v in vals if lo <= v < hi)
    return out


if __name__ == "__main__":
    main()
