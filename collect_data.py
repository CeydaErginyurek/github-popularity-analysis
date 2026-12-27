"""
SENG425 Data Science - Final Project
What Makes an Open-Source Project Popular? Stars, Languages and Activity on GitHub

Data collection script.
  1) GitHub REST API  -> ~2,000 public repositories (stratified by stars and creation date)
  2) GitHub REST API  -> contributor count + README text for each repository
  3) Stack Exchange API -> Stack Overflow question count for each programming language

Output (in ./data):
  repos_raw.csv        one row per repository (metadata)
  readmes.jsonl        README text per repository
  so_language_counts.csv  Stack Overflow question counts per language

Usage:
  set the GITHUB_TOKEN environment variable, then:  python collect_data.py
The script saves its progress; if it stops, run it again and it continues where it left off.
"""

import csv
import json
import os
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

import requests

TOKEN = os.environ.get("GITHUB_TOKEN", "").strip()
if not TOKEN:
    sys.exit("GITHUB_TOKEN is not set. See the instructions.")

GH = "https://api.github.com"
HEADERS = {
    "Authorization": f"Bearer {TOKEN}",
    "Accept": "application/vnd.github+json",
    "X-GitHub-Api-Version": "2022-11-28",
    "User-Agent": "seng425-popularity-project",
}
OUT = "data"
os.makedirs(OUT, exist_ok=True)
REPOS_CSV = os.path.join(OUT, "repos_raw.csv")
README_JSONL = os.path.join(OUT, "readmes.jsonl")
SO_CSV = os.path.join(OUT, "so_language_counts.csv")

# ---- Sampling design ---------------------------------------------------------
# Searching only "most starred" repos would give a biased sample (only famous
# projects). Instead we take repos from 5 star ranges x 8 creation periods,
# 50 repos from each cell -> 5 * 8 * 50 = 2,000 repos.
STAR_BUCKETS = ["10..49", "50..199", "200..999", "1000..4999", ">=5000"]
DATE_WINDOWS = [
    ("2016-01-01", "2016-12-31"), ("2017-01-01", "2018-12-31"),
    ("2019-01-01", "2019-12-31"), ("2020-01-01", "2020-12-31"),
    ("2021-01-01", "2021-12-31"), ("2022-01-01", "2022-12-31"),
    ("2023-01-01", "2023-12-31"), ("2024-01-01", "2025-06-30"),
]
PER_CELL = 50
README_MAX_CHARS = 6000

FIELDS = [
    "full_name", "owner_type", "description", "language", "stars", "forks",
    "watchers", "open_issues", "size_kb", "created_at", "updated_at", "pushed_at",
    "license", "topics", "n_topics", "has_wiki", "has_pages", "has_discussions",
    "is_fork", "archived", "default_branch", "homepage", "star_bucket",
    "contributors", "readme_len",
]


def gh_get(url, params=None, raw=False, tries=6):
    """GET with rate-limit handling (primary and secondary limits)."""
    h = dict(HEADERS)
    if raw:
        h["Accept"] = "application/vnd.github.raw"
    for attempt in range(tries):
        try:
            r = requests.get(url, headers=h, params=params, timeout=30)
        except requests.RequestException:
            time.sleep(3 * (attempt + 1))
            continue
        if r.status_code in (403, 429):
            remaining = r.headers.get("X-RateLimit-Remaining")
            if remaining == "0":
                reset = int(r.headers.get("X-RateLimit-Reset", time.time() + 60))
                wait = max(reset - time.time(), 1) + 2
                print(f"  rate limit reached, waiting {int(wait)} s ...")
                time.sleep(wait)
                continue
            retry_after = r.headers.get("Retry-After")
            if retry_after or "secondary" in r.text.lower():
                time.sleep(int(retry_after or 30))
                continue
            return r  # e.g. "contributor list too large"
        if r.status_code >= 500:
            time.sleep(3 * (attempt + 1))
            continue
        return r
    return None


# ---- Step 1: search ----------------------------------------------------------
def search_repos():
    if os.path.exists(REPOS_CSV):
        with open(REPOS_CSV, encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        if len(rows) >= 1500:
            print(f"[1/3] {len(rows)} repos already saved, skipping search.")
            return rows
    seen, rows = set(), []
    for stars in STAR_BUCKETS:
        for start, end in DATE_WINDOWS:
            q = f"stars:{stars} created:{start}..{end} fork:false"
            r = gh_get(f"{GH}/search/repositories",
                       {"q": q, "per_page": PER_CELL, "page": 1})
            if r is None or r.status_code != 200:
                print("  search failed:", q, r.status_code if r else "")
                continue
            items = r.json().get("items", [])
            for it in items:
                if it["full_name"] in seen:
                    continue
                seen.add(it["full_name"])
                lic = (it.get("license") or {}).get("spdx_id") or "None"
                rows.append({
                    "full_name": it["full_name"],
                    "owner_type": it["owner"]["type"],
                    "description": (it.get("description") or "").replace("\n", " "),
                    "language": it.get("language") or "",
                    "stars": it["stargazers_count"],
                    "forks": it["forks_count"],
                    "watchers": it.get("watchers_count", ""),
                    "open_issues": it["open_issues_count"],
                    "size_kb": it.get("size", ""),
                    "created_at": it["created_at"],
                    "updated_at": it["updated_at"],
                    "pushed_at": it.get("pushed_at") or "",
                    "license": lic,
                    "topics": "|".join(it.get("topics") or []),
                    "n_topics": len(it.get("topics") or []),
                    "has_wiki": it.get("has_wiki"),
                    "has_pages": it.get("has_pages"),
                    "has_discussions": it.get("has_discussions"),
                    "is_fork": it.get("fork"),
                    "archived": it.get("archived"),
                    "default_branch": it.get("default_branch"),
                    "homepage": it.get("homepage") or "",
                    "star_bucket": stars,
                    "contributors": "",
                    "readme_len": "",
                })
            print(f"  {q:<55} -> {len(items)} repos (total {len(rows)})")
            time.sleep(2.2)  # search API: 30 requests / minute
    write_rows(rows)
    print(f"[1/3] search done: {len(rows)} repos")
    return rows


def write_rows(rows):
    tmp = REPOS_CSV + ".tmp"
    with open(tmp, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)
    os.replace(tmp, REPOS_CSV)


# ---- Step 2: contributors + README ------------------------------------------
def count_contributors(full_name):
    r = gh_get(f"{GH}/repos/{full_name}/contributors",
               {"per_page": 1, "anon": "true"})
    if r is None:
        return ""
    if r.status_code == 204:
        return 0
    if r.status_code != 200:
        return ""  # e.g. history too large to list
    link = r.headers.get("Link", "")
    m = re.search(r'[?&]page=(\d+)>; rel="last"', link)
    if m:
        return int(m.group(1))
    return len(r.json())


def get_readme(full_name):
    r = gh_get(f"{GH}/repos/{full_name}/readme", raw=True)
    if r is None or r.status_code != 200:
        return ""
    return r.text


def enrich(rows):
    done = set()
    if os.path.exists(README_JSONL):
        with open(README_JSONL, encoding="utf-8") as f:
            for line in f:
                try:
                    done.add(json.loads(line)["full_name"])
                except Exception:
                    pass
    contrib = {}
    for row in rows:
        if row["contributors"] not in ("", None):
            contrib[row["full_name"]] = row["contributors"]
    todo = [r for r in rows if r["full_name"] not in done]
    print(f"[2/3] contributors + README: {len(todo)} repos to go")

    def work(name):
        return name, count_contributors(name), get_readme(name)

    by_name = {r["full_name"]: r for r in rows}
    with open(README_JSONL, "a", encoding="utf-8") as fout, \
            ThreadPoolExecutor(max_workers=4) as ex:
        futures = [ex.submit(work, r["full_name"]) for r in todo]
        for i, fut in enumerate(as_completed(futures), 1):
            name, n_contrib, readme = fut.result()
            by_name[name]["contributors"] = n_contrib
            by_name[name]["readme_len"] = len(readme)
            fout.write(json.dumps({"full_name": name,
                                   "readme": readme[:README_MAX_CHARS]},
                                  ensure_ascii=False) + "\n")
            if i % 50 == 0:
                fout.flush()
                write_rows(rows)
                print(f"  {i}/{len(todo)}")
    # fill readme_len for repos done in an earlier run
    write_rows(rows)
    print("[2/3] done")


# ---- Step 3: Stack Overflow question counts per language ---------------------
SO_TAG = {
    "JavaScript": "javascript", "TypeScript": "typescript", "Python": "python",
    "Java": "java", "C#": "c#", "C++": "c++", "C": "c", "Go": "go",
    "Rust": "rust", "PHP": "php", "Ruby": "ruby", "Swift": "swift",
    "Kotlin": "kotlin", "Dart": "dart", "Scala": "scala", "Shell": "bash",
    "Jupyter Notebook": "jupyter-notebook", "HTML": "html", "CSS": "css",
    "Vue": "vue.js", "R": "r", "Lua": "lua", "Perl": "perl",
    "Objective-C": "objective-c", "Haskell": "haskell", "Elixir": "elixir",
    "Clojure": "clojure", "Julia": "julia", "MATLAB": "matlab",
    "PowerShell": "powershell", "Dockerfile": "dockerfile", "Svelte": "svelte",
    "Zig": "zig", "Nix": "nix", "Vim Script": "vim", "Emacs Lisp": "elisp",
    "SCSS": "sass", "Groovy": "groovy", "OCaml": "ocaml", "Erlang": "erlang",
    "F#": "f#", "Assembly": "assembly", "Solidity": "solidity",
    "HCL": "terraform", "Makefile": "makefile", "CMake": "cmake",
    "Fortran": "fortran", "Nim": "nim", "Crystal": "crystal", "V": "vlang",
    "Elm": "elm", "PureScript": "purescript", "Racket": "racket",
    "Common Lisp": "common-lisp", "Visual Basic .NET": "vb.net",
    "TeX": "latex", "Verilog": "verilog", "VHDL": "vhdl", "Astro": "astro",
    "MDX": "mdx", "Smarty": "smarty", "Blade": "laravel-blade",
}


def collect_so(rows):
    langs = sorted({r["language"] for r in rows if r["language"]})
    pairs = [(l, SO_TAG[l]) for l in langs if l in SO_TAG]
    missing = [l for l in langs if l not in SO_TAG]
    tags = [t for _, t in pairs]
    counts = {}
    for i in range(0, len(tags), 20):
        chunk = tags[i:i + 20]
        url = ("https://api.stackexchange.com/2.3/tags/"
               + ";".join(requests.utils.quote(t, safe="") for t in chunk)
               + "/info")
        r = requests.get(url, params={"site": "stackoverflow", "pagesize": 100},
                         timeout=30)
        if r.status_code != 200:
            print("  Stack Exchange error:", r.status_code, r.text[:200])
            continue
        for it in r.json().get("items", []):
            counts[it["name"]] = it["count"]
        time.sleep(1)
    with open(SO_CSV, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["language", "so_tag", "so_question_count"])
        for lang, tag in pairs:
            w.writerow([lang, tag, counts.get(tag, "")])
        for lang in missing:
            w.writerow([lang, "", ""])
    print(f"[3/3] Stack Overflow counts saved for {len(counts)} languages "
          f"({len(missing)} languages have no matching tag)")


if __name__ == "__main__":
    t0 = time.time()
    r = requests.get(f"{GH}/rate_limit", headers=HEADERS, timeout=30)
    if r.status_code != 200:
        sys.exit(f"Token problem: {r.status_code} {r.text[:200]}")
    print("Token OK. Core requests left this hour:",
          r.json()["resources"]["core"]["remaining"])
    rows = search_repos()
    enrich(rows)
    collect_so(rows)
    print(f"\nAll done in {int((time.time() - t0) / 60)} min. "
          f"Upload the 3 files in the 'data' folder.")
