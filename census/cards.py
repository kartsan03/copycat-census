"""Share-card PNGs. Link previews (Open Graph, X) need a raster image, so each name card SVG gets a 1200x630 PNG
beside it, drawn by a headless Chromium when one is installed. A page advertises its card PNG only when the build
wrote it, so no og:image points at a missing file.

    python3 -m census.cards SITE     rasterise every cards/*.svg, then list advertised images that are missing
                                     or not their stated size (exit 1 if any)

The browser: $CENSUS_CHROME, else chromium / google-chrome / headless_shell on PATH, else Playwright's download."""

import argparse
import os
import re
import shutil
import struct
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

CARD_SIZE = (1200, 630)
PNG_MAGIC = b'\x89PNG\r\n\x1a\n'


def browser():
    """Path of a headless-capable Chromium, or None."""
    named = os.environ.get('CENSUS_CHROME')
    if named:
        return named if Path(named).is_file() else None
    for name in ('chromium', 'chromium-browser', 'google-chrome', 'headless_shell'):
        if shutil.which(name):
            return shutil.which(name)
    cache = Path(os.environ.get('PLAYWRIGHT_BROWSERS_PATH') or Path.home() / '.cache' / 'ms-playwright')
    for pattern in ('chromium_headless_shell-*/chrome-linux/headless_shell', 'chromium-*/chrome-linux/chrome'):
        found = sorted(cache.glob(pattern)) if cache.is_dir() else []
        if found:
            return str(found[-1])
    return None


def png_size(path):
    """(width, height) from a PNG's header, or None when the file is missing or not a PNG."""
    try:
        with open(path, 'rb') as handle:
            head = handle.read(24)
    except OSError:
        return None
    if len(head) < 24 or head[:8] != PNG_MAGIC or head[12:16] != b'IHDR':
        return None
    return struct.unpack('>II', head[16:24])


def rasteriser(chrome=None, workers=6, timeout=60):
    """A function jobs -> PNG paths written, each job (svg, png, (width, height)); None without a browser. A PNG that
    does not come out at its size is removed, never left half-drawn."""
    chrome = chrome or browser()
    if not chrome:
        return None

    def one(job):
        svg, png, (width, height) = job
        png = Path(png).resolve()
        png.unlink(missing_ok=True)
        try:
            subprocess.run([chrome, '--headless', '--no-sandbox', '--disable-gpu', '--hide-scrollbars',
                            '--force-device-scale-factor=1', '--default-background-color=00000000',
                            f'--window-size={width},{height}', f'--screenshot={png}', Path(svg).resolve().as_uri()],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=timeout, check=False)
        except (OSError, subprocess.TimeoutExpired):
            pass
        if png_size(png) == (width, height):
            return png
        png.unlink(missing_ok=True)
        return None

    def run(jobs):
        with ThreadPoolExecutor(max_workers=workers) as pool:
            return [png for png in pool.map(one, list(jobs)) if png]
    return run


META = re.compile(r'<meta (?:property="og:image"|name="twitter:image") content="([^"]+)"')


def missing(site, base_url):
    """Advertised images that the built site lacks: [(page, image path)] for every og:image / twitter:image under
    base_url that is not a PNG of CARD_SIZE in site."""
    site, gaps = Path(site), []
    for page in sorted(site.rglob('*.html')):
        for url in sorted(set(META.findall(page.read_text(encoding='utf-8')))):
            if url.startswith(base_url + '/'):
                rel = url[len(base_url) + 1:]
                if png_size(site / rel) != CARD_SIZE:
                    gaps.append((page.relative_to(site).as_posix(), rel))
    return gaps


def main(argv=None):
    from .render import SITE_URL
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('site', type=Path)
    args = parser.parse_args(argv)
    run = rasteriser()
    cards = sorted((args.site / 'cards').glob('*.svg'))
    written = run([(svg, svg.with_suffix('.png'), CARD_SIZE) for svg in cards]) if run else []
    print(f'cards rasterised: {len(written)} of {len(cards)}' + ('' if run else ' (no headless Chromium found)'))
    gaps = missing(args.site, SITE_URL)
    for page, image in gaps:
        print(f'missing advertised image: {page} -> {image}', file=sys.stderr)
    print(f'advertised images missing: {len(gaps)}')
    return 1 if gaps else 0


if __name__ == '__main__':
    raise SystemExit(main())
