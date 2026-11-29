"""Download the four public data files into data/ and pin each by SHA-256 (ADR-008, FR-23).

Sources, fetched 2026-11-17:
- confusables.txt: Unicode UTS #39 security data, version 18.0.0 (file dated 2026-08-06).
  Versioned path, so it cannot drift to a later release.
- public_suffix_list.dat and test_psl.txt: the publicsuffix/list repo at commit PSL_COMMIT
  (the 2026-11-17 release). publicsuffix.org and the main branch change weekly, so a fresh
  clone's build broke; a commit path cannot drift. The rules match the publicsuffix.org copy
  of that release, which adds only two header comment lines.
- tranco_top20000.csv: Tranco list id K97GW, top 20,000 (id-pinned download, reproducible).

To update a pin: download the new file, review it, paste the new hash and version here.
A mismatch exits non-zero and never leaves the bad file in data/.
"""

import hashlib
import os
import sys
import tempfile
import urllib.request
from dataclasses import dataclass
from pathlib import Path

CONFUSABLES_VERSION = "18.0.0"
TRANCO_LIST_ID = "K97GW"
PSL_COMMIT = "09c1b150f33c6145a73afcf7db0fb872fc54b4d1"
TIMEOUT_SECONDS = 60
DATA_DIR = Path(__file__).resolve().parent.parent / "data"


@dataclass(frozen=True)
class Source:
    filename: str
    url: str
    sha256: str


SOURCES = (
    Source(
        "confusables.txt",
        f"https://www.unicode.org/Public/{CONFUSABLES_VERSION}/security/confusables.txt",
        "6ed3ee967c9dfdf6677d563c9985182fbc50a2efb7d6059cd57b2e2ce18f5b92",
    ),
    Source(
        "public_suffix_list.dat",
        f"https://raw.githubusercontent.com/publicsuffix/list/{PSL_COMMIT}/public_suffix_list.dat",
        "0cbae6dbe9f1a6c4231f7719402817d345bf39a4bdff0894231e9a2cbec30d8d",
    ),
    Source(
        "test_psl.txt",
        f"https://raw.githubusercontent.com/publicsuffix/list/{PSL_COMMIT}/tests/test_psl.txt",
        "8f50ad958916d6a8f79fba2363501475571acce752757f9126fe9d2f17dd920d",
    ),
    Source(
        "tranco_top20000.csv",
        f"https://tranco-list.eu/download/{TRANCO_LIST_ID}/20000",
        "255af7772ae0ffce3b0bd8e60c22e6f076fd160cd4ad17a1b2bcde952a65e220",
    ),
)


def log(message: str) -> None:
    print(message, file=sys.stderr)


def sha256_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def fetch_one(source: Source, dest_dir: Path, timeout: float) -> bool:
    target = dest_dir / source.filename
    if target.exists() and sha256_of(target) == source.sha256:
        log(f"ok (already present): {source.filename}")
        return True

    fd, tmp_name = tempfile.mkstemp(dir=dest_dir, prefix=f".{source.filename}.", suffix=".part")
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as out, urllib.request.urlopen(source.url, timeout=timeout) as r:
            while chunk := r.read(65536):
                out.write(chunk)
        actual = sha256_of(tmp)
        if actual != source.sha256:
            log(
                f"FAIL: {source.filename} checksum mismatch\n"
                f"  expected {source.sha256}\n  got      {actual}\n  from     {source.url}"
            )
            return False
        tmp.replace(target)
        log(f"ok (downloaded): {source.filename}")
        return True
    except (OSError, ValueError) as exc:  # URLError, timeouts and socket errors are OSError
        log(f"FAIL: {source.filename} could not be downloaded from {source.url}: {exc}")
        return False
    finally:
        tmp.unlink(missing_ok=True)


def fetch_all(sources, dest_dir: Path, timeout: float = TIMEOUT_SECONDS) -> int:
    dest_dir.mkdir(parents=True, exist_ok=True)
    results = [fetch_one(s, dest_dir, timeout) for s in sources]
    return 0 if all(results) else 1


def main() -> int:
    return fetch_all(SOURCES, DATA_DIR)


if __name__ == "__main__":
    sys.exit(main())
