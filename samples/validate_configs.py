"""Validate design artifacts, not cluster deployability. Run from any directory."""
import copy
import json
import tempfile
from collections import Counter
from datetime import datetime
from pathlib import Path

import yaml
from grpc_tools import protoc
from jsonschema import Draft202012Validator, FormatChecker

ROOT = Path(__file__).resolve().parents[1]


def validate_rule(rule, validator):
    # Check bounds before recursive schema validation, including aliased YAML nodes.
    if len(json.dumps(rule).encode()) > 65536:
        raise ValueError("rule exceeds 64KiB")
    pending = [(rule["condition"], 1)]
    count = 0
    while pending:
        node, depth = pending.pop()
        count += 1
        if depth > 8 or count > 128:
            raise ValueError("condition exceeds depth/node budget")
        for key in ("AND", "OR", "NOT"):
            if key in node:
                children = [node[key]] if key == "NOT" else node[key]
                pending.extend((child, depth + 1) for child in children)
        if node.get("operator") == "between" and node["value"][0] > node["value"][1]:
            raise ValueError("between bounds reversed")
    validator.validate(rule)
    if "expiry_date" in rule and datetime.fromisoformat(rule["expiry_date"]) <= datetime.fromisoformat(rule["effective_date"]):
        raise ValueError("expiry must follow effective date")


def main():
    files = []
    for folder in ("configs", "samples", ".github"):
        for path in (ROOT / folder).rglob("*"):
            if path.suffix in (".yaml", ".yml"):
                list(yaml.safe_load_all(path.read_text()))
                files.append(path)
            elif path.suffix == ".json":
                json.loads(path.read_text())
                files.append(path)
    schema = json.loads((ROOT / "configs/rules/schema.json").read_text())
    Draft202012Validator.check_schema(schema)
    validator = Draft202012Validator(schema, format_checker=FormatChecker())
    rules = yaml.safe_load((ROOT / "configs/rules/examples.yaml").read_text())
    assert len(rules) == len({r["rule_id"] for r in rules}) == 20
    assert Counter(r["category"] for r in rules) == dict(velocity=5, amount=3, geographic=3, mcc=3, watchlist=2, behavioural=2, device_network=2)
    for rule in rules:
        validate_rule(rule, validator)
    invalid = copy.deepcopy(rules[0])
    for _ in range(9):
        invalid["condition"] = {"NOT": invalid["condition"]}
    try:
        validate_rule(invalid, validator)
    except ValueError:
        pass
    else:
        raise AssertionError("depth limit did not reject input")
    dashboards = list((ROOT / "configs/grafana").glob("*.json"))
    assert len(dashboards) == 4
    for path in dashboards:
        dashboard = json.loads(path.read_text())
        assert len(dashboard["panels"]) >= 3
        assert len({p["id"] for p in dashboard["panels"]}) == len(dashboard["panels"])
        assert all(p["targets"][0]["expr"] for p in dashboard["panels"])
    topology = yaml.safe_load((ROOT / "configs/kafka/topics.yaml").read_text())
    assert len(topology["topics"]) >= 8
    assert all(t["partitions"] > 0 and t["groups"] for t in topology["topics"])
    # Compile into temporary output; do not check generated protobuf code into repo.
    with tempfile.TemporaryDirectory() as output:
        assert protoc.main(["protoc", f"-I{ROOT / 'api-specs'}", f"--descriptor_set_out={output}/fraud.pb", str(ROOT / "api-specs/fraud.proto")]) == 0
    print(f"Validated {len(files)} YAML/JSON files, 20 design rules, four dashboards, and compiled fraud.proto.")
    print("Not validated: PromQL execution, vendor config schemas, cluster admission, images or live infrastructure.")


if __name__ == "__main__":
    main()
