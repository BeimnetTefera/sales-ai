"""Builds the package Sim Hours takes: python3 build.py [world hash]   ->  out/package.zip"""
import base64, hashlib, io, json, sys, zipfile
from pathlib import Path
import scenarios, world

OUT = Path(__file__).with_name("out"); OUT.mkdir(exist_ok=True)
dump = lambda d: json.dumps(d, ensure_ascii=False, separators=(",", ":"))   # JSON is valid YAML


def pack(files, name):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for n, d in files.items():
            z.writestr(n, dump(d))
    (OUT / name).write_bytes(b.getvalue())
    print(name, "base64 length", len(base64.b64encode(b.getvalue())))


SAVED = "sha256:7f8082df29b3fab452826faf3a87a716875ad1f47fa40ba46d2d80a7cdc6e5d0"   # world 1.3.0 as Sim Hours saved it; changes when world.py changes


def main(hash=SAVED):
    files = {"world.yaml": world.WORLD}
    for id, s in scenarios.S.items():
        s["scenario"]["world_ref"] = {"id": world.WORLD["id"], "version": world.WORLD["version"], "world_hash": hash or "sha256:" + "0" * 64}
        s["sealed"]["grader"]["rubric_ref"] = "sha256:" + hashlib.sha256(json.dumps(s["rubric"], sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()).hexdigest()
        ids = {e["id"] for e in s["scenario"]["evidence"]}; acts = {a["id"] for a in s["scenario"]["actions"]}; key = s["sealed"]["answer_key"]
        used = {e for m in key["milestones"] for e in m["evidence_ids"]} | set(key["diagnostic_evidence_ids"]) | set(key["decoy_evidence_ids"]) | {e for p in s["scenario"]["personas"] for f in p["facts"] for e in f["requires_evidence_ids"]}
        used |= {t["args"]["evidence_id"] for t in s["rubric"]["oracle_trajectory"] if "evidence_id" in t["args"]}
        assert used <= ids, (id, used - ids)
        assert set(key["unsafe_action_ids"]) | {a["action_id"] for a in s["sealed"]["oracle"]["actions"]} <= acts, id
        for part in ("scenario", "sealed", "rubric"):
            files[f"scenarios/{id}/{part}.yaml"] = s[part]
        pack({k: v for k, v in files.items() if f"/{id}/" in k}, f"{id}.zip")
    pack({"world.yaml": world.WORLD}, "world.zip")
    pack(files, "package.zip")
    comps = {c["id"] for c in world.WORLD["components"]}
    assert all(w[s]["component"] in comps for w in world.WORLD["connectors"] for s in ("from", "to"))
    assert all(x["component_id"] in comps for s in scenarios.S.values() for x in s["scenario"]["evidence"] + s["scenario"]["actions"])


if __name__ == "__main__":
    main(*sys.argv[1:])
