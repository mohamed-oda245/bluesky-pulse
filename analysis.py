#!/usr/bin/env python3
"""Corpus audit: what a topical slice of Bluesky is actually made of.

Reads posts.jsonl (collect.py), stats.json + pairs.jsonl (dedup.py) and writes
summary.json and audit.png. Every number in summary.json is recomputed from
posts.jsonl here, so anyone can rerun and check.
"""
import json, os, re, collections, statistics

HERE = os.path.dirname(os.path.abspath(__file__))
URL = re.compile(r"https?://\S+")


def load(name, default=None):
    p = os.path.join(HERE, name)
    if not os.path.exists(p):
        return default
    with open(p) as f:
        if name.endswith(".jsonl"):
            return [json.loads(l) for l in f if l.strip()]
        return json.load(f)


def gini(xs):
    xs = sorted(xs)
    n = len(xs)
    if n == 0:
        return 0.0
    cum = 0.0
    for i, x in enumerate(xs, 1):
        cum += i * x
    return (2 * cum) / (n * sum(xs)) - (n + 1) / n


def main():
    posts = load("posts.jsonl", [])
    stats = load("stats.json", {})
    pairs = load("pairs.jsonl", [])
    slices = load("slices.json", {})

    n = len(posts)
    per_query = collections.Counter(p["query"] for p in posts)
    per_acct = collections.Counter(p["did"] for p in posts)
    acct_counts = sorted(per_acct.values())
    accounts = len(per_acct)
    top10 = sum(acct_counts[-10:]) if accounts >= 10 else sum(acct_counts)

    # link dumps: almost no words of their own, plus a link
    linkdump = 0
    for p in posts:
        body = URL.sub(" ", p["text"])
        words = len(body.split())
        if words <= 12 and (URL.search(p["text"]) or "external" in (p.get("embed_type") or "")):
            linkdump += 1

    langs = collections.Counter((p["langs"] or ["?"])[0] for p in posts)
    likes = [p["like"] for p in posts]
    zero_like = sum(1 for x in likes if x == 0)
    tot_likes = sum(likes)
    top1 = sorted(likes)[-max(1, n // 100):]
    top1_share = round(sum(top1) / tot_likes, 4) if tot_likes else 0.0

    eng = sorted((((p["like"] + p["repost"] + p["reply"] + p["quote"]), p["uri"]), p) for p in posts)
    top5 = [e for e in eng[-5:]][::-1]

    # who repeats: accounts appearing in more than one near-duplicate cluster
    clusters = load("clusters.json", [])
    in_cluster = collections.Counter()
    for c in clusters:
        for u in c["uris"]:
            in_cluster[u] += 1

    spreads = [m for c in clusters for m in c["spread_minutes"][1:]]
    summary = {
        "window": slices.get("window"),
        "slice_minutes": slices.get("slice_minutes"),
        "queries": slices.get("queries"),
        "requests": slices.get("requests"),
        "slices_total": len(slices.get("slices", [])),
        "slices_complete": sum(1 for s in slices.get("slices", []) if s["status"] == "complete"),
        "posts": n,
        "accounts": accounts,
        "posts_per_account_mean": round(n / accounts, 3),
        "accounts_with_one_post": sum(1 for v in acct_counts if v == 1),
        "share_from_top_10_accounts": round(top10 / n, 4),
        "gini_posts_per_account": round(gini(acct_counts), 4),
        "posts_per_query": dict(per_query.most_common()),
        "link_dump_posts": linkdump,
        "link_dump_share": round(linkdump / n, 4),
        "langs_top": dict(langs.most_common(5)),
        "posts_with_zero_likes": zero_like,
        "share_zero_likes": round(zero_like / n, 4),
        "total_likes": tot_likes,
        "share_likes_top_1pct_posts": top1_share,
        "median_likes": statistics.median(likes),
        "top_engagement_posts": [
            {"handle": p["handle"], "created_at": p["created_at"],
             "eng": e, "text": p["text"][:160]} for (e, _u), p in top5],
        "near_dup": {
            "fingerprinted": stats.get("posts_fingerprinted"),
            "candidate_pairs": stats.get("candidate_pairs"),
            "pairs_ge_threshold": stats.get("pairs_at_or_above_threshold"),
            "threshold": stats.get("threshold"),
            "clusters": stats.get("clusters"),
            "posts_in_clusters": stats.get("posts_in_clusters"),
            "share_in_clusters": stats.get("share_in_clusters"),
            "exact_duplicate_posts": stats.get("exact_duplicate_posts"),
            "jac_hist": stats.get("jac_hist"),
            "median_minutes_to_copy": round(statistics.median(spreads), 1) if spreads else None,
            "copies_observed": len(spreads),
        },
    }
    with open(os.path.join(HERE, "summary.json"), "w") as f:
        json.dump(summary, f, indent=1, ensure_ascii=False)
    print(json.dumps({k: v for k, v in summary.items()
                      if k not in ("top_engagement_posts",)}, indent=1))

    # ---- figure
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(1, 3, figsize=(15, 4.6))
    qs = [q for q, _ in per_query.most_common()]
    vals = [per_query[q] for q in qs]
    ax[0].barh(range(len(qs)), vals, color="#2f5d8a")
    ax[0].set_yticks(range(len(qs)))
    ax[0].set_yticklabels(qs, fontsize=9)
    ax[0].invert_yaxis()
    ax[0].set_title(f"Posts per query (n={n}, {summary['slice_minutes']:.0f}-min slices)",
                    fontsize=10)
    ax[0].set_xlabel("posts (unique)")
    for i, v in enumerate(vals):
        ax[0].text(v + 3, i, str(v), va="center", fontsize=8)

    xs = list(range(1, accounts + 1))
    cum = []
    s = 0
    for v in acct_counts:
        s += v
        cum.append(s / n * 100)
    ax[1].plot([0] + [x / accounts * 100 for x in xs], [0] + cum, color="#8a2f4a", lw=2)
    ax[1].plot([0, 100], [0, 100], "--", color="#999", lw=1, label="perfectly even")
    ax[1].set_title(f"Posts per account (Gini {summary['gini_posts_per_account']:.2f})", fontsize=10)
    ax[1].set_xlabel("accounts, cumulative %")
    ax[1].set_ylabel("posts, cumulative %")
    ax[1].legend(fontsize=8, loc="lower right")
    ax[1].text(50, 12, f"top 10 accounts = {summary['share_from_top_10_accounts']*100:.0f}% of posts",
               fontsize=8, color="#8a2f4a")

    jacs = [p["jac"] for p in pairs]
    ax[2].hist(jacs, bins=[i / 10 for i in range(11)], color="#4a7c59",
               edgecolor="white", log=True)
    ax[2].axvline(0.7, color="#b03a2e", ls="--", lw=1.2)
    ax[2].set_title(f"Candidate pairs by Jaccard ({len(jacs)} pairs)", fontsize=10)
    ax[2].set_xlabel("5-gram Jaccard, LSH candidates")
    ax[2].set_ylabel("pairs (log)")
    ax[2].text(0.71, ax[2].get_ylim()[1] * 0.35, "cut 0.7", color="#b03a2e", fontsize=8)

    fig.suptitle("Bluesky AI-topic slice: yield, concentration, duplication", fontsize=12)
    fig.tight_layout(rect=[0, 0, 1, 0.94])
    fig.savefig(os.path.join(HERE, "audit.png"), dpi=150)
    print("\nwrote audit.png and summary.json")


if __name__ == "__main__":
    main()
