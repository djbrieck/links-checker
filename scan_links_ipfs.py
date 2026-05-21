#!/usr/bin/env python3

import re
import requests
import time
import json
from typing import List, Dict, Any, Tuple
from urllib.parse import urlparse
import argparse
from bs4 import BeautifulSoup

# Configuration
TIMEOUT_PER_RETRY = 10        # seconds per attempt
MAX_RETRIES = 10              # max attempts for IPFS/IPNS
BACKOFF_FACTOR = 2            # exponential backoff (2^attempt)
IPFS_GATEWAYS = [
    "https://ipfs.io",
    "https://ipfs.cc",
    "https://ipfs.dweb.link",
    "https://gateway.ipfs.io"
]
HEADERS = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/145.0.0.0 Safari/537.36"
}

# Regex patterns
# CID pattern extended to include dots and hyphens (needed for DNSLink-style IPNS keys)
IPFS_PATTERN = r"ipfs://([a-zA-Z0-9\-\.]+)"
IPNS_PATTERN = r"ipns://([a-zA-Z0-9\-\.]+)"
IPFS_OR_IPNS_PATTERN = r"(ipfs|ipns)://([a-zA-Z0-9\-\.]+)"


def extract_links_from_html(html: str) -> List[str]:
    """Extract URLs from HTML."""
    soup = BeautifulSoup(html, 'html.parser')
    links = []
    for tag in soup.find_all(['a', 'link']):
        href = tag.get('href')
        if href and (href.startswith('http') or href.startswith('ipfs://') or href.startswith('ipns://')):
            links.append(href)
    return list(set(links))


def extract_links_from_markdown(md: str) -> List[str]:
    """Extract URLs from Markdown."""
    urls = []

    # FIX: was r'$.*?$$(https?://...)$' which never matched anything.
    # Correct pattern for [text](url) markdown links.
    markdown_links = re.findall(r'\[.*?\]\((https?://[^\s<>"{}|`\)]+)\)', md)
    urls.extend(markdown_links)

    # Extract bare URLs (e.g., https://example.com)
    bare_urls = re.findall(r'https?://[^\s<>"{}|`\)]+', md)
    urls.extend(bare_urls)

    # Extract IPFS/IPNS links (e.g., ipfs://Qm...)
    ipfs_ipns_links = re.findall(r'ipfs://[a-zA-Z0-9\-\.]+|ipns://[a-zA-Z0-9\-\.]+', md)
    urls.extend(ipfs_ipns_links)

    return list(set(urls))


def extract_links_from_json(data: Any) -> List[str]:
    """
    Recursively extract URLs from a JSON structure (dict, list, or scalar).
    Handles nested objects and arrays — not just top-level keys.
    """
    links = []
    top_level_keys = {'url', 'link', 'href', 'uri', 'target', 'source'}

    if isinstance(data, dict):
        for key, value in data.items():
            if key.lower() in top_level_keys and isinstance(value, str):
                if value.startswith('http') or value.startswith('ipfs://') or value.startswith('ipns://'):
                    links.append(value)
            else:
                # Recurse into nested dicts/lists
                links.extend(extract_links_from_json(value))
    elif isinstance(data, list):
        for item in data:
            links.extend(extract_links_from_json(item))
    elif isinstance(data, str):
        # Bare string values that look like URLs
        if data.startswith('http') or data.startswith('ipfs://') or data.startswith('ipns://'):
            links.append(data)

    return list(set(links))


def is_ipfs_or_ipns(url: str) -> bool:
    """Check if URL is IPFS or IPNS."""
    return url.startswith('ipfs://') or url.startswith('ipns://')


def resolve_ipfs_link(ipfs_cid: str, gateway: str) -> Dict[str, Any]:
    """
    Resolve an IPFS CID via a gateway.
    Returns a result dict with status, url, content_type, response_time, etc.
    """
    full_url = f"{gateway}/ipfs/{ipfs_cid}"
    try:
        start_time = time.time()
        response = requests.get(full_url, headers=HEADERS, timeout=TIMEOUT_PER_RETRY)
        elapsed = time.time() - start_time
        if response.status_code == 200:
            return {
                "status": "success",
                "url": full_url,
                "content_type": response.headers.get("content-type", ""),
                "status_code": 200,
                "response_time": elapsed,
                "ipfs_cid": ipfs_cid,
                "data_size": len(response.content),
                "redirected_to": response.headers.get("location", "")
            }
        elif response.status_code == 404:
            return {
                "status": "404",
                "url": full_url,
                "status_code": 404,
                "reason": "CID not found on gateway",
                "response_time": elapsed
            }
        else:
            return {
                "status": "gateway_error",
                "url": full_url,
                "status_code": response.status_code,
                "reason": f"Gateway returned {response.status_code}",
                "response_time": elapsed
            }
    except requests.exceptions.RequestException as e:
        return {
            "status": "timeout_or_error",
            "url": full_url,
            "error": str(e),
            "response_time": None
        }


def resolve_ipns_link(ipns_key: str, gateway: str) -> Dict[str, Any]:
    """
    Resolve an IPNS key via a gateway.
    Returns a result dict with status, url, content_type, response_time, etc.
    """
    full_url = f"{gateway}/ipns/{ipns_key}"
    try:
        start_time = time.time()
        response = requests.get(full_url, headers=HEADERS, timeout=TIMEOUT_PER_RETRY)
        elapsed = time.time() - start_time
        # FIX: was checking status_code == 0, which is impossible for an HTTP response.
        # The first branch now correctly checks for 200.
        if response.status_code == 200:
            return {
                "status": "success",
                "url": full_url,
                "new_cid": None,
                "resolved_url": response.url,  # requests follows redirects; this is the final URL
                "status_code": 200,
                "response_time": elapsed,
                "content_type": response.headers.get("content-type", "")
            }
        elif response.status_code == 404:
            return {
                "status": "404",
                "url": full_url,
                "status_code": 404,
                "reason": "IPNS entry not found",
                "response_time": elapsed
            }
        else:
            return {
                "status": "gateway_error",
                "url": full_url,
                "status_code": response.status_code,
                "reason": f"Unexpected response: {response.status_code}",
                "response_time": elapsed
            }
    except requests.exceptions.RequestException as e:
        return {
            "status": "timeout_or_error",
            "url": full_url,
            "error": str(e),
            "response_time": None
        }


def check_link_status(url: str, retries: int = MAX_RETRIES) -> Dict[str, Any]:
    """
    Check a link's status, with retry/backoff patience for IPFS/IPNS links.
    Returns a detailed result dict.
    """
    if not url or not isinstance(url, str):
        return {
            "url": url,
            "status": "invalid",
            "reason": "Empty or invalid URL",
            "code": None
        }

    url = url.strip()

    # Handle standard HTTP(S) URLs
    if url.startswith('http'):
        try:
            response = requests.get(url, headers=HEADERS, timeout=TIMEOUT_PER_RETRY, allow_redirects=True)
            if response.status_code == 200:
                return {
                    "url": url,
                    "status": "ok",
                    "code": 200,
                    "reason": "Success",
                    "content_type": response.headers.get("content-type", ""),
                    "last_modified": response.headers.get("last-modified", "")
                }
            elif response.status_code == 404:
                return {
                    "url": url,
                    "status": "404",
                    "code": 404,
                    "reason": "Not Found"
                }
            elif response.status_code in [301, 302, 303, 307, 308]:
                # Should be followed automatically, but surface it if not
                return {
                    "url": url,
                    "status": "redirect",
                    "code": response.status_code,
                    "reason": f"Redirect to {response.headers.get('location', 'unknown')}"
                }
            elif response.status_code in [403, 500, 502, 503]:
                return {
                    "url": url,
                    "status": "error",
                    "code": response.status_code,
                    "reason": "Server error or forbidden"
                }
            else:
                return {
                    "url": url,
                    "status": "unknown",
                    "code": response.status_code,
                    "reason": f"Unexpected status code: {response.status_code}"
                }
        except requests.exceptions.RequestException as e:
            return {
                "url": url,
                "status": "timeout_or_error",
                "error": str(e),
                "code": None
            }

    # Handle IPFS or IPNS links
    if is_ipfs_or_ipns(url):
        match = re.search(IPFS_OR_IPNS_PATTERN, url)
        if not match:
            return {
                "url": url,
                "status": "invalid",
                "reason": "Malformed IPFS/IPNS link"
            }

        protocol = match.group(1)  # "ipfs" or "ipns"
        cid = match.group(2)

        if not cid or len(cid) < 4:
            return {
                "url": url,
                "status": "invalid",
                "reason": "Invalid CID (too short)"
            }

        # FIX: use the correct resolver based on protocol (ipns was never called before)
        resolver = resolve_ipfs_link if protocol == "ipfs" else resolve_ipns_link

        for attempt in range(retries):
            for gateway in IPFS_GATEWAYS:
                result = resolver(cid, gateway)
                if result["status"] == "success":
                    return {
                        "url": url,
                        "status": "resolved",
                        "code": 200,
                        "reason": f"Successfully resolved via {gateway}",
                        "ipfs_cid": cid,
                        "response_time": result["response_time"],
                        "content_type": result.get("content_type", ""),
                        "resolved_via": gateway
                    }
                elif result["status"] in ("404", "gateway_error"):
                    continue
                # timeout_or_error: fall through to next gateway/attempt

            # Backoff between full gateway sweeps (not after the last one)
            if attempt < retries - 1:
                time.sleep(BACKOFF_FACTOR ** attempt)

        return {
            "url": url,
            "status": "failed",
            "code": None,
            "reason": f"Failed to resolve after {retries} attempts with all gateways",
            "error": "All gateways failed"
        }

    return {
        "url": url,
        "status": "invalid",
        "reason": "URL is not a valid HTTP, IPFS, or IPNS link"
    }


def scan_links(input_data: str, input_format: str = "html") -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """
    Scan links from input content (HTML, Markdown, or JSON).
    Returns (all_results, bad_links).
    """
    links: List[str] = []

    if input_format.lower() == "html":
        links = extract_links_from_html(input_data)
    elif input_format.lower() == "markdown":
        links = extract_links_from_markdown(input_data)
    elif input_format.lower() == "json":
        try:
            data = json.loads(input_data)
            links = extract_links_from_json(data)
        except json.JSONDecodeError as e:
            print(f"Error parsing JSON: {e}")
            # FIX: return a tuple so callers can always unpack (results, bad_links)
            return [], []
    else:
        raise ValueError("Unsupported input format. Use 'html', 'markdown', or 'json'.")

    # Filter empty or whitespace-only entries
    links = [l for l in links if l and l.strip()]

    results = []
    for url in links:
        result = check_link_status(url)
        results.append({
            "url": url,
            "status": result["status"],
            "code": result.get("code"),
            "reason": result.get("reason"),
            "ipfs_cid": result.get("ipfs_cid"),
            "content_type": result.get("content_type"),
            "response_time": result.get("response_time"),
            "error": result.get("error"),
            "resolved_via": result.get("resolved_via")
        })

    bad_links = [r for r in results if r["status"] in ("404", "failed", "timeout_or_error", "invalid", "error")]

    return results, bad_links


def main():
    parser = argparse.ArgumentParser(
        description="Scan links in HTML, Markdown, or JSON files or strings.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Examples:\n"
            "  python3 scan_links_ipfs.py --input input.md --format markdown\n"
            "  python3 scan_links_ipfs.py --input 'https://example.com' --format html --raw\n"
            "  python3 scan_links_ipfs.py --input input.json --format json"
        )
    )

    parser.add_argument("--input", required=False, default=None,
                        help="Input content: file path, or raw string when --raw is set")
    parser.add_argument("--format", default="html", choices=["html", "markdown", "json"],
                        help="Input format (default: html)")
    # FIX: --raw now correctly bypasses the file-open path entirely
    parser.add_argument("--raw", action="store_true",
                        help="Treat --input value as a raw string, not a file path")
    parser.add_argument("--all", action="store_true",
                        help="Print all scanned links, not just problematic ones")

    args = parser.parse_args()

    if not args.input:
        print("❌ No input provided. Use --input <file> or --input <string> --raw")
        return

    # FIX: check --raw BEFORE attempting to open as a file
    if args.raw:
        content = args.input.strip()
    else:
        try:
            with open(args.input, 'r', encoding='utf-8') as f:
                content = f.read()
        except FileNotFoundError:
            print(f"❌ File '{args.input}' not found. Did you mean to pass --raw?")
            return
        except Exception as e:
            print(f"❌ Error reading file: {e}")
            return

    results, bad_links = scan_links(content, args.format)

    print(f"\n🔍 Scanning {args.format} links...")
    print(f"✅ Total links scanned: {len(results)}")
    print(f"❌ Bad links found: {len(bad_links)}")

    STATUS_ICON = {
        "ok": "✅",
        "resolved": "✅",
        "redirect": "↪️ ",
        "404": "❌",
        "error": "❌",
        "failed": "❌",
        "timeout_or_error": "⏱️ ",
        "invalid": "⚠️ ",
        "unknown": "❓",
    }

    to_print = results if args.all else bad_links
    if to_print:
        print()
        for r in to_print:
            icon = STATUS_ICON.get(r["status"], "❓")
            detail = r.get("reason") or r.get("error") or r["status"]
            print(f"  {icon} [{r['status']}] {r['url']}")
            print(f"       {detail}")
    elif not args.all:
        print("\n🎉 No problematic links found!")

    # Always save full results when there's anything to report
    if results:
        out_file = f"results_{args.format}.json"
        with open(out_file, "w") as f:
            json.dump(results, f, indent=2)
        print(f"\n💾 Full results saved to {out_file}")


if __name__ == "__main__":
    main()
