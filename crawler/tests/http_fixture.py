"""Run HTTP client tests against an ephemeral loopback server, with no internet."""

import os
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ENGLISH_TEXT = (
    "The public library opens its doors every morning and welcomes readers of all ages. "
    "Visitors can borrow books, study local history, or attend a workshop with their neighbours. "
    "Staff members help students find reliable information and explain how to use the catalogue. "
    "The reading room offers a quiet place to think, learn, and discover new ideas."
)
SECOND_ENGLISH_TEXT = (
    "The local museum preserves the history of the town and the people who built it. "
    "Visitors can explore photographs, household objects, and letters written by previous generations. "
    "Teachers bring their students to learn how everyday life has changed over the years. "
    "Volunteers explain the stories behind each collection and help families discover their own history."
)
GERMAN_TEXT = (
    "Die Bibliothek ist ein wichtiger Treffpunkt in unserer Stadt. Jeden Morgen kommen "
    "Menschen hierher, um gemeinsam zu lesen und neue Informationen zu finden. Die Mitarbeiter "
    "helfen bei der Suche nach passenden Zeitungen und wissenschaftlichen Arbeiten. "
    "Kinder lernen die Geschichten verschiedener Menschen kennen und entwickeln eigene Ideen. "
    "In einem ruhigen Raum kann jeder arbeiten, nachdenken und sich auf seine Aufgaben konzentrieren."
)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_GET(self):
        if self.path.startswith("/robots-case/"):
            self.server.robots_case = self.path.removeprefix("/robots-case/")
            self.send_response(204)
            self.end_headers()
            return
        if self.path == "/must-not-follow":
            self.server.followed = True
        if self.path.startswith("/private"):
            self.server.blocked_page_requested = True
        if self.path in ("/slow", "/crawl/slow-start"):
            time.sleep(0.5)
        redirects = {
            "/redirect": (302, "/must-not-follow"),
            "/relative": (301, "../must-not-follow?x=1#part"),
            "/absolute": (303, "https://example.invalid/not-fetched"),
            "/other-scheme": (307, "file:///unused"),
            "/credentials": (308, "https://user:pass@example.invalid/"),
            "/no-location": (302, None),
            "/ok-location": (200, "/must-not-follow"),
            "/not-modified": (304, "/must-not-follow"),
            "/hop": (302, "/ok"),
            "/chain": (301, "/hop"),
            "/loop-a": (302, "/loop-b"),
            "/loop-b": (307, "/loop-a#same-page"),
            "/to-partial": (302, "/partial"),
            "/to-private": (302, "/private/page"),
            "/page-cross-origin": (302, f"http://localhost:{self.server.server_port}/private/page"),
            "/page-cross-public": (302, f"http://localhost:{self.server.server_port}/public"),
            "/crawl/alias": (302, "/crawl/nested/page"),
            "/crawl/alias-two": (301, "/crawl/nested/page"),
            "/crawl/export-alias": (302, "/crawl/export"),
            "/selection/alias": (302, "/selection/list"),
            "/dedup/a-alias": (302, "/dedup/a"),
            "/language/german-alias": (302, "/language/german"),
        }
        default_status = {"/missing": 404, "/empty": 204}.get(self.path, 200)
        status, location = redirects.get(self.path, (default_status, None))
        body = b"x" * 128 if self.path == "/large" else b"<p>Hello</p>"
        crawl_pages = {
            "/selection/list": b'<main>Shared listing text</main><a href="/selection/kept">Useful child</a>',
            "/selection/kept": b'<main>Shared listing text</main>',
            "/crawl/slow-start": b'<main>Slow page</main><nav><a href="/must-not-follow">Next</a></nav>',
            "/crawl/start": b'<title>Start</title><p>Start body</p>'
                            b'<a href="a#first">A</a><a href="a#again">Duplicate</a>'
                            b'<a href="b">B</a><a href="/private/page">Private</a>'
                            b'<a href="http://example.invalid/outside">Outside</a>',
            "/crawl/a": b'<title>A</title><p>Alpha &amp; beta</p>'
                        b'<a href="start">Back</a><a href="deep">Deep</a>',
            "/crawl/b": b'<title>B</title><p>Beta</p>',
            "/crawl/deep": b'<title>Deep</title><p>Deep body</p>',
            "/crawl/nested/page": b'<title>Redirected</title><a href="child">Child</a>',
            "/crawl/nested/child": b'<title>Child</title><p>Child body</p>',
            "/crawl/export": b'<title>Export &quot;title&quot; \\ caf\xc3\xa9</title>'
                             b'<p>First &quot;line&quot; \\ path</p><p>Second caf\xc3\xa9 &#1;</p>',
            "/dedup/z": b'<title>First title</title><p>Same &amp; body</p><a href="from-z">Next</a>',
            "/dedup/a": b'<title>Other title</title><div>Same &amp; <b>body</b></div><a href="from-a">Next</a>',
            "/dedup/from-z": b'<title>Z child</title><p>Unique Z child</p>',
            "/dedup/from-a": b'<title>A child</title><p>Unique A child</p>',
            "/dedup/case": b'<p>Same &amp; Body</p><a href="from-a">Next</a>',
            "/dedup/empty-one": b'<title>Empty one</title>',
            "/dedup/empty-two": b'<title>Empty two</title><body> \t\n&nbsp;<p> &#160; </p>',
            "/content/empty": b'<title>Navigation only</title><main> \t&nbsp; </main>'
                              b'<nav><a href="/content/outside">Useful child</a></nav>'
                              b'<aside>Advert</aside><footer>Footer</footer><p hidden>Hidden</p>'
                              b'<script>Ignored script</script><style>Ignored style</style>'
                              b'<template>Ignored template</template>',
            "/content/page": b'<title>Semantic page</title><header>Site header</header>'
                             b'<nav><a href="/content/outside">Outside</a></nav>'
                             b'<article><header><h1>Heading</h1></header><p>Caf\xc3\xa9 &amp; tea</p>'
                             b'<aside>Advert</aside><footer>Related</footer><p hidden>Hidden</p></article>'
                             b'<footer>Site footer</footer>',
            "/content/copy": b'<title>Copy title</title><nav><a href="/content/copy-child">Copy menu</a></nav>'
                             b'<article><h1>Heading</h1><p>Caf\xc3\xa9 &amp; tea</p></article>',
            "/content/outside": b'<main><p>Other page</p></main>',
            "/content/controls": b'<title>Controls</title><main><form>'
                                 b'<p>Read these instructions.</p>'
                                 b'<select><option>Search Documentation</option>'
                                 b'<option>Search Changelog</option></select>'
                                 b'<p>Keep<button><a href="/content/outside">Control help</a></button>'
                                 b'this text.</p></form></main>',
            "/content/copy-child": b'<p>Copy child</p>',
        }
        body = crawl_pages.get(self.path, body)
        if self.path == "/admission/start":
            body = (b'<p>Admission root</p><a href="/admission/a">A</a>'
                    b'<a href="/admission/a#part">Again</a><a href="mailto:x@example.org">Mail</a>'
                    b'<a href="https://outside.invalid/">Outside</a>'
                    b'<a href="/admission/b">B</a><a href="/admission/c">C</a>')
        elif self.path == "/admission/a":
            body = b'<p>Admission child</p><a href="/deep">Deep</a><a href="mailto:x@example.org">Mail</a>'
        if self.path in ("/balance/a-root", "/balance/b-root"):
            host = "a" if self.path == "/balance/a-root" else "b"
            count = 12 if host == "a" else 3
            body = (f'<main>Host {host} root</main>' + ''.join(
                f'<a href="/balance/{host}/{index}">Child {index}</a>' for index in range(1, count + 1))).encode()
        elif self.path.startswith(("/balance/a/", "/balance/b/")):
            body = f'<p>Unique child {self.path}</p>'.encode()
        language_pages = {
            "/language/english": '<html lang="de"><title>English page</title><header>Site controls</header>'
                                 '<section role="main">' + ENGLISH_TEXT + '</section>',
            "/language/english-two": '<main>' + SECOND_ENGLISH_TEXT + '</main>',
            "/content/h2": '<div>Menu<a href="/content/outside">Outside child</a></div>'
                           '<h2>Library</h2><p>' + ENGLISH_TEXT + '</p>',
            "/content/title-container": '<title>Library</title><div>Menu<a href="/content/outside">Outside</a></div>'
                                        '<div><div><div>Library</div><p>Contents: One, Two</p></div>'
                                        '<p>' + ENGLISH_TEXT + '</p><h1>One</h1><p>First section</p>'
                                        '<h1>Two</h1><p>Second section</p></div>',
            "/content/heading": '<div>Site prelude <a href="/content/outside">Outside child</a></div>'
                                '<section><p>Inner prelude</p><h1>Library</h1><p>' + ENGLISH_TEXT + '</p></section>'
                                '<p>Outer tail</p>',
            "/manifest/large": '<main>' + (ENGLISH_TEXT + ' ') * 400 + '</main>',
            "/language/english-copy": '<main>' + ENGLISH_TEXT + '</main>'
                                      '<nav><a href="/language/english-two">Another page</a></nav>',
            "/language/german": '<html lang="en"><title>' + ENGLISH_TEXT + '</title><main>' + GERMAN_TEXT + '</main>'
                                '<nav><a href="/language/english">English child</a></nav>',
            "/language/german-copy": '<title>Another title</title><article>' + GERMAN_TEXT + '</article>',
            "/language/short": '<title>' + ENGLISH_TEXT + '</title><main>Hello</main><nav>' + ENGLISH_TEXT +
                               '<a href="/language/english-two">Another child</a></nav>',
            "/language/numbers": '<main>' + '12345 -- ' * 50 + '</main>',
        }
        if self.path in language_pages:
            body = language_pages[self.path].encode("utf-8")
        if self.path in ("/crawl/error", "/crawl/plain", "/crawl/untyped", "/crawl/htmlish"):
            body = b'<a href="/must-not-follow">Do not discover</a>'
        if self.path == "/crawl/error":
            status = 404
        encoding_cases = {
            "/encoding/utf8": ("text/html; charset=\"UTF-8\"", b"<title>Caf\xc3\xa9</title><p>UTF-8</p>"),
            "/encoding/undeclared": ("text/html", b"<title>Undeclared</title><p>UTF-8</p>"),
            "/encoding/bom": ("text/html; charset=windows-1252", b"\xef\xbb\xbf<title>BOM</title><p>Clean body</p>"),
            "/encoding/meta": ("text/html", b"<meta charset=windows-1252>"),
            "/encoding/legacy": ("text/html; charset=windows-1252", b"<p>Caf\xe9</p>"),
            "/encoding/broken": ("text/html; charset=utf-8", b"<p>Broken \xff</p>"),
            "/encoding/ambiguous": ("text/html; charset=utf-8; charset=windows-1252", b"<p>Text</p>"),
        }
        encoding_type = None
        if self.path in encoding_cases:
            encoding_type, body = encoding_cases[self.path]
            # Rejected input must never contribute links to the frontier.
            body += b'<a href="/must-not-follow">Do not discover</a>' if self.path not in (
                "/encoding/utf8", "/encoding/undeclared", "/encoding/bom") else b""
        if self.path in ("/robots.txt", "/robots-rules"):
            scenario = self.server.robots_case
            body = b"User-agent: HumanFirstSearch\nDisallow: /private\n"
            status = {"empty": 200, "no-content": 204, "missing": 404, "gone": 410,
                      "forbidden": 403, "rate-limit": 429, "server-error": 503,
                      "not-modified": 304}.get(scenario, 200)
            if scenario in ("empty", "no-content"):
                body = b""
            if self.path == "/robots.txt":
                if scenario == "redirect":
                    status, location = 302, "/robots-rules"
                elif scenario == "cross-origin":
                    status, location = 302, f"http://localhost:{self.server.server_port}/robots-rules"
                elif scenario == "loop":
                    status, location = 302, "/robots.txt"
                elif scenario == "bad-redirect":
                    status, location = 302, "file:///unused"
            if scenario == "slow":
                time.sleep(0.5)
            if scenario == "large":
                body = b"x" * (500 * 1024 + 1)
        if self.path == "/agent":
            body = self.headers.get("User-Agent", "").encode("utf-8")
        if self.path == "/empty":
            body = b""
        self.send_response(status)
        if self.path not in ("/empty", "/crawl/untyped"):
            media_type = "text/plain" if self.path in ("/robots.txt", "/robots-rules") else "text/html"
            media_type = {"/crawl/plain": "text/plain", "/crawl/htmlish": "text/htmlish",
                          "/crawl/nested/page": "Text/HTML"}.get(self.path, media_type)
            self.send_header("Content-Type", encoding_type or media_type + "; charset=utf-8")
        if location is not None:
            self.send_header("Location", location)
        # /large intentionally has no Content-Length to exercise the write limit.
        if self.path != "/large":
            self.send_header("Content-Length", str(100 if self.path == "/partial" else len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass  # The timeout test intentionally closes the connection early.


with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
    server.followed = False
    server.robots_case = "rules"
    server.blocked_page_requested = False
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        env = dict(os.environ, HFS_TEST_BASE_URL=f"http://127.0.0.1:{server.server_port}")
        process_timeout = float(os.environ.get("HFS_TEST_PROCESS_TIMEOUT", "15"))
        result = subprocess.run(sys.argv[1:], env=env, timeout=process_timeout)
        if server.followed:
            raise RuntimeError("Client followed a redirect despite the single-request policy")
        if server.blocked_page_requested:
            raise RuntimeError("Client requested a page forbidden by robots.txt")
        exit_code = result.returncode
    finally:
        server.shutdown()
        thread.join()
sys.exit(exit_code)
