#!/usr/bin/env python3
"""Test fixture: serve signed Ubuntu Snapshot metadata, but no selected Python debs.

Bind only to loopback. Do not change index bytes or bypass apt's signature checks.
"""
import http.server
import re
import shutil
import urllib.error
import urllib.parse
import urllib.request

SNAPSHOT = "https://snapshot.ubuntu.com/ubuntu/20261216T000000Z"
MISSING = re.compile(
    r"/pool/main/p/python3\.12/(libpython3\.12-minimal|python3\.12-minimal|"
    r"libpython3\.12-stdlib|python3\.12)_3\.12\.3-1ubuntu0\.18_amd64\.deb"
)
PATH = re.compile(r"/(?:dists|pool)/[a-zA-Z0-9/.+_~:-]+")


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        path = urllib.parse.unquote(self.path)
        if not PATH.fullmatch(path) or ".." in path.split("/"):
            self.send_error(400, "unexpected fixture path")
            return
        if MISSING.fullmatch(path):
            self.send_error(404, "fixture removed this pool file")
            return
        try:
            source = urllib.request.urlopen(SNAPSHOT + urllib.parse.quote(path), timeout=45)
        except urllib.error.HTTPError as error:
            self.send_error(error.code, "upstream snapshot response")
            return
        except OSError:
            self.send_error(502, "upstream snapshot unreachable")
            return
        with source:
            self.send_response(200)
            for name in ("Content-Type", "Content-Length", "Last-Modified"):
                if name in source.headers:
                    self.send_header(name, source.headers[name])
            self.end_headers()
            shutil.copyfileobj(source, self.wfile)


if __name__ == "__main__":
    with http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        print(f"PORT={server.server_port}", flush=True)
        server.serve_forever()
