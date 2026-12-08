"""Pin only versions actually installed and locked during setup."""

import json
from pathlib import Path

root = Path(__file__).resolve().parents[1]
package_path, lock_path = root / "package.json", root / "package-lock.json"
package = json.loads(package_path.read_text())
lock = json.loads(lock_path.read_text())
for group in ["dependencies", "devDependencies"]:
    for name in package.get(group, {}):
        package[group][name] = lock["packages"]["node_modules/" + name]["version"]
    lock["packages"][""][group] = package[group]
package_path.write_text(json.dumps(package, indent=2) + "\n", encoding="utf-8")
lock_path.write_text(json.dumps(lock, indent=2) + "\n", encoding="utf-8")
print("Pinned installed JavaScript and tooling versions in package.json and package-lock.json")
