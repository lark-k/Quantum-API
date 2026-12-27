"""Offline checks. No connection to the gateway, database or payment services."""
from hashlib import sha256
import json
from pathlib import Path
import runpy
import subprocess

base = Path(__file__).resolve().parent


def check(condition, message):
    if not condition:
        raise ValueError(message)


for path in base.rglob("*.py"):
    if not any(folder in path.parts for folder in (".venv", "libs")):
        compile(path.read_bytes(), str(path), "exec")

catalog = json.loads((base / "catalog.json").read_bytes())
groups = {group: set() for group in catalog["descriptions"]}
for channel in catalog["channels"]:
    for group in channel["groups"]:
        groups[group].update(channel["models"])
models = {item["model_name"]: item for item in catalog["models"]}
check(len(models) == len(catalog["models"]) == len(catalog["order"]), "Duplicate model")
check(set(catalog["order"]) == set(models) == groups["internal"], "Missing model")
check(groups["local"] | groups["openai"] == groups["all"], "All group mismatch")
check(groups["default"] <= groups["all"], "Unexpected default model")
public = set(catalog["options"]["UserUsableGroups"])
check(public == {"default", "openai", "all", "local"}, "Public group mismatch")
check(groups["medical"].isdisjoint(groups["all"]), "Medical model in public group")
for name, item in models.items():
    expected = {g for g in groups if name in groups[g]}
    check(expected == set(item["enable_groups"]), "Group mismatch for " + name)
proxy = json.loads((base / "openai-egress/config.example.json").read_bytes())
check(set(proxy["models"]) == groups["openai"] | groups["medical"], "Proxy model mismatch")
check(all(not proxy[k] for k in ("key", "token", "proxy", "fingerprint")), "Nonempty secret")
print("Model counts:", {name: len(items) for name, items in groups.items()})

frontend = base / "frontend"
rebuilt = runpy.run_path(str(frontend / "build.py"))["build"]()
check(rebuilt == (frontend / "groups.js").read_bytes(), "Rebuild groups.js")
edge = (base / "edge/listener.conf.example").read_text(encoding="utf-8")
for name, prefix in (("wallet", "receipt"), ("groups", "groups")):
    js = frontend / (name + ".js")
    subprocess.run(["node", "--check", str(js)], check=True)
    asset = prefix + "-" + sha256(js.read_bytes()).hexdigest()[:12] + ".js"
    check("/" + asset + ";" in edge, "Expected edge alias for " + asset)
    print("Verified:", asset)
print("Offline checks passed")
