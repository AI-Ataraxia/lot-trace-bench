"""case001: fault, split, clean co-parent in a pool, post-clearance use."""

import json
import subprocess
import sys

from conftest import ROOT, load_key


def test_clean_coparent_not_in_scope_but_pool_is(traced):
    r = traced("case001")
    assert "POOL-P" in r.in_scope
    assert "LOT-C" not in r.in_scope
    # The pool's chain goes through the exposed parent, never the clean one.
    assert "MT-0004" not in r.in_scope["POOL-P"][1]
    assert r.in_scope["POOL-P"][1][-1] == "MT-0003"


def test_post_clearance_use_not_in_scope(traced):
    r = traced("case001")
    assert "LOT-L" not in r.in_scope
    assert "LOT-L1" not in r.in_scope
    assert not any("EU-0005" in chain for chain in r.chains().values())


def test_default_demo_is_case001():
    key = load_key("case001")
    out = subprocess.run([sys.executable, "-m", "lottrace", "demo", "--json"],
                         cwd=ROOT, capture_output=True, text=True, check=True).stdout
    assert json.loads(out)["in_scope"] == key["in_scope"]
