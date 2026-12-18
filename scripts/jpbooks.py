#!/usr/bin/env python3
"""jpbooks.py — jp-books skill 的数据层：查询日文书的来源并验证文件。

零依赖（仅 Python 标准库）。所有命令支持 --format markdown|json（默认 markdown）。

用法:
  jpbooks.py aozora "<作家名>" [--limit 50]
  jpbooks.py commons "<query>" [--limit 20]
  jpbooks.py commons --category "<カテゴリ名>" [--limit 20]
  jpbooks.py ndl "<title>" [--creator "<著者名>"] [--limit 20] [--all]
  jpbooks.py wikisource "<query>" [--limit 20]
  jpbooks.py pd <没年> [--country jp|kr]
  jpbooks.py verify <path> [--json]
  jpbooks.py fetch <url> -o <path> [--max-mb 300]

来源速查与口径见 ../phases/sources.md；著作权规则见 ../phases/copyright.md。
"""

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
import xml.etree.ElementTree as ET

UA = "Mozilla/5.0 jp-books-skill/1.0"
TIMEOUT = 40
RETRIES = 2


class SourceError(RuntimeError):
    """来源不可访问或返回了无法解析的内容。"""


# ---------- HTTP ----------

def fetch_bytes(url, timeout=TIMEOUT, retries=RETRIES):
    req = urllib.request.Request(url, headers={
        "User-Agent": UA,
        "Accept": "application/json, text/xml, text/html;q=0.9, */*;q=0.5",
    })
    last = None
    for attempt in range(retries + 1):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read()
        except urllib.error.HTTPError as exc:
            last = exc
            if exc.code < 500 and exc.code != 429:
                break
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            last = exc
        if attempt < retries:
            time.sleep(1.5 * (attempt + 1))
    raise SourceError(f"请求失败: {url} :: {last}")


def fetch_json(url):
    raw = fetch_bytes(url)
    try:
        return json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise SourceError(f"响应不是有效 JSON: {url} :: {exc}")


def now_iso():
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def strip_tags(text):
    return re.sub(r"<[^>]+>", "", text or "").replace("\u3000", " ").strip()


def norm_name(name):
    return re.sub(r"[\s　・･・=＝]", "", name or "").strip()


def size_text(n):
    if n is None:
        return "-"
    if n >= 1024 * 1024:
        return f"{n / 1024 / 1024:.1f} MB"
    if n >= 1024:
        return f"{n / 1024:.0f} KB"
    return f"{n} B"


def esc(text):
    """Markdown 表格单元转义。"""
    return str(text).replace("|", "\\|").replace("\n", " ")


def table(headers, rows):
    out = ["| " + " | ".join(headers) + " |",
           "|" + "|".join("---" for _ in headers) + "|"]
    for row in rows:
        out.append("| " + " | ".join(esc(c) for c in row) + " |")
    return "\n".join(out)


# ---------- 青空文庫 ----------

AOZORA_INDEX = "https://www.aozora.gr.jp/index_pages/person_all_{kana}.html"
AOZORA_KANA = ["a", "ka", "sa", "ta", "na", "ha", "ma", "ya", "ra", "wa", "zz"]
AUTHOR_ENTRY_RE = re.compile(
    r'<a href="(person\d+\.html)">([^<]+)</a>[^<]*?\(公開中：(\d+)、作業中：(\d+)\)'
)


def pick_author(author_index, name):
    """在作者索引页的 HTML 中按规范化姓名精确匹配。"""
    target = norm_name(name)
    hits = []
    for page_url, html in author_index:
        for m in AUTHOR_ENTRY_RE.finditer(html):
            if norm_name(m.group(2)) == target:
                hits.append({
                    "name": m.group(2).strip(),
                    "person_url": urllib.parse.urljoin(page_url, m.group(1)),
                    "public_count": int(m.group(3)),
                    "draft_count": int(m.group(4)),
                    "index_url": page_url,
                })
    return hits


def parse_author_works(html, base_url):
    """解析作家别作品列表页：返回 (公开中作品, 作业中作品)。"""
    public, draft = [], []
    section = None
    token_re = re.compile(
        r'<h2[^>]*>(.*?)</h2>|href="((?:\.\./)?cards/\d+/card\d+\.html)"[^>]*>(.*?)</a>',
        re.S,
    )
    for m in token_re.finditer(html):
        if m.group(1) is not None:
            section = strip_tags(m.group(1))
            continue
        if section is None or section.startswith("関連"):
            continue
        title = strip_tags(m.group(3))
        if not title:
            continue
        item = {"title": title, "url": urllib.parse.urljoin(base_url, m.group(2))}
        (public if section.startswith("公開中") else draft).append(item)
    return public, draft


def cmd_aozora(args):
    target = norm_name(args.author)
    author_index = []
    for kana in AOZORA_KANA:
        page_url = AOZORA_INDEX.format(kana=kana)
        html = fetch_bytes(page_url).decode("utf-8", "replace")
        author_index.append((page_url, html))
        if pick_author([(page_url, html)], args.author):
            break
    hits = pick_author(author_index, args.author)
    if not hits:
        result = {
            "schema_version": 1, "fetched_at": now_iso(), "source": "aozora",
            "query": args.author, "found": False,
            "message": "作者名不在青空文庫作家列表中（未登録或姓名写法不同；可试假名/旧字）",
        }
        return render(result, args.format, lambda r: (
            f"青空文庫：未找到「{args.author}」。作家索引中无此作者；"
            "这不等于该作品在其他来源不存在。"
        ))
    hit = hits[0]
    page_url = hit["person_url"]
    html = fetch_bytes(page_url).decode("utf-8", "replace")
    public, draft = parse_author_works(html, page_url)
    result = {
        "schema_version": 1, "fetched_at": now_iso(), "source": "aozora",
        "query": args.author, "found": True, "author": hit["name"],
        "person_url": page_url, "public_count": len(public), "draft_count": len(draft),
        "works_public": public[: args.limit], "works_draft": draft[: args.limit],
        "works_public_total": len(public), "works_draft_total": len(draft),
        "truncated": len(public) > args.limit or len(draft) > args.limit,
    }

    def md(r):
        lines = [f"青空文庫：**{r['author']}**（{r['person_url']}）",
                 f"公開中 {r['works_public_total']} 篇 / 作業中 {r['works_draft_total']} 篇"]
        if r["works_public"]:
            lines.append(table(["公開中の作品", "リンク"],
                               [(w["title"], w["url"]) for w in r["works_public"]]))
        if r["works_draft"]:
            lines.append("作業中（未公開，仅供参考）：" + "、".join(w["title"] for w in r["works_draft"]))
        if r["truncated"]:
            lines.append(f"（已截断，--limit {args.limit}）")
        return "\n".join(lines)

    return render(result, args.format, md)


# ---------- Wikimedia Commons ----------

COMMONS_API = "https://commons.wikimedia.org/w/api.php"


def commons_imageinfo(titles):
    if not titles:
        return {}
    url = COMMONS_API + "?" + urllib.parse.urlencode({
        "action": "query", "titles": "|".join(titles), "prop": "imageinfo",
        "iiprop": "url|size|mime|extmetadata", "format": "json",
    })
    data = fetch_json(url)
    out = {}
    for page in data.get("query", {}).get("pages", {}).values():
        info = (page.get("imageinfo") or [None])[0]
        if not info:
            continue
        meta = info.get("extmetadata") or {}
        out[page["title"]] = {
            "title": page["title"],
            "url": info.get("url"),
            "description_url": info.get("descriptionurl"),
            "mime": info.get("mime"),
            "pages": info.get("pagecount"),
            "bytes": info.get("size"),
            "width": info.get("width"), "height": info.get("height"),
            "license": strip_tags((meta.get("LicenseShortName") or {}).get("value", "")) or None,
            "copyrighted": strip_tags((meta.get("Copyrighted") or {}).get("value", "")) or None,
            "categories": strip_tags((meta.get("Categories") or {}).get("value", "")).split("|")[:12],
        }
    return out


def commons_titles(args):
    if args.category:
        url = COMMONS_API + "?" + urllib.parse.urlencode({
            "action": "query", "list": "categorymembers",
            "cmtitle": "Category:" + args.category, "cmtype": "file",
            "cmlimit": args.limit, "format": "json",
        })
        data = fetch_json(url)
        members = data.get("query", {}).get("categorymembers", [])
        return [m["title"] for m in members if str(m.get("title", "")).startswith("File:")], "category"
    def search(term):
        url = COMMONS_API + "?" + urllib.parse.urlencode({
            "action": "query", "list": "search", "srnamespace": "6",
            "srsearch": term, "srlimit": args.limit, "format": "json",
        })
        data = fetch_json(url)
        return [h["title"] for h in data.get("query", {}).get("search", [])], data

    titles, data = search(args.query)
    # 普通检索对日文标题常因分词拿不到结果；退回到 intitle: 前缀再试一次。
    if not titles:
        titles, data = search("intitle:" + args.query)
    return titles, "search"


def cmd_commons(args):
    if not args.query and not args.category:
        raise SystemExit("commons: 需要查询词或 --category")
    titles, mode = commons_titles(args)
    infos = commons_imageinfo(titles)
    items = [infos[t] for t in titles if t in infos]
    result = {
        "schema_version": 1, "fetched_at": now_iso(), "source": "commons",
        "mode": mode, "query": args.query or args.category, "items": items,
    }

    def md(r):
        if not r["items"]:
            return f"Commons：没有命中（{r['mode']}，query={r['query']}）。"
        rows = []
        for it in r["items"]:
            rows.append([
                it["title"], it["pages"] or "-", size_text(it["bytes"]),
                it["mime"] or "-", it["license"] or "-",
                it["url"] or "-",
            ])
        head = table(["文件", "页数", "大小", "类型", "许可", "直链"], rows)
        note = "\nCommons 的 PD 标签不等于目标国公有领域；出版年/版次/来源机构看各文件的描述页。"
        return f"Commons（{r['mode']}）：{len(r['items'])} 个文件\n\n{head}{note}"

    return render(result, args.format, md)


# ---------- 国立国会図書館サーチ ----------

NDL_API = "https://ndlsearch.ndl.go.jp/api/opensearch"
NS = {
    "dc": "http://purl.org/dc/elements/1.1/",
    "dcterms": "http://purl.org/dc/terms/",
    "dcndl": "http://ndl.go.jp/dcndl/terms/",
    "openSearch": "http://a9.com/-/spec/opensearchrss/1.0/",
}


def parse_ndl_xml(raw):
    root = ET.fromstring(raw)
    total = None
    tr = root.find("channel/openSearch:totalResults", NS)
    if tr is not None and (tr.text or "").strip().isdigit():
        total = int(tr.text.strip())
    items = []
    for item in root.findall("channel/item"):
        def text(tag, ns="dc"):
            el = item.find(f"{ns}:{tag}", NS)
            return (el.text or "").strip() if el is not None else None
        cats = [c.text.strip() for c in item.findall("category") if c.text and c.text.strip()]
        items.append({
            "title": text("title"),
            "creator": text("creator"),
            "publisher": text("publisher"),
            "issued": text("issued", "dcterms"),
            "link": (item.findtext("link") or "").strip() or None,
            "categories": cats,
            "description": text("description") or None,
        })
    return total, items


def cmd_ndl(args):
    params = {"title": args.title, "cnt": min(args.limit * 3, 100), "idx": 1}
    if args.creator:
        params["creator"] = args.creator
    data = fetch_bytes(NDL_API + "?" + urllib.parse.urlencode(params))
    total, items = parse_ndl_xml(data)
    if not args.all:
        items = [it for it in items if any("図書" in c for c in it["categories"])]
    items = items[: args.limit]
    result = {
        "schema_version": 1, "fetched_at": now_iso(), "source": "ndl",
        "query": args.title, "creator": args.creator, "total_hits": total,
        "items": items,
        "note": "公开范围（インターネット公開/館内限定/図書館送信/個人送信）需打开条目页或 dl.ndl.go.jp 确认",
    }

    def md(r):
        if not r["items"]:
            return f"NDLサーチ：无匹配（title={r['query']}）。可去掉 --creator 或换作者写法。"
        rows = [[it["title"], it["creator"] or "-", it["issued"] or "-",
                 it["publisher"] or "-", it["link"] or "-"] for it in r["items"]]
        head = table(["题名", "著者", "年", "出版者", "链接"], rows)
        return (f"NDLサーチ：共 {r['total_hits']} 条（本页 {len(r['items'])} 条）\n\n{head}\n\n"
                "公开范围与在线阅览方式请打开条目页确认。")

    return render(result, args.format, md)


# ---------- ウィキソース ----------

WIKISOURCE_API = "https://ja.wikisource.org/w/api.php"


def cmd_wikisource(args):
    url = WIKISOURCE_API + "?" + urllib.parse.urlencode({
        "action": "query", "list": "search", "srsearch": args.query,
        "srlimit": args.limit, "format": "json",
    })
    data = fetch_json(url)
    hits = data.get("query", {}).get("search", [])
    items = [{
        "title": h["title"],
        "url": "https://ja.wikisource.org/wiki/" + urllib.parse.quote(h["title"].replace(" ", "_")),
        "snippet": strip_tags(h.get("snippet", "")),
    } for h in hits]
    result = {
        "schema_version": 1, "fetched_at": now_iso(), "source": "wikisource",
        "query": args.query, "items": items,
        "note": "检索命中包含提及该词的其他文章；要确认全文请打开条目页并核对著作权模板",
    }

    def md(r):
        if not r["items"]:
            return f"ウィキソース：没有命中（query={r['query']}）。"
        rows = [[it["title"], it["url"]] for it in r["items"]]
        return ("ウィキソース（标题/正文检索，含提及）：\n\n"
                + table(["条目", "链接"], rows)
                + "\n\n命中≠全文；请打开确认是否存在作品本体与 PD 模板。")

    return render(result, args.format, md)


# ---------- 著作权保护期 ----------

def pd_year(death_year, country="jp"):
    """返回 (是否已进入公有领域, 进入公有领域的日期字符串或 None)。"""
    if country == "jp":
        # 2018-12-30 施行：施行前已按旧法（死后 50 年）满期的保持满期；否则改为死后 70 年。
        if death_year <= 1967:
            return True, None
        return False, f"{death_year + 71}-01-01"
    if country == "kr":
        # 韩国：2013 年延长前已满期（1963-01-01 前去世，即 50 年规则满期）的保持 PD。
        if death_year <= 1962:
            return True, None
        return False, f"{death_year + 71}-01-01"
    raise ValueError("country 仅支持 jp / kr")


def cmd_pd(args):
    today = dt.date.today()
    results = {}
    for country in ("jp", "kr"):
        already, pd_from = pd_year(args.death, country)
        if already:
            results[country] = {"already_public_domain": True, "pd_from": None}
        else:
            results[country] = {
                "already_public_domain": False,
                "pd_from": pd_from,
                "protected_until": f"{int(pd_from[:4]) - 1}-12-31",
                "is_public_domain_now": today.isoformat() >= pd_from,
            }
    result = {
        "schema_version": 1, "fetched_at": now_iso(), "source": "copyright-term",
        "death_year": args.death, "countries": results,
        "notes": [
            "日本：死后 70 年（2018-12-30 施行），施行（2018-12-30）前已按死后 50 年满期的作品保持 PD。",
            "韩国：1963-01-01 前去世者按旧 50 年规则已满期；其余为死后 70 年。",
            "美国等出版年基准的国家未计算；外国作品还可能涉及战时加算等规则。",
            "来源站点的 PD 标签不改变目标国法律状态。",
        ],
    }

    def md(r):
        jp = r["countries"]["jp"]
        kr = r["countries"]["kr"]
        def line(c, name):
            if c["already_public_domain"]:
                return f"- {name}：按现行规则已进入公有领域（旧法 50 年期满，不复活）"
            status = "已进入" if c["is_public_domain_now"] else "仍在保护期"
            return f"- {name}：{status}，公有领域起始 {c['pd_from']}（保护至 {c['protected_until']}）"
        return (f"没年 {r['death_year']}：\n" + line(jp, "日本") + "\n" + line(kr, "韩国")
                + "\n\n" + "\n".join(f"- {n}" for n in r["notes"]))

    return render(result, args.format, md)


# ---------- 文件验证 ----------

PDF_PAGE_RE = re.compile(rb"/Type\s*/Page\b")


def detect_kind(data):
    head = data[:1024]
    if b"%PDF-" in head:
        return "pdf"
    if head.lstrip()[:64].lower().startswith((b"<!doctype", b"<html")):
        return "html"
    if head[:4] == b"PK\x03\x04":
        return "zip"
    return "unknown"


def pdf_page_count(data):
    """优先 pypdf；没有则用对象正则估算（可能漏算对象流里的页）。"""
    try:  # pragma: no cover - 取决于环境
        from pypdf import PdfReader  # type: ignore
        import io
        return len(PdfReader(io.BytesIO(data)).pages), "pypdf"
    except Exception:
        pass
    try:
        from PyPDF2 import PdfReader  # type: ignore
        import io
        return len(PdfReader(io.BytesIO(data)).pages), "PyPDF2"
    except Exception:
        pass
    return len(PDF_PAGE_RE.findall(data)), "regex(可能低估)"


def inspect_file(path):
    size = os.path.getsize(path)
    with open(path, "rb") as fh:
        data = fh.read()
    kind = detect_kind(data)
    info = {
        "path": os.path.abspath(path), "bytes": size, "size_text": size_text(size),
        "kind": kind, "sha256": hashlib.sha256(data).hexdigest(),
    }
    if kind == "zip":
        try:
            with zipfile.ZipFile(path) as zf:
                names = zf.namelist()
            info["entries"] = len(names)
            info["epub"] = any(n.startswith("META-INF/") for n in names)
        except zipfile.BadZipFile:
            info["kind"] = "zip_broken"
    elif kind == "pdf":
        pages, method = pdf_page_count(data)
        info["pages"] = pages
        info["pages_method"] = method
        info["encrypted"] = b"/Encrypt" in data
    return info


def verify_text(info):
    kind = info["kind"]
    if kind == "html":
        return "❌ 这是 HTML 页面（错误页/登录页/验证页），不是书。"
    if kind == "unknown":
        return "❌ 无法识别的文件头（既不是 %PDF- 也不是 ZIP/EPUB）。"
    if kind == "zip_broken":
        return "❌ ZIP/EPUB 结构损坏。"
    if kind == "pdf":
        parts = [f"✅ PDF：{info['pages']} 页（{info['pages_method']}），{info['size_text']}"]
        if info.get("encrypted"):
            parts.append("⚠️ 含 /Encrypt（可能加密或仅权限限制）")
        parts.append("抽页确认版次与卷册后再交付")
        return "；".join(parts)
    if kind == "zip":
        label = "EPUB" if info.get("epub") else "ZIP"
        return f"✅ {label}：{info.get('entries', '?')} 个条目，{info['size_text']}"
    return ""


def cmd_verify(args):
    if not os.path.isfile(args.file):
        raise SystemExit(f"verify: 文件不存在: {args.file}")
    info = inspect_file(args.file)
    result = {"schema_version": 1, "fetched_at": now_iso(), "source": "verify", "file": info}
    return render(result, args.format, lambda r: verify_text(r["file"]) + f"\nsha256: {info['sha256']}\n{info['path']}")


def cmd_fetch(args):
    if args.output == "-":
        raise SystemExit("fetch: 需要 -o <path>")
    url = args.url
    max_bytes = args.max_mb * 1024 * 1024
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    tmp = args.output + ".part"
    written = 0
    with urllib.request.urlopen(req, timeout=TIMEOUT) as resp, open(tmp, "wb") as out:
        ctype = resp.headers.get("Content-Type", "")
        while True:
            chunk = resp.read(1024 * 256)
            if not chunk:
                break
            written += len(chunk)
            if written > max_bytes:
                out.close()
                os.remove(tmp)
                raise SystemExit(f"fetch: 超过 --max-mb {args.max_mb}，已中止")
            out.write(chunk)
    kind = detect_kind(open(tmp, "rb").read(2048))
    if kind == "html":
        os.remove(tmp)
        raise SystemExit(f"fetch: 返回的是 HTML（可能是错误页/登录页/验证页），已删除；Content-Type={ctype}")
    os.replace(tmp, args.output)
    info = inspect_file(args.output)
    result = {"schema_version": 1, "fetched_at": now_iso(), "source": "fetch", "url": url,
              "content_type": ctype, "file": info}
    return render(result, args.format,
                  lambda r: f"已下载 {args.output}\n{verify_text(info)}\nsha256: {info['sha256']}")


# ---------- 输出 ----------

def render(result, fmt, md_builder):
    if fmt == "json":
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(md_builder(result))
    return 0


def build_parser():
    p = argparse.ArgumentParser(description="jp-books 数据层：查询日文书的来源并验证文件")
    sub = p.add_subparsers(dest="command", required=True)

    def common(sp, limit_default=None):
        sp.add_argument("--format", choices=["markdown", "json"], default="markdown")
        if limit_default is not None:
            sp.add_argument("--limit", type=int, default=limit_default)

    sp = sub.add_parser("aozora", help="查青空文庫作者及其作品")
    sp.add_argument("author")
    common(sp, 50)
    sp.set_defaults(func=cmd_aozora)

    sp = sub.add_parser("commons", help="搜 Wikimedia Commons 文件或分类")
    sp.add_argument("query", nargs="?")
    sp.add_argument("--category")
    common(sp, 20)
    sp.set_defaults(func=cmd_commons)

    sp = sub.add_parser("ndl", help="查国立国会図書館サーチ（默认只留图书）")
    sp.add_argument("title")
    sp.add_argument("--creator")
    sp.add_argument("--all", action="store_true", help="不过滤非图书条目")
    common(sp, 20)
    sp.set_defaults(func=cmd_ndl)

    sp = sub.add_parser("wikisource", help="搜 ウィキソース")
    sp.add_argument("query")
    common(sp, 20)
    sp.set_defaults(func=cmd_wikisource)

    sp = sub.add_parser("pd", help="按没年算日本/韩国的公有领域起始")
    sp.add_argument("death", type=int)
    sp.add_argument("--country", choices=["jp", "kr"], default="jp",
                    help="保留参数；输出始终同时给 jp 与 kr")
    common(sp)
    sp.set_defaults(func=cmd_pd)

    sp = sub.add_parser("verify", help="校验本地 PDF/EPUB/ZIP 文件")
    sp.add_argument("file")
    common(sp)
    sp.set_defaults(func=cmd_verify)

    sp = sub.add_parser("fetch", help="下载并校验（HTML 会报错，不会当成书）")
    sp.add_argument("url")
    sp.add_argument("-o", "--output", required=True)
    sp.add_argument("--max-mb", type=float, default=300)
    common(sp)
    sp.set_defaults(func=cmd_fetch)

    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except SourceError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1
    except (ET.ParseError, ValueError, KeyError) as exc:
        print(f"错误：无法解析来源响应 :: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
