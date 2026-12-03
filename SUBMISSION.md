# Submission notes: scienceon-grab

## 0. Why this, why now

A direct follow-up to this warrior family's `kci-grab` sibling: the same
question ("will a generic recursive crawler ever reach the real PDFs
here?"), asked of a different, more elaborate Korean government-adjacent
research portal, investigated by hand against the real, live site.

`robots.txt` Disallows everything for every user agent except Google/
Naver's own search crawlers, with an explicit operator comment stating
the policy plainly: "Google/네이버 검색 봇만 허용, 그 외 모든 봇 차단"
("Google/Naver search bots only, all other bots blocked"). A domain-wide
Wayback CDX query confirms what that's actually done: roughly 90,000
real article metadata pages have been crawled over the site's history
(plausibly by whatever general web-crawl pipeline feeds the Wayback
Machine, since no ArchiveBot job has ever targeted this domain), but the
exact same check filtered to `mimetype:application/pdf` returns **zero
results, ever**.

## 1. What this project is, in brief

Two repositories, the same two-stage shape every project in this warrior
family uses:

* `scienceon-items` (seeder): bootstraps article ids from Wayback CDX
  (confirmed live, ~90,000 distinct ids) plus an optional
  manually-collected `--extra-ids` file, since the site has no public
  sitemap and its real Open API needs an institutional credential this
  project doesn't have -- documented honestly as a partial, lower-bound
  discovery mechanism, the same convention this warrior family's
  `ogauploader-items` sibling established for an analogous situation.
* `scienceon-grab` (this repo): consumes `article:<cn>` items and
  archives each article's real bibliographic metadata plus, where
  available, its real PDF full text, by replicating the exact real
  three-hop request chain described below directly -- no browser, no JS
  engine, no session state at all needed.

## 2. The real three-hop chain, each hop confirmed individually

1. `GET /srch/selectPORSrchArticle.do?cn=<cn>` -- real, standard
   Google-Scholar-style `citation_*` meta tags; `citation_pdf_url`
   present only when a file exists.
2. `GET <citation_pdf_url value>` -- a real `originalView.do` viewer
   page. Confirmed live: no login, Referer, or session needed.
3. `GET <docurl, a JS string extracted from hop 2's own inline script>`
   -- the real PDF bytes. Confirmed live: no login, Referer, or session
   needed here either.

**Why ArchiveBot's own recursive crawl can never reach the PDF, even
though no access-control gate of any kind exists anywhere in this
chain**: the final `docurl` is never a link on any page -- it exists only
as a plain JavaScript string, `var docurl = '...';`, inside an inline
`<script>` on hop 2's own page. A non-JS crawler like wget-lua (what
ArchiveBot's crawler actually is) cannot execute that script or extract
that string; it was never printed anywhere as something resembling a URL
a recursive link-parser could find.

**A real bug this project's own development found and fixed before ever
shipping, not discovered the hard way in production**: the `docurl`'s own
`filename=` query parameter carries a raw, un-percent-encoded Korean
filename (e.g. `filename=치료적운동...`). Real browsers tolerate this
(they re-encode before sending); Python's `http.client` raises a bare
`UnicodeEncodeError` on it outright. Fixed with `_safe_url()`, the same
class of fix this warrior family's gaia-grab/tstorage-grab siblings
needed for their own sites' raw-space-in-url quirks -- confirmed via a
regression test and a clean live re-run afterward.

## 3. Test status

```
$ python3 tests/test_core.py      # 8 test functions, all pass
$ python3 tests/test_pipeline.py  # 8 test functions, all pass
```

(`scienceon-items` has its own `tests/test_items.py`, 4 test functions,
all pass.) All three suites are fully offline (mocked HTML responses,
stubbed seesaw) and pass on a fresh clone.

**Live-verified against the real site, not just unit-tested**:
`scienceoncore.archive_article()` was run directly against several real
articles during development -- `JAKO201612461131787` (a real paper with
a real, confirmed-downloadable 1.94 MB PDF, fetched through all three
real hops), `NART10454749` (a real article confirmed to have no linked
file at all, a real non-error outcome). A nonexistent cn correctly
returned `not_found` via the site's own real generic-listing fallback
page (no `citation_title` tag at all). `scienceon_items.py --survey` was
run directly against the live Wayback CDX API, confirming the ~90,000
known-article-page / zero-known-PDF split cited above.

**The actual, unmodified ArchiveTeam Warrior appliance (`run-warrior3`)
was run against this project, live, end to end** -- the same standard
this warrior family's other projects' SUBMISSION.md documents, reusing
the exact same mock-tracker/real-rsync-daemon harness. Only those
AT-infrastructure endpoints were mocked; the live scienceon.kisti.re.kr
site was left completely untouched. Three separate runs:

* `article:JAKO201612461131787` -- registered, archived (real 1.94 MB
  PDF fetched via the full three-hop chain described above), uploaded a
  valid WARC via the real rsync daemon under the correct naming
  convention, got a tracker `done` confirmation.
* `article:NART10454749` -- same full cycle, correctly recorded as
  `archived_metadata_only_no_file` (`pdf_bytes: null`) since this real
  article has no linked file, counted as archived (its real metadata was
  captured) rather than a failure.
* `article:JAKONOTREAL999999` (nonexistent) -- correctly raised
  "all 1 sub-item(s) failed; first error: not found / deleted", which
  seesaw correctly treated as a failed item to retry/requeue, never a
  silent false success.

All WARCs confirmed via `warcio`'s own `ArchiveIterator` to carry proper
response/request record shapes for all three real hops. The manifest's
own `archiver` field correctly reads `scienceon-grab/0.1 (warcio/1.8.2)`
from the very first run (no copied-template residue -- the bug this
family's piapro-grab/tianya-grab/newsmth-grab/ogauploader-grab validation
rounds found and fixed in themselves, checked for here from the start).

## 4. Still open

* **No real tracker, channel, or project id.** `scienceon-items`'s output
  is a seed file an ArchiveTeam admin (or any volunteer running their own
  tracker) would need to load into a real tracker queue.
* **Discovery is a known, stated lower bound, not a complete inventory**
  (see §1 and `scienceon-items`'s own README) -- there is no sitemap and
  no anonymously-usable API for this site.
* **Scoped to journal articles specifically.** ScienceON's own JS
  branching (traced directly while developing this project) shows
  patents, reports, theses, and conference proceedings are each wired
  through their own, different access mechanism -- a real, acknowledged
  gap, not silently dropped data this project claims to cover.
