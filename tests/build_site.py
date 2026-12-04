"""Build a copy of the site with data produced by the real pipeline from the test fixtures."""
import importlib, os, shutil, sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent


def build(dest: Path) -> Path:
    if dest.exists():
        shutil.rmtree(dest)
    shutil.copytree(REPO / "public", dest / "public", ignore=shutil.ignore_patterns("data"))
    (dest / "public" / "data").mkdir(parents=True)
    os.environ["GOR_ROOT"] = str(dest)
    sys.path.insert(0, str(REPO / "pipeline"))
    sys.path.insert(0, str(REPO / "tests"))
    for k in ("ADZUNA_APP_ID", "ADZUNA_APP_KEY", "REED_API_KEY", "JOOBLE_API_KEY", "RAPIDAPI_KEY"):
        os.environ[k] = "test"           # simulated APIs, so the site shows keyed sources too
    for m in ("fetch_opportunities", "classifier", "geo", "scoring"):
        sys.modules.pop(m, None)
    import conftest
    os.environ["GOR_SOURCES"] = str(conftest.FIX / "sources.json")
    os.environ["GOR_PROFILE"] = str(Path(__file__).resolve().parent / "profile_permissive.json")
    os.environ["GOR_WATCHLIST"] = str(conftest.FIX / "watchlist.json")
    os.environ["GOR_DISCOVERY"] = str(dest / "no-discovery.json")     # board discovery has its own tests
    fo = importlib.import_module("fetch_opportunities")
    fo.S.get = conftest.make_fake()
    fo.S.post = conftest.make_fake()
    fo.time.sleep = lambda s: None
    fo.STOP.wait = lambda s: fo.STOP.is_set()
    fo.run()
    for k in ("ADZUNA_APP_ID", "ADZUNA_APP_KEY", "REED_API_KEY", "JOOBLE_API_KEY", "RAPIDAPI_KEY"):
        os.environ.pop(k, None)
    return dest / "public"


if __name__ == "__main__":
    print(build(Path(sys.argv[1] if len(sys.argv) > 1 else "/tmp/gor-site")))
