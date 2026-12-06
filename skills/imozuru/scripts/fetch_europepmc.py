"""Fetch one DOI-matched Europe PMC full text through the configured HTTPS proxy."""
import argparse
import os
import urllib.request
import xml.etree.ElementTree as ET
from xml.parsers.expat import ExpatError
from pathlib import Path
import re
import subprocess
import tempfile

import fetch


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sources", type=Path)
    parser.add_argument("name")
    parser.add_argument("pmcid")
    parser.add_argument("doi")
    args = parser.parse_args()
    if not re.fullmatch(r"PMC[1-9][0-9]*", args.pmcid) or not fetch.valid_source_name(args.name):
        parser.error("invalid PMCID or file name")
    url = fetch.EUROPE_PMC_XML.format(args.pmcid) + "?format=xml"
    proxy = os.environ.get("https_proxy") or os.environ.get("HTTPS_PROXY")
    if not proxy:
        parser.error("a configured HTTPS proxy is required")
    if urllib.request.proxy_bypass("www.ebi.ac.uk"):
        parser.error("the configured proxy excludes www.ebi.ac.uk")
    args.sources.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=args.sources) as tmp:
        xml = Path(tmp) / "article.xml"
        result = subprocess.run([
            "curl", "--disable", "--silent", "--show-error", "--fail", "--proto", "=https",
            "--retry", "2", "--retry-max-time", "105", "--connect-timeout", "10",
            "--max-time", "45", "--max-filesize", str(fetch.MAX_BYTES), "--output", str(xml),
            "--write-out", "%{http_code}", url,
        ], capture_output=True, encoding="utf-8")
        print(f"Europe PMC HTTP {result.stdout}")
        try:
            if result.returncode or result.stdout != "200":
                raise ValueError(f"HTTP {result.stdout}, curl {result.returncode}")
            article_url = f"https://pmc.ncbi.nlm.nih.gov/articles/{args.pmcid}/"
            if not fetch.normalize_doi(args.doi):
                raise ValueError("invalid DOI")
            data = xml.read_bytes()
            text = fetch.jats_to_md(data, article_url, url, expected_doi=args.doi)
            body = ET.fromstring(data).find("body")
            if body is None or not any("".join(p.itertext()).strip() for p in body.iter("p")):
                raise ValueError("missing article body")
            md = Path(tmp) / (args.name + ".md")
            md.write_text(text, encoding="utf-8", newline=fetch.SOURCE_NEWLINE)
            code = fetch.verify_and_save(args.name, text, md, md, args.sources)
            message = f"OK\t{args.name}\t{md.name}" if code == 0 else f"FAIL\t{args.name}\tverification failed"
        except (ValueError, OSError, SyntaxError, ExpatError) as exc:
            code = 1
            message = f"FAIL\t{args.name}\t{fetch.clean(str(exc))}"
            print(message)
        fetch.record_fetch(args.sources, args.name, url, message, via="europepmc-proxy")
        return code


if __name__ == "__main__":
    raise SystemExit(main())
