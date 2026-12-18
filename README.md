# vaneform

Official Python SDK for the **[Vaneform](https://vaneform.com)** Website Traffic & Domain Intelligence API.

Retrieve live monthly website traffic estimates, batch domain traffic (up to 100 domains per call), domain snapshots, side-by-side domain comparisons, keyword demand data, and account credit balances with sync and async `httpx` clients.

## Installation

```bash
pip install vaneform
```

Requires Python 3.9+.

## Quickstart

Generate an API key (`vf_live_...`) in your [Vaneform Account API Settings](https://vaneform.com/account/api) and set `VANEFORM_API_KEY` (or pass `api_key=...` directly):

```python
from vaneform import VaneformClient

# Reads VANEFORM_API_KEY from the environment by default
with VaneformClient() as client:
    # Live single-domain traffic lookup (GET /api/v1/traffic/lookup)
    traffic = client.lookup_traffic("openai.com")
    item = traffic["results"][0]
    print(item["normalized_domain"], item["global_visits"], item["as_of_month"])

    # Cache-first domain snapshot (GET /api/v1/domains/{domain})
    snapshot = client.get_domain("openai.com")
    print(snapshot["scale"]["visits"], snapshot["registry"]["registrar"])

    # Account plan & credit balances (GET /api/v1/account)
    account = client.get_account()
    print(account["plan"], account["credits"]["remaining"])
```

## Async & Bulk 100-Domain Example

`POST /api/v1/traffic/bulk` evaluates up to **100 domains per request** using dedicated non-expiring bulk traffic credits ([pricing & packs](https://vaneform.com/bulk-api)). Pass `idempotency_key` so retries never double-bill, and deduplicate automatically within the same request and UTC billing month.

```python
import asyncio
from vaneform import AsyncVaneformClient


def chunked(items: list[str], size: int = 100):
    for i in range(0, len(items), size):
        yield items[i : i + size]


async def check_many_domains(domains: list[str]) -> list[dict]:
    results: list[dict] = []
    async with AsyncVaneformClient() as client:
        for batch_index, batch in enumerate(chunked(domains, 100)):
            response = await client.bulk_traffic(
                batch,
                idempotency_key=f"sync-2026-12-16-batch-{batch_index}",
            )
            results.extend(response["results"])
            print(
                f"Batch {batch_index}: billed={response['summary']['billed']}, "
                f"remaining={response['quota']['remaining']}, "
                f"deadline_reached={response['deadline_reached']}"
            )
    return results


if __name__ == "__main__":
    sample_domains = [f"example-{i}.com" for i in range(100)]
    asyncio.run(check_many_domains(sample_domains))
```

## API Methods

Every method is available on both `VaneformClient` (sync) and `AsyncVaneformClient` (async):

| Method | Endpoint | Description |
| --- | --- | --- |
| `lookup_traffic(domain)` | `GET /api/v1/traffic/lookup` | Live monthly traffic, rank, top countries, 3-month history, channel mix, and engagement metrics for 1 domain. |
| `bulk_traffic(domains, *, idempotency_key=None)` | `POST /api/v1/traffic/bulk` | Batch traffic lookup for 1–100 domains with optional `Idempotency-Key` replay safety. |
| `get_domain(domain, *, include=None)` | `GET /api/v1/domains/{domain}` | Domain snapshot (`scale`, `registry`, `profile`, `popularity`, optional `baidu`, Pro `search`). Free and Pro check cached data first. When requested, missing monthly visits and missing or expired registration records are checked independently. |
| `compare_domains(domains, *, view=None, mode=None)` | `GET /api/v1/bulk` | Side-by-side scale and registry comparison for up to 30 domains (Pro) or 3 domains (Free). |
| `get_keyword(query, *, country=None)` | `GET /api/v1/keyword` | Keyword search volume, CPC, difficulty, trend, and Google SERP occupancy (Pro plan). |
| `get_account()` | `GET /api/v1/account` | Current plan tier, daily lookup quota, research credits, and bulk traffic balance (`bulk_traffic` field). |

## AI Agent Tool Snippets (LangChain / CrewAI)

### LangChain Tool

```python
from langchain_core.tools import tool
from vaneform import VaneformClient


@tool
def get_website_traffic(domain: str) -> dict:
    """Look up monthly website traffic, global rank, and top countries for a domain."""
    with VaneformClient() as client:
        response = client.lookup_traffic(domain)
        return response["results"][0]
```

### CrewAI Tool

```python
from crewai.tools import tool
from vaneform import VaneformClient


@tool("Vaneform Bulk Traffic Checker")
def check_bulk_website_traffic(domains: list[str]) -> list[dict]:
    """Check monthly traffic and engagement metrics for up to 100 domains in one call."""
    with VaneformClient() as client:
        return client.bulk_traffic(domains[:100])["results"]
```

## Error Handling

```python
from vaneform import (
    APIError,
    AuthenticationError,
    InsufficientCreditsError,
    RateLimitError,
    VaneformClient,
)

with VaneformClient() as client:
    try:
        data = client.lookup_traffic("example.com")
    except AuthenticationError as exc:
        print("Invalid or missing API key:", exc.message)
    except InsufficientCreditsError as exc:
        print("Out of credits:", exc.upgrade_url)
    except RateLimitError as exc:
        print(f"Rate limited; retry after {exc.retry_after}s")
    except APIError as exc:
        print(f"API error {exc.status_code} ({exc.code}): {exc.message}")
```

## Ecosystem & Integrations

- **Interactive Colab / Jupyter Notebook:** [![Open In Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/vaneform/vaneform-python/blob/main/notebooks/bulk_domain_traffic_and_rdap_analysis.ipynb) ([`notebooks/bulk_domain_traffic_and_rdap_analysis.ipynb`](notebooks/bulk_domain_traffic_and_rdap_analysis.ipynb))
- **Bulk Traffic API & Credit Packs:** https://vaneform.com/bulk-api
- **API & MCP Documentation:** https://vaneform.com/docs/api
- **TypeScript / JS SDK (`npm install vaneform`):** https://www.npmjs.com/package/vaneform
- **Go SDK (`pkg.go.dev`):** https://pkg.go.dev/github.com/vaneform/vaneform-go
- **RapidAPI Hub:** https://rapidapi.com/qizhengjiang/api/vaneform-website-traffic-domain-analytics
- **Apify Store (`vaneform-bulk-traffic-checker`):** https://apify.com/jqzdev/vaneform-bulk-traffic-checker
- **n8n Community Node (`n8n-nodes-vaneform`):** https://www.npmjs.com/package/n8n-nodes-vaneform

## License

[MIT](LICENSE)
