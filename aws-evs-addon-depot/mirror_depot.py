"""Mirror a vLCM online depot (index -> vendor index -> metadata.zip -> payloads).

usage: python -I mirror_depot.py <index-url-file> <outdir> [--get]
The index URL (contains the access token) is read from a file so it never
appears on a command line or in output.
"""
import hashlib
import io
import os
import re
import sys
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from urllib.parse import urljoin

UA = {"User-Agent": "depot-mirror/1.0"}


def fetch(url, dest=None):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=120) as r:
        if dest is None:
            return r.read()
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        tmp = dest + ".part"
        n = 0
        with open(tmp, "wb") as f:
            while True:
                b = r.read(1 << 20)
                if not b:
                    break
                f.write(b)
                n += len(b)
        os.replace(tmp, dest)
        return n


def head(url):
    req = urllib.request.Request(url, headers=UA, method="HEAD")
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, int(r.headers.get("Content-Length") or -1)
    except urllib.error.HTTPError as e:
        return e.code, -1


def strip(tag):
    return tag.split("}")[-1]


def texts(root, name):
    return [e.text.strip() for e in root.iter() if strip(e.tag) == name and e.text]


def main():
    index_url = open(sys.argv[1]).read().strip()
    out = os.path.abspath(sys.argv[2])
    get = "--get" in sys.argv
    root_url = index_url.rsplit("/", 1)[0] + "/"

    def rel(u):
        return u[len(root_url):] if u.startswith(root_url) else re.sub(r"^https?://[^/]+/[^/]+/", "", u)

    def local(u):
        p = os.path.normpath(os.path.join(out, rel(u).replace("/", os.sep)))
        if not p.startswith(out + os.sep):
            raise SystemExit("refusing path outside outdir: " + rel(u))
        return p

    files = []  # (url, expected_size or None)

    raw = fetch(index_url)
    print("index bytes:", len(raw))
    print(raw.decode("utf-8", "replace")[:1500])
    files.append((index_url, len(raw)))
    idx = ET.fromstring(raw)

    vendor_urls = []
    for v in idx.iter():
        if strip(v.tag) != "vendor":
            continue
        d = {strip(c.tag): (c.text or "").strip() for c in v}
        rp = d.get("relativePath", "")
        base = urljoin(root_url, rp + "/" if rp and not rp.endswith("/") else rp)
        vendor_urls.append((d.get("name"), d.get("code"), urljoin(base, d.get("indexfile", "vendor-index.xml"))))

    meta_urls = []
    for name, code, vu in vendor_urls:
        raw = fetch(vu)
        print("\nvendor:", name, code, rel(vu), len(raw), "bytes")
        print(raw.decode("utf-8", "replace")[:1200])
        files.append((vu, len(raw)))
        vx = ET.fromstring(raw)
        for m in vx.iter():
            if strip(m.tag) != "metadata":
                continue
            d = {strip(c.tag): (c.text or "").strip() for c in m}
            if d.get("url"):
                meta_urls.append((urljoin(vu, d["url"]), d))

    for mu, d in meta_urls:
        raw = fetch(mu)
        print("\nmetadata:", rel(mu), len(raw), "bytes", {k: v for k, v in d.items() if k != "url"})
        files.append((mu, len(raw)))
        z = zipfile.ZipFile(io.BytesIO(raw))
        names = z.namelist()
        print("  zip entries:", len(names), names[:25])
        seen = set()
        for n in names:
            if not n.endswith(".xml"):
                continue
            try:
                x = ET.fromstring(z.read(n))
            except ET.ParseError:
                continue
            for rp in texts(x, "relativePath"):
                if rp not in seen:
                    seen.add(rp)
            if n.startswith("bulletins/") or n.startswith("vibs/"):
                continue
        for rp in sorted(seen):
            files.append((urljoin(mu, rp), None))

    print("\n=== file list ===")
    total = 0
    sized = []
    for u, sz in files:
        if sz is None:
            st, sz = head(u)
        else:
            st = 200
        sized.append((u, st, sz))
        if sz > 0:
            total += sz
        print(f"{st} {sz:>12} {rel(u)}")
    print(f"total: {len(sized)} files, {total} bytes ({total/1e6:.1f} MB)")

    if not get:
        return
    print("\n=== download ===")
    for u, st, sz in sized:
        if st != 200:
            print("skip", st, rel(u))
            continue
        dest = local(u)
        n = fetch(u, dest)
        h = hashlib.sha256(open(dest, "rb").read()).hexdigest()
        ok = "ok" if (sz < 0 or n == sz) else f"SIZE MISMATCH expected {sz}"
        print(f"{n:>12} {h[:16]} {ok} {rel(u)}")


if __name__ == "__main__":
    main()
