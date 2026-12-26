"""Download external controller artifacts once, verifying before use."""
from hashlib import sha256
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parent / "_cache"
MAVEN = "https://repo.maven.apache.org/maven2/"
FILES = {
    "core.jar": (MAVEN + "com/netflix/concurrency-limits/concurrency-limits-core/0.5.4/"
                 "concurrency-limits-core-0.5.4.jar",
                 "93405e5e5f0a9d5a6002585f05e7133066095044089dad7e201595b7be599225"),
    "slf.jar": (MAVEN + "org/slf4j/slf4j-api/2.0.17/slf4j-api-2.0.17.jar",
                "7b751d952061954d5abfed7181c1f645d336091b679891591d63329c622eb832"),
    "pid.py": ("https://raw.githubusercontent.com/subratsahu3/adaptive-pid/"
               "5fc06f4d1a02adbf5b7c737d8da8967daad62b8e/src/adaptive_pid/core.py",
               "96fe9cea21f0f517101e84c6e18e71c12e372261db7cd0b018d3f8e1837afa65"),
}


def asset(name, download=False):
    url, digest = FILES[name]
    path = ROOT / name
    if download and not path.exists():
        ROOT.mkdir(exist_ok=True)
        with urlopen(url, timeout=60) as source:
            data = source.read()
        if sha256(data).hexdigest() != digest:
            raise ValueError(f"Unexpected download: {name}")
        path.write_bytes(data)
    if not path.exists() or sha256(path.read_bytes()).hexdigest() != digest:
        raise ValueError(f"Missing or invalid {name}. Check files and run python -m arena.assets")
    return path


if __name__ == "__main__":
    for item in FILES:
        print(asset(item, download=True))
