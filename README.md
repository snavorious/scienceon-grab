# scienceon-grab

An ArchiveTeam-style warrior pipeline for
[scienceon.kisti.re.kr](https://scienceon.kisti.re.kr/) (ScienceON), the
Korea Institute of Science and Technology Information's (KISTI) unified
science/technology knowledge portal. Companion seeder: `scienceon-items`.
This is a new, independent project proposal -- it has not gone through
ArchiveTeam's review process. A direct follow-up to this warrior family's
`kci-grab` sibling (kci.go.kr) -- same underlying question ("will a
generic recursive crawler ever reach the real PDFs here?"), a different,
more elaborate site, traced by hand rather than guessed.

## Why this, why now

`robots.txt` Disallows everything for every user agent except Google/
Naver's own search crawlers -- confirmed live, with an explicit operator
comment: "Google/네이버 검색 봇만 허용, 그 외 모든 봇 차단" ("Google/Naver
search bots only, all other bots blocked"). Checked what that's actually
done to this site's own archival coverage: a domain-wide Wayback CDX
query finds roughly 90,000 distinct real article metadata pages ever
crawled (likely via whatever general web-crawl pipeline feeds the
Wayback Machine, since ArchiveBot -- which disregards robots.txt by
policy -- has never been pointed at this domain), but the exact same
check filtered to `mimetype:application/pdf` returns **zero results,
ever**. Tens of thousands of real article pages, for a site covering a
huge share of Korea's published science and technology research, and not
one real PDF behind any of them.

## Scope

Every article's real bibliographic metadata (title, every author,
journal, year, volume, issue, pages, ISSN, DOI, keywords, abstract -- via
the page's own standard, Google-Scholar-style `citation_*` `<meta>`
tags) and, where the page reports one, its real PDF full text. No login
needed for either. This project does not consult `robots.txt`;
ArchiveTeam's own long-standing policy (see "Obstacles" on the wiki) is
that robots.txt does not bind archival preservation crawling the way it
binds commercial/SEO crawlers, the same convention every project in this
warrior family follows.

External links found in an article's own keywords/abstract are also
collected (`outlinks` -- candidates for ArchiveTeam's **URLs** project,
tracker `urls`, IA collection `archiveteam_urls` -- not the older,
unrelated URLTeam project -- see `scienceoncore.extract_outlinks()`).
ArchiveTeam's real, official `*-grab` projects feed these into the URLs
project automatically, at archive time, via a live backfeed API
(`POST https://v1.api.tracker.archiveteam.org/backfeed/legacy/<key>`, confirmed
directly from `deviantart-grab`/`reddit-grab`/`subscene-grab`/
`bufftoon-grab`/`youtube-grab`'s own source) -- this pipeline implements
the identical mechanism (`warcutil.submit_backfeed()`, wired in via
`SCIENCEON_URLS_BACKFEED_KEY`), but ships it **off by default**, because
`<key>` is a project-and-queue-specific credential only ArchiveTeam
issues once a project is actually registered, and this one isn't.

## How it works

Traced live against the real site, not guessed -- a real three-hop
chain, each hop confirmed individually:

```
GET /srch/selectPORSrchArticle.do?cn=<cn>      one article's metadata
                                                (citation_* meta tags,
                                                including citation_pdf_url
                                                when a file exists)
GET <citation_pdf_url value>                   a real originalView.do
                                                viewer page -- no login,
                                                Referer, or session
                                                needed
GET <docurl extracted from that page's JS>     the real PDF bytes --
                                                also no login/Referer/
                                                session needed
```

**Why ArchiveBot's own recursive crawl can never reach the PDF, even
though no login/session/Referer gate exists anywhere in this chain**: the
final `docurl` is never a link anywhere on any page -- it only ever
exists as a plain JavaScript string, `var docurl = '...';`, inside an
inline `<script>` on the *second*-hop page (the viewer page the
`citation_pdf_url` meta tag points at). A non-JS crawler like wget-lua
(what ArchiveBot's crawler actually is) has no way to execute that script
or extract that string -- it was never printed into the page as
something resembling a URL a recursive HTML/link parser could find,
unlike even a plain `<a href>`.

A nonexistent `cn` returns a real HTTP 200 -- a generic search/listing
page with a literal, unrendered `<h2 class="article_title">Title</h2>`
template left in the output and no `citation_title` meta tag at all --
the same "always 200" anti-pattern this warrior family's gaia-grab/
newsmth-grab/kci-grab siblings already found and fixed in their own
code, checked for here from the start. Some real articles genuinely have
no linked file (`citation_pdf_url` simply absent) -- recorded as
metadata-only, not an error. A real, confirmed-live JavaScript encoding
quirk this project's own development found: the final `docurl`'s own
`filename=` query parameter carries a raw, un-percent-encoded Korean
filename that real browsers tolerate but Python's `http.client` rejects
outright with a bare `UnicodeEncodeError` -- fixed in `_safe_url()`
before it was ever shipped, not discovered the hard way in production
(the same class of fix this warrior family's gaia-grab/tstorage-grab
siblings needed for their own sites' raw-space-in-url quirks).

Article ids are not discovered by this pipeline itself -- see
`scienceon-items`'s README for why no bulk, complete discovery mechanism
exists for this particular site (no sitemap, and the real Open API needs
an institutional credential this project doesn't have), and what this
project does instead.

### Before you run this: concurrency and IP visibility

Running this exposes your IP to scienceon.kisti.re.kr and to whatever
tracker/rsync target you configure, same as any crawler.

## Setup instructions

### Docker (recommended)

```
docker build -t scienceon-grab .
docker run scienceon-grab --concurrent 2 YOURNICKHERE
```

### Without Docker

```
pip install -r requirements.txt
python3 -c "import sysconfig,shutil; p=sysconfig.get_paths()['purelib']; \
  shutil.copy('_py310_compat.py', p); \
  open(p+'/_py310_compat.pth','w').write('import _py310_compat')"
run-pipeline --concurrent 2 pipeline.py YOURNICKHERE
```

### Optional: live outlinks submission to ArchiveTeam's URLs project

Unset by default -- outlinks stay sidecar/WARC-only. If this project is
ever registered with ArchiveTeam and issued its own backfeed key for the
URLs project's queue (see "Scope" above for what that key actually is and
why a real one can't be hardcoded here), set it to turn on live,
per-batch submission:

```
export SCIENCEON_URLS_BACKFEED_KEY="urls-the-real-key-archiveteam-issued-this-project"
```

Never set this to another project's real key (e.g. deviantart-grab's own,
visible in its public source) -- that submits this project's discovered
outlinks into a live production queue under someone else's project
identity, without authorization.

## Tests

```
pip install warcio zstandard
python3 tests/test_core.py tests/test_pipeline.py
```

Fully offline (mocked HTML responses, stubbed seesaw).

## Other problems

* **Discovery is only ever partial** (see `scienceon-items`'s own
  README) -- there is no sitemap and no anonymously-usable API, so this
  project's own seeder bootstraps from the roughly 90,000 article ids
  Wayback CDX already knows the HTML pages for (plus whatever an
  operator manually adds), not a complete enumeration of the site.
* **ScienceON spans far more than journal articles** (patents, reports,
  theses, conference proceedings, each wired through its own, different
  JS mechanism -- confirmed live while tracing the one this project
  implements). This project deliberately scopes to the `citation_pdf_url`
  -driven journal-article path, the one fully traced and confirmed; the
  others are a real, acknowledged gap, not silently dropped data this
  project claims to have covered.
* **No real tracker, channel, or project id.** `scienceon-items`'s output
  is a seed file an ArchiveTeam admin (or any volunteer running their own
  tracker) would need to load into a real tracker queue.

## License

MIT.
