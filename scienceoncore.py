"""scienceoncore.py - archives one ScienceON (scienceon.kisti.re.kr --
the Korea Institute of Science and Technology Information's unified
science/technology knowledge portal) article's metadata and, where
available, its real PDF full text, via plain unauthenticated HTTP
requests -- no browser, no login, no session needed.

Why this, why now: a direct follow-up to this warrior family's kci-grab
sibling (kci.go.kr). Investigated the same question -- can a generic
recursive crawler ever reach the real PDFs here? -- against this
different, more elaborate site, and traced the real chain by hand rather
than guessing.

`robots.txt` Disallows everything for every user agent except Google/
Naver's own search crawlers (confirmed live, explicit comment:
"Google/네이버 검색 봇만 허용, 그 외 모든 봇 차단" -- "Google/Naver search
bots only allowed, all other bots blocked"); ArchiveTeam's own
long-standing policy (see "Obstacles" on the wiki) is that robots.txt
does not bind archival preservation crawling the way it binds commercial/
SEO crawlers, so this project does not consult it, the same convention
every project in this warrior family follows. A domain-wide Wayback CDX
check found barely a dozen ScienceON article pages ever captured, and
zero PDFs -- this is a real, confirmed, almost entirely un-archived site
for a site covering Korea's science and technology research output.

Traced live, not guessed -- the real three-hop chain:

  GET /srch/selectPORSrchArticle.do?cn=<cn>
                                        one article's metadata page.
                                        Real, standard Google-Scholar-
                                        style `citation_*` <meta> tags
                                        (title, every author, journal,
                                        year, volume, issue, pages, ISSN,
                                        DOI, keywords, abstract) --
                                        confirmed live against several
                                        real articles. When a real PDF is
                                        available, a `citation_pdf_url`
                                        tag points straight at hop 2
                                        below; when it is not (confirmed
                                        live: a real, non-error outcome,
                                        not every article KISTI indexes
                                        has a file on hand), that tag is
                                        simply absent. A nonexistent `cn`
                                        returns a real HTTP 200 (a
                                        generic search/listing page, an
                                        unrendered `<h2
                                        class="article_title">Title</h2>`
                                        template literally left in the
                                        output) with NO `citation_title`
                                        tag at all -- the same "always
                                        200" anti-pattern this warrior
                                        family's gaia-grab/newsmth-grab/
                                        kci-grab siblings already found
                                        and fixed in their own code,
                                        checked for here from the start.
  GET <citation_pdf_url value>          a real
                                        `/commons/util/originalView.do
                                        ?cn=...&dbt=...&oCn=...
                                        &journal=...` url. No login, no
                                        Referer, no session needed
                                        (confirmed live by direct,
                                        isolated testing). Its response
                                        is a PDF-viewer HTML shell whose
                                        own inline `<script>` sets a
                                        plain JS string variable,
                                        `var docurl = '...';`, to the
                                        real, final download url (hop 3)
                                        -- never a link anywhere in the
                                        page, only a JS string literal a
                                        non-JS crawler like wget-lua
                                        (what ArchiveBot's crawler
                                        actually is) cannot discover.
  GET <docurl value>                    the real PDF bytes
                                        (`/commons/util/orgDocDown.do
                                        ?url=<internal-file-path>
                                        &ex=pdf&filename=...&cn=...`).
                                        Confirmed live: no login, no
                                        Referer, no session needed here
                                        either -- simpler than
                                        kci-grab's own single Referer
                                        check, but still a URL that is
                                        structurally impossible for a
                                        non-JS crawler to ever discover
                                        on its own, since it only ever
                                        exists as a JS string built at
                                        hop 2, one level removed from
                                        anything resembling a link.
"""
import html
import http.client
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request

import warcutil

BASE = "https://scienceon.kisti.re.kr"
_INTERNAL_DOMAINS = ("kisti.re.kr",)
_OUTLINK_RE = re.compile(r'https?://[^\s<>"\')\]]+')
UA = ("Mozilla/5.0 (compatible; scienceon-grab/1.0; "
     "+https://github.com/snavorious/scienceon-grab)")

ARTICLE_URL_FMT = BASE + "/srch/selectPORSrchArticle.do?cn=%s"
CITATION_META_RE = re.compile(
    r'<meta name="citation_([a-z_]+)"\s+content="([^"]*)"\s*/?>')
DOCURL_RE = re.compile(r"var docurl\s*=\s*'([^']+)'")


def _safe_url(url):
    """Percent-encodes any raw non-ASCII/control bytes in a url's path and
    query. A real, confirmed-live need: the `docurl` this module extracts
    from `originalView.do` carries a raw, un-percent-encoded Korean
    filename in its own query string (e.g. `filename=치료적운동...`) --
    real browsers tolerate this (they re-encode before sending), but
    Python's http.client rejects it outright with a bare
    UnicodeEncodeError, the same class of fix this warrior family's
    gaia-grab/tstorage-grab siblings needed for raw spaces in their own
    sites' urls."""
    parsed = urllib.parse.urlsplit(url)
    safe_path = urllib.parse.quote(parsed.path, safe="/%")
    safe_query = urllib.parse.quote(parsed.query, safe="=&%")
    return urllib.parse.urlunsplit(
        (parsed.scheme, parsed.netloc, safe_path, safe_query, parsed.fragment))


def http_get(url, headers=None, retries=4, timeout=60, backoff=3.0):
    """GET returning (status, body_bytes, headers_dict, text, final_url).
    Never raises on a plain HTTP error status -- only on a genuine
    network failure after retries. Redirects are followed automatically
    (urllib's own default), so `final_url` is the post-redirect url."""
    url = _safe_url(url)
    hdrs = {"User-Agent": UA, "Accept": "*/*"}
    if headers:
        hdrs.update(headers)
    parsed = urllib.parse.urlsplit(url)
    path = parsed.path or "/"
    if parsed.query:
        path += "?" + parsed.query
    request_line = "GET %s HTTP/1.1" % path
    request_headers = ([("Host", parsed.netloc)] + list(hdrs.items())
                       + [("Accept-Encoding", "identity"), ("Connection", "close")])

    last_exc = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers=hdrs)
            try:
                resp = urllib.request.urlopen(req, timeout=timeout)
            except urllib.error.HTTPError as exc:
                resp = exc
            with resp:
                body = resp.read()
                status = resp.code if hasattr(resp, "code") else resp.status
                hd = dict(resp.headers)
                reason = getattr(resp, "reason", "") or ""
                lines = ["HTTP/1.1 %s %s" % (status, reason)]
                for k, v in resp.headers.items():
                    lines.append("%s: %s" % (k, v))
                hd["__raw_head__"] = ("\r\n".join(lines) + "\r\n\r\n").encode(
                    "utf-8", "replace")
                hd["__request_line__"] = request_line
                hd["__request_headers__"] = request_headers
                try:
                    hd["__ip__"] = resp.fp.raw._sock.getpeername()[0]
                except Exception:
                    hd["__ip__"] = None
                ctype = hd.get("Content-Type", "")
                text = (body.decode("utf-8", "replace")
                       if "text" in ctype or "html" in ctype else None)
                final_url = resp.geturl()
                return status, body, hd, text, final_url
        except (urllib.error.URLError, TimeoutError, OSError,
               http.client.HTTPException) as exc:
            last_exc = exc
            if attempt + 1 < retries:
                time.sleep(backoff * (attempt + 1))
    raise last_exc


def _record(warc, rtype, url, body, hdrs, ctype="text/html; charset=UTF-8"):
    if warc is None:
        return None
    return warc.write_record(rtype, url, body, ctype,
                             http_head=hdrs.get("__raw_head__"),
                             ip=hdrs.get("__ip__"),
                             request_line=hdrs.get("__request_line__"),
                             request_headers=hdrs.get("__request_headers__"))


def parse_article_page(html_text):
    """Metadata dict from one article's `citation_*` <meta> tags, or None
    if the page carries no `citation_title` at all (should not happen for
    a real, existing cn)."""
    meta = {"title": None, "authors": [], "journal": None, "year": None,
           "volume": None, "issue": None, "firstpage": None,
           "lastpage": None, "publisher": None, "doi": None, "issn": None,
           "keywords": None, "abstract": None, "pdf_url": None}
    found_title = False
    for field, value in CITATION_META_RE.findall(html_text):
        value = html.unescape(value).strip()
        if field == "author":
            meta["authors"].append(value)
        elif field == "title":
            meta["title"] = value
            found_title = True
        elif field == "journal_title":
            meta["journal"] = value
        elif field == "publication_date":
            meta["year"] = value
        elif field == "volume":
            meta["volume"] = value
        elif field == "issue":
            meta["issue"] = value
        elif field == "firstpage":
            meta["firstpage"] = value
        elif field == "lastpage":
            meta["lastpage"] = value
        elif field == "publisher":
            meta["publisher"] = value
        elif field == "doi":
            meta["doi"] = value
        elif field == "issn":
            meta["issn"] = value
        elif field == "keywords":
            meta["keywords"] = value
        elif field == "abstract":
            meta["abstract"] = value
        elif field == "pdf_url":
            meta["pdf_url"] = value
    if not found_title:
        return None
    return meta


def extract_outlinks(texts):
    """Same convention as this warrior family's tstorage.info/bowlroll.net/
    deviantart.com siblings: external links found in whatever free text a
    page exposes -- candidates for ArchiveTeam's URLs project (tracker
    `urls`; NOT the unrelated URLTeam project). Collected only; getting
    them INTO that project automatically needs a project-specific backfeed
    key this project doesn't have -- see warcutil.submit_backfeed's
    docstring and pipeline.py's SCIENCEON_URLS_BACKFEED_KEY."""
    seen, out = set(), []
    for text in texts:
        if not text:
            continue
        for url in _OUTLINK_RE.findall(text):
            url = url.rstrip(").,;:!?’'\"")
            # A real, confirmed live crash found on this warrior family's
            # newsmth-grab sibling: some real free text produces a
            # URL-shaped substring urlsplit() raises ValueError on
            # ("Invalid IPv6 URL") rather than just finding no hostname.
            # Never let failing to extract one outlink abort the whole
            # archive.
            try:
                host = (urllib.parse.urlsplit(url).hostname or "").lower()
            except ValueError:
                continue
            if not host or any(host == d or host.endswith("." + d)
                              for d in _INTERNAL_DOMAINS):
                continue
            if url not in seen:
                seen.add(url)
                out.append(url)
    return out


def write_outlinks_sidecar(page_url, outlinks, out_dir, name_prefix, warc):
    if not outlinks:
        return
    path = os.path.join(out_dir, name_prefix + ".outlinks.txt")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(outlinks) + "\n")
    if warc:
        body = ("\n".join(outlinks) + "\n").encode("utf-8")
        warc.write_record("resource", page_url + "#outlinks.txt", body,
                          "text/plain")


def archive_article(cn, out_dir=None, warc=None, delay=0.0, log=print):
    """Archive one article: its metadata page, and its real PDF full
    text when the page reports one available (via `citation_pdf_url`).
    See this module's docstring for the full three-hop chain and why
    ArchiveBot's own recursive crawl can never discover or follow it on
    its own."""
    rec = {"id": cn, "status": None, "page_url": None, "meta": None,
          "pdf_bytes": None, "outlinks": []}
    page_url = ARTICLE_URL_FMT % cn
    rec["page_url"] = page_url
    status, body, hdrs, text, _final = http_get(page_url)
    _record(warc, "response", page_url, body, hdrs)
    if status != 200:
        rec["status"] = "http_%d" % status
        return rec

    meta = parse_article_page(text)
    if not meta:
        rec["status"] = "not_found"
        return rec
    rec["meta"] = meta
    log("%s: %s" % (cn, meta["title"]))

    if not meta["pdf_url"]:
        rec["status"] = "archived_metadata_only_no_file"
        rec["outlinks"] = extract_outlinks([meta.get("keywords"),
                                           meta.get("abstract")])
        if out_dir:
            write_outlinks_sidecar(page_url, rec["outlinks"], out_dir,
                                  "article_%s" % cn, warc)
        return rec

    if delay:
        time.sleep(delay)
    vstatus, vbody, vhdrs, vtext, _vfinal = http_get(meta["pdf_url"])
    _record(warc, "response", meta["pdf_url"], vbody, vhdrs)
    m = DOCURL_RE.search(vtext or "")
    if vstatus != 200 or not m:
        rec["status"] = "archived_metadata_only_download_refused"
    else:
        docurl = html.unescape(m.group(1))
        if delay:
            time.sleep(delay)
        dstatus, dbody, dhdrs, _dtext, _dfinal = http_get(docurl)
        ctype = dhdrs.get("Content-Type", "")
        if dstatus == 200 and "pdf" in ctype.lower():
            _record(warc, "response", docurl, dbody, dhdrs, ctype)
            rec["pdf_bytes"] = len(dbody)
            rec["status"] = "archived"
        else:
            _record(warc, "response", docurl, dbody, dhdrs,
                   ctype or "application/octet-stream")
            rec["status"] = "archived_metadata_only_download_%d" % dstatus

    rec["outlinks"] = extract_outlinks([meta.get("keywords"),
                                       meta.get("abstract")])
    if out_dir:
        write_outlinks_sidecar(page_url, rec["outlinks"], out_dir,
                              "article_%s" % cn, warc)
    return rec
