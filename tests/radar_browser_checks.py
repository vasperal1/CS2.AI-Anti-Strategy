"""Network assertions for private browser tests in the five-artwork edition."""
from collections import Counter
import re

RADAR = frozenset(
    f"radar/{name}-1024.png" for name in ("dust2", "mirage", "ancient", "anubis", "cache")
)
BLOB_UUID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\Z")


def radar_fetch(method, url, origin):
    return method == "GET" and url.startswith(origin) and url[len(origin):] in RADAR


def radar_blob(method, url, origin):
    prefix = "blob:" + origin
    return method == "GET" and url.startswith(prefix) and bool(BLOB_UUID.fullmatch(url[len(prefix):]))


def ensure_local_traffic(test, requests, origin):
    png_reads = Counter(url for method, url in requests if radar_fetch(method, url, origin))
    blob_reads = Counter(url for method, url in requests if radar_blob(method, url, origin))
    test.assertTrue(all(url.startswith(origin) or radar_blob(method, url, origin)
                        for method, url in requests), "A browser request left loopback")
    test.assertTrue(all(count == 1 for count in png_reads.values()), "Repeated bundled radar downloads")
    test.assertTrue(all(count == 1 for count in blob_reads.values()), "Repeated local Blob reads")
    test.assertLessEqual(len(blob_reads), len(png_reads), "A radar Blob has no bounded local asset supply")


def ensure_no_new_api_activity(test, requests, origin, start):
    # A selected map may lazily acquire its exact pinned illustration once;
    # everything else remains forbidden in evidence/copy/filter operations.
    unexpected = [(method, url) for method, url in requests[start:]
                  if not (radar_fetch(method, url, origin) or radar_blob(method, url, origin))]
    test.assertEqual(unexpected, [], "Unexpected browser activity after the baseline")
    ensure_local_traffic(test, requests, origin)
