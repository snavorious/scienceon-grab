#!/usr/bin/env python3
"""Unit tests for scienceoncore.py (no network needed)."""
import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir))
import scienceoncore
import warcutil
from warcutil import WarcWriter

# Trimmed but structurally real HTML, matching what scienceon.kisti.re.kr's
# own pages actually render -- see scienceoncore.py's module docstring for
# where this was confirmed live.
FAKE_ARTICLE_PAGE = (
    '<html><head><title>[논문]Computer Graphics</title>'
    '<meta name="citation_journal_title" content="Journal of the Korean '
    'Society of Physical Medicine" />'
    '<meta name="citation_volume" content="11" />'
    '<meta name="citation_issue" content="1" />'
    '<meta name="citation_publication_date" content="2016" />'
    '<meta name="citation_firstpage" content="71" />'
    '<meta name="citation_lastpage" content="82" />'
    '<meta name="citation_publisher" content="Korean Society" />'
    '<meta name="citation_doi" content="10.13066/kspm.2016.11.1.71" />'
    '<meta name="citation_author" content="Yoo KT" />'
    '<meta name="citation_author" content="Lee HS" />'
    '<meta name="citation_title" content="[논문]Computer Graphics" />'
    '<meta name="citation_issn" content="1975-311x" />'
    '<meta name="citation_keywords" content="Neck pain . Exercise" />'
    '<meta name="citation_abstract" content="PURPOSE: test abstract." />'
    '<meta name="citation_pdf_url" content="http://scienceon.kisti.re.kr/'
    'commons/util/originalView.do?cn=JAKO201612461131787&amp;dbt=JAKO'
    '&amp;oCn=JAKO201612461131787&amp;journal=NJOU00403790" />'
    '</head><body></body></html>'
)

FAKE_ARTICLE_PAGE_NO_FILE = (
    '<html><head><title>[논문]A Theory Paper With No File</title>'
    '<meta name="citation_title" content="A Theory Paper With No File" />'
    '<meta name="citation_journal_title" content="Some Journal" />'
    '</head><body>no citation_pdf_url here</body></html>'
)

FAKE_NOT_FOUND_PAGE = (
    '<html><head><title>과학기술 지식인프라 ScienceON (사이언스온) - '
    '논문 목록</title></head><body>'
    '<h2 class="article_title">Title</h2></body></html>'
)

FAKE_ORIGINAL_VIEW_PAGE = (
    '<html><head><title>원문보기 - ScienceON</title></head><body>'
    '<script>\n'
    "var docurl = 'https://scienceon.kisti.re.kr/commons/util/orgDocDown.do"
    "?url=/soc_img/society/ksphm/DGMHBK/2016/v11n1/DGMHBK_2016_v11n1_71.pdf"
    "&amp;ex=pdf&amp;filename=테스트파일&amp;cn=JAKO201612461131787';\n"
    '$("#vcon").append("<iframe id=\\"pdf1\\" src="+docurl+"></iframe>");\n'
    '</script></body></html>'
)

FAKE_ORIGINAL_VIEW_PAGE_REFUSED = (
    '<html><head><title>원문보기 - ScienceON</title></head><body>'
    '<script>alert("접근 권한이 없습니다.");</script></body></html>'
)

FAKE_PDF_BYTES = b"%PDF-1.6\n%fake pdf bytes for testing\n"


def _fake_response(status, body, extra_headers=None):
    if isinstance(body, str):
        body = body.encode("utf-8")
    hdrs = {"__raw_head__": b"HTTP/1.1 %d X\r\n\r\n" % status,
           "__request_line__": "GET / HTTP/1.1",
           "__request_headers__": [("Host", "scienceon.kisti.re.kr")],
           "__ip__": "127.0.0.1"}
    if extra_headers:
        hdrs.update(extra_headers)
    return status, body, hdrs


def test_safe_url_encodes_raw_non_ascii_bytes():
    """A real, confirmed-live crash: the docurl this module extracts
    carries a raw, un-percent-encoded Korean filename in its own query
    string -- real browsers tolerate this, but Python's http.client
    raises a bare UnicodeEncodeError on it outright."""
    url = ("https://scienceon.kisti.re.kr/commons/util/orgDocDown.do"
          "?url=/x.pdf&filename=테스트&cn=JAKO1")
    safe = scienceoncore._safe_url(url)
    safe.encode("ascii")   # must not raise
    assert "filename=" in safe
    print("test_core: _safe_url percent-encodes a raw non-ASCII filename "
          "so http.client's own ASCII-only request line never raises")


def test_parse_article_page():
    meta = scienceoncore.parse_article_page(FAKE_ARTICLE_PAGE)
    assert meta["title"] == "[논문]Computer Graphics"
    assert meta["authors"] == ["Yoo KT", "Lee HS"]
    assert meta["journal"] == "Journal of the Korean Society of Physical Medicine"
    assert meta["doi"] == "10.13066/kspm.2016.11.1.71"
    assert meta["pdf_url"] == (
        "http://scienceon.kisti.re.kr/commons/util/originalView.do"
        "?cn=JAKO201612461131787&dbt=JAKO&oCn=JAKO201612461131787"
        "&journal=NJOU00403790")
    print("test_core: parse_article_page reads every real citation_* meta "
          "tag, including the citation_pdf_url that starts the real "
          "download chain")


def test_parse_article_page_returns_none_without_citation_title():
    assert scienceoncore.parse_article_page(FAKE_NOT_FOUND_PAGE) is None
    print("test_core: parse_article_page returns None for a page with no "
          "real citation_title -- the \"always 200\" not-found signal")


def test_archive_article_fetches_pdf_through_the_three_hop_chain():
    calls = []

    def fake_http_get(url, headers=None, **kw):
        calls.append(url)
        if "selectPORSrchArticle" in url:
            return _fake_response(200, FAKE_ARTICLE_PAGE) + \
                (FAKE_ARTICLE_PAGE, url)
        if "originalView.do" in url:
            return _fake_response(200, FAKE_ORIGINAL_VIEW_PAGE) + \
                (FAKE_ORIGINAL_VIEW_PAGE, url)
        if "orgDocDown.do" in url:
            return (_fake_response(
                200, FAKE_PDF_BYTES, {"Content-Type": "application/pdf"})
                + (None, url))
        raise AssertionError("unexpected request: %s" % url)

    real = scienceoncore.http_get
    scienceoncore.http_get = fake_http_get
    try:
        rec = scienceoncore.archive_article("JAKO201612461131787", warc=None,
                                            delay=0, log=lambda *_: None)
    finally:
        scienceoncore.http_get = real
    assert rec["status"] == "archived"
    assert rec["pdf_bytes"] == len(FAKE_PDF_BYTES)
    assert len(calls) == 3   # article page, originalView.do, orgDocDown.do
    print("test_core: archive_article follows the real three-hop chain "
          "(article page -> originalView.do -> orgDocDown.do) to the "
          "real PDF bytes, none of it reachable via a plain link")


def test_archive_article_no_file_is_metadata_only():
    def fake_http_get(url, headers=None, **kw):
        return _fake_response(200, FAKE_ARTICLE_PAGE_NO_FILE) + \
            (FAKE_ARTICLE_PAGE_NO_FILE, url)

    real = scienceoncore.http_get
    scienceoncore.http_get = fake_http_get
    try:
        rec = scienceoncore.archive_article("NART10454749", warc=None,
                                            log=lambda *_: None)
    finally:
        scienceoncore.http_get = real
    assert rec["status"] == "archived_metadata_only_no_file"
    assert rec["pdf_bytes"] is None
    print("test_core: an article with no citation_pdf_url is recorded as "
          "metadata-only, not an error")


def test_archive_article_not_found():
    def fake_http_get(url, headers=None, **kw):
        return _fake_response(200, FAKE_NOT_FOUND_PAGE) + \
            (FAKE_NOT_FOUND_PAGE, url)

    real = scienceoncore.http_get
    scienceoncore.http_get = fake_http_get
    try:
        rec = scienceoncore.archive_article("JAKONOTREAL999", warc=None,
                                            log=lambda *_: None)
    finally:
        scienceoncore.http_get = real
    assert rec["status"] == "not_found"
    print("test_core: archive_article recognizes the real, generic "
          "search-listing fallback page (no citation_title at all) as "
          "not_found -- no \"always 200\" anti-pattern left unhandled")


def test_archive_article_download_refused_is_metadata_only():
    def fake_http_get(url, headers=None, **kw):
        if "selectPORSrchArticle" in url:
            return _fake_response(200, FAKE_ARTICLE_PAGE) + \
                (FAKE_ARTICLE_PAGE, url)
        return _fake_response(200, FAKE_ORIGINAL_VIEW_PAGE_REFUSED) + \
            (FAKE_ORIGINAL_VIEW_PAGE_REFUSED, url)

    real = scienceoncore.http_get
    scienceoncore.http_get = fake_http_get
    try:
        rec = scienceoncore.archive_article("JAKO201612461131787", warc=None,
                                            log=lambda *_: None)
    finally:
        scienceoncore.http_get = real
    assert rec["status"] == "archived_metadata_only_download_refused"
    assert rec["pdf_bytes"] is None
    print("test_core: a real viewer page with no real docurl (access "
          "refused) is recorded as metadata-only, distinct from both "
          "not_found and a real success")


def test_extract_outlinks_survives_an_unparseable_url_shaped_string():
    """A real, confirmed live crash found on this warrior family's
    newsmth-grab sibling: urlsplit() can raise ValueError ('Invalid IPv6
    URL') on some real URL-shaped text instead of just finding no
    hostname. One bad match must not swallow the good match right after
    it either."""
    outlinks = scienceoncore.extract_outlinks([
        "bad http://example.com·[FROM: 1.2.3.4] but good "
        "https://real.example/x",
    ])
    assert outlinks == ["https://real.example/x"]
    print("test_core: extract_outlinks skips an unparseable URL-shaped "
          "string instead of crashing, and still finds the good link "
          "after it")


def test_warc_output_shape():
    tmp = tempfile.mkdtemp()
    warc_path = os.path.join(tmp, "test.warc.gz")
    warc = WarcWriter(warc_path, compress="gzip")

    def fake_http_get(url, headers=None, **kw):
        if "selectPORSrchArticle" in url:
            return _fake_response(200, FAKE_ARTICLE_PAGE) + \
                (FAKE_ARTICLE_PAGE, url)
        if "originalView.do" in url:
            return _fake_response(200, FAKE_ORIGINAL_VIEW_PAGE) + \
                (FAKE_ORIGINAL_VIEW_PAGE, url)
        return (_fake_response(
            200, FAKE_PDF_BYTES, {"Content-Type": "application/pdf"})
            + (None, url))

    real = scienceoncore.http_get
    scienceoncore.http_get = fake_http_get
    try:
        scienceoncore.archive_article("JAKO201612461131787", out_dir=tmp,
                                      warc=warc, delay=0,
                                      log=lambda *_: None)
    finally:
        scienceoncore.http_get = real
        warc.close()

    import re as _re
    records = list(warcutil.read_records(warc_path))
    types_ = [_re.search(r"WARC-Type:\s*(\S+)", r[0]).group(1)
             for r in records]
    assert types_ == (["warcinfo"] + ["response", "request"] * 3), types_
    print("test_core: archive_article's three real HTTP transactions "
          "(article page, viewer page, real PDF) are written as proper "
          "WARC response/request pairs")


def main():
    test_safe_url_encodes_raw_non_ascii_bytes()
    test_parse_article_page()
    test_parse_article_page_returns_none_without_citation_title()
    test_archive_article_fetches_pdf_through_the_three_hop_chain()
    test_archive_article_no_file_is_metadata_only()
    test_archive_article_not_found()
    test_archive_article_download_refused_is_metadata_only()
    test_extract_outlinks_survives_an_unparseable_url_shaped_string()
    test_warc_output_shape()
    print("test_core: all assertions passed")


if __name__ == "__main__":
    main()
