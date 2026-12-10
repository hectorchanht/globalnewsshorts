"""Seam: every served page carries the shared Dawn chrome regions of src/dawn-chrome.html,
byte-identical (the component check covers src/dawn-chrome.html against dawnstudio.app).
Run: python3 tests/test_dawn_chrome.py   (exit 0 = ok)"""
import os, re, subprocess, sys, tempfile, shutil

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REG = lambda n: re.compile(rf"<!--dawn-chrome:{n}-->[\s\S]*?<!--/dawn-chrome:{n}-->")


def pages():
    for d, dirs, files in os.walk(ROOT):
        dirs[:] = [x for x in dirs if not x.startswith(".") and x not in ("src", "dist", "node_modules", "tests", "scripts")]
        for f in files:
            if f.endswith(".html"):
                yield os.path.relpath(os.path.join(d, f), ROOT)


def main():
    src = open(os.path.join(ROOT, "src", "dawn-chrome.html"), encoding="utf-8").read()
    want = {}
    for n in ("style", "header", "footer"):
        m = REG(n).search(src)
        assert m and f'data-dawn-chrome="{n}"' in m.group(0), f"src/dawn-chrome.html lost its {n} region"
        want[n] = m.group(0)
    bad, count = [], 0
    for p in pages():
        count += 1
        h = open(os.path.join(ROOT, p), encoding="utf-8").read()
        if p.startswith("embed/"):
            # the embed player is framed into other sites: no site chrome by design
            if 'data-dawn-chrome="header"' in h or 'data-dawn-chrome="footer"' in h:
                bad.append(f"{p}: embed player must stay chrome-free")
            continue
        for n, body in want.items():
            m = REG(n).search(h)
            if not m or m.group(0) != body:
                bad.append(f"{p}: {n} region missing or differs from src/dawn-chrome.html (rebuild)")
        rest = re.sub(r"<!--dawn-chrome:(\w+)-->[\s\S]*?<!--/dawn-chrome:\1-->", "", h)
        rest = re.sub(r"<script\b[\s\S]*?</script>", "", rest)
        if re.search(r"<(header|footer)\b", rest):
            bad.append(f"{p}: hand-rolled <header>/<footer> outside the shared regions")
    assert count > 0, "no pages found"
    # negative: build.py must refuse to render without the regions (no silent chrome-less site)
    tmp = tempfile.mkdtemp()
    try:
        os.makedirs(os.path.join(tmp, "src"))
        open(os.path.join(tmp, "src", "dawn-chrome.html"), "w").write(REG("footer").sub("", src))
        shutil.copy(os.path.join(ROOT, "build.py"), tmp)
        r = subprocess.run([sys.executable, "-c", "import build"], cwd=tmp, capture_output=True, text=True)
        if r.returncode == 0 or "dawn-chrome:footer" not in (r.stderr + r.stdout):
            bad.append("build.py imported without a footer region (should fail loudly)")
    finally:
        shutil.rmtree(tmp)
    for b in bad[:30]:
        print("FAIL", b)
    if bad:
        print(f"dawn-chrome seam: {len(bad)} failure(s)"); sys.exit(1)
    print(f"dawn-chrome seam: OK ({count} pages)")


main()
