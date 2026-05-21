# scan_links_ipfs

A command-line tool for validating links in HTML, Markdown, and JSON files. Supports standard HTTP/HTTPS URLs as well as decentralised `ipfs://` and `ipns://` links, resolving the latter via multiple public gateways with automatic retry and exponential backoff.

## Features

- Extracts and validates links from **HTML**, **Markdown**, and **JSON** input
- Resolves `ipfs://` and `ipns://` links through multiple public gateways
- Retries failed IPFS/IPNS lookups with exponential backoff
- Outputs only problematic links by default, with an `--all` flag to show everything
- Saves full results to a JSON file for further review
- Accepts input as a **file path** or a **raw inline string**

## Requirements

- Python 3.7+
- [requests](https://pypi.org/project/requests/)
- [beautifulsoup4](https://pypi.org/project/beautifulsoup4/)

Install dependencies:

```bash
pip install requests beautifulsoup4
```

## Usage

```
python3 scan_links_ipfs.py --input <file_or_string> [--format <html|markdown|json>] [--raw] [--all]
```

### Arguments

| Argument | Default | Description |
|---|---|---|
| `--input` | *(required)* | File path to scan, or a raw string when `--raw` is set |
| `--format` | `html` | Input format: `html`, `markdown`, or `json` |
| `--raw` | `false` | Treat `--input` as a raw string rather than a file path |
| `--all` | `false` | Print all scanned links, not just problematic ones |

## Examples

Scan a Markdown file and show only broken links (default):
```bash
python3 scan_links_ipfs.py --input links.md --format markdown
```

Scan an HTML file and show all results:
```bash
python3 scan_links_ipfs.py --input page.html --format html --all
```

Scan a JSON file:
```bash
python3 scan_links_ipfs.py --input data.json --format json
```

Pass a raw HTML string directly:
```bash
python3 scan_links_ipfs.py --input '<a href="https://example.com">test</a>' --format html --raw
```

## Output

Results are printed to the terminal with status icons:

| Icon | Status | Meaning |
|---|---|---|
| ✅ | `ok` / `resolved` | Link is reachable |
| ❌ | `404` / `error` / `failed` | Link is broken or unreachable |
| ⏱️ | `timeout_or_error` | Connection timed out or network error |
| ⚠️ | `invalid` | Malformed or unrecognised URL |
| ↪️ | `redirect` | Redirect detected (followed automatically) |
| ❓ | `unknown` | Unexpected HTTP status code |

After each run, full results are written to `results_<format>.json` in the current directory.

### Example terminal output

```
🔍 Scanning markdown links...
✅ Total links scanned: 12
❌ Bad links found: 2

  ❌ [404] https://example.com/old-page
       Not Found
  ⏱️  [timeout_or_error] ipfs://QmXoypizjW3WknFiJnKLwHCnL72vedxjQkDDP1mXWo6uco
       Connection timed out

💾 Full results saved to results_markdown.json
```

## JSON Output Format

Each entry in the results file contains:

```json
{
  "url": "https://example.com",
  "status": "ok",
  "code": 200,
  "reason": "Success",
  "content_type": "text/html; charset=utf-8",
  "response_time": 0.42,
  "ipfs_cid": null,
  "resolved_via": null,
  "error": null
}
```

## JSON Input Format

For `--format json`, the tool recursively scans the entire JSON structure for URLs. It recognises values stored under keys named `url`, `link`, `href`, `uri`, `target`, or `source`, as well as bare string values that begin with `http`, `ipfs://`, or `ipns://`.

Examples of supported shapes:

```json
{ "url": "https://example.com" }
```
```json
[
  { "href": "https://example.com" },
  { "href": "ipfs://QmXoypiz..." }
]
```
```json
{ "items": [ "https://example.com", "https://other.com" ] }
```

## IPFS / IPNS Resolution

IPFS and IPNS links are resolved via the following public gateways, tried in order:

- `https://ipfs.io`
- `https://ipfs.cc`
- `https://ipfs.dweb.link`
- `https://gateway.ipfs.io`

If all gateways fail, the tool retries up to **10 times** with exponential backoff (2, 4, 8 … seconds between sweeps). A link is marked `failed` only after all retries across all gateways are exhausted.

## Configuration

Key constants at the top of the script can be adjusted:

| Constant | Default | Description |
|---|---|---|
| `TIMEOUT_PER_RETRY` | `10` | Seconds before a single request times out |
| `MAX_RETRIES` | `10` | Maximum retry sweeps for IPFS/IPNS links |
| `BACKOFF_FACTOR` | `2` | Base for exponential backoff (`2^attempt` seconds) |
| `IPFS_GATEWAYS` | *(list of 4)* | Public IPFS gateways to try |
