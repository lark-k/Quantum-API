"""Compare this checkout to the sanitized deployment recorded in parity.json."""
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import sys

base = Path(__file__).resolve().parent
repo = base.parent
snapshot = json.loads((base / "deploy/parity.json").read_bytes())
catalog = json.loads((base / "catalog.json").read_bytes())
errors = []


def compare(label, actual, expected):
    if actual != expected:
        errors.append(label)


def git(*args):
    return subprocess.check_output(["git", "-C", str(repo), *args])


# A separate Git history has no upstream commits. Compare index entries by
# path, mode and object ID, and check the working tree for unstaged edits.
upstream = ["--", ".", ":(exclude)custom", ":(exclude)QUANTUM.md"]
entries = git("ls-files", "-s", "-z", *upstream)
# The reviewed index differs from the release only in a masking example and its test.
compare("source files or modes", sha256(entries).hexdigest(), snapshot["sanitized_index_sha256"])
compare("unstaged upstream files", git("diff", "--name-only", "-z", *upstream), b"")
for entry in snapshot["files"]:
    path = base / entry["local"]
    # Host addresses and proxy login have been replaced with example values.
    # The packaged service files use one final newline.
    data = path.read_bytes().rstrip(b"\n")
    compare(entry["local"], sha256(data).hexdigest(), entry["sha256"])
for name, digest in snapshot["local_sha256"].items():
    compare(name, sha256((base / name).read_bytes()).hexdigest(), digest)

compose = (base / "deploy/compose.yaml.example").read_text(encoding="utf-8")
compare("New API image", snapshot["image"] in compose, True)
options = catalog["options"]
public = set(options["UserUsableGroups"])
available = {m for c in catalog["channels"] if public.intersection(c["groups"]) for m in c["models"]}
compare("public order", [m for m in catalog["order"] if m in available], snapshot["public_order"])
compare("full order", catalog["order"], options["model_square_setting.sort_models"])
routes = {(c["name"], m, g) for c in catalog["channels"] if c["status"] == 1
          for m in c["models"] for g in c["groups"]}
compare("enabled routes", len(routes), snapshot["route_count"])
proxy = json.loads((base / "openai-egress/config.example.json").read_bytes())
compare("proxy allowlist", sorted(proxy["models"]), sorted(snapshot["openai_models"]))
for item in catalog["models"]:
    name = item["model_name"]
    fields = {"billing_expr": "billing_setting.billing_expr", "billing_mode": "billing_setting.billing_mode",
              "model_ratio": "ModelRatio", "completion_ratio": "CompletionRatio"}
    for field, key in fields.items():
        if name in options[key]:
            compare(name + " " + field, item.get(field), options[key][name])

schema = (base / "wallet/schema.sql").read_text(encoding="utf-8")
tier_sql = schema.split("INSERT INTO tiers VALUES", 1)[1].split(";", 1)[0]
tiers = [{"price": int(p), "face": int(f)} for p, f in re.findall(r"\((\d+),(\d+)\)", tier_sql)]
compare("wallet tiers", tiers, snapshot["tiers_fen"])
wallet = (base / "wallet/na-receipts.service").read_text(encoding="utf-8")
compare("wallet retry worker", "Environment=NA_LIVE=yes" in wallet.splitlines(), True)
subprocess.run([sys.executable, str(base / "verify.py")], check=True)
if errors:
    raise SystemExit("Differences from snapshot: " + ", ".join(errors))
print("Matched offline deployment snapshot", snapshot["checked_at"])
