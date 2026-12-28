"""Audit installed release images without uploading layers or starting containers."""

import argparse
import json
import re
import subprocess
from pathlib import Path


def runtime_images():
    images = set()
    for compose in [
        "compose.yaml",
        "compose.commerce.yaml",
        "deploy/compose.yaml",
        "deploy/pilot-commerce.yaml",
    ]:
        for line in Path(compose).read_text(encoding="utf8").splitlines():
            if line.strip().startswith("image:"):
                image = line.split("image:", 1)[1].strip()
                if "${" not in image:
                    images.add(image)
    return images


def inventory():
    images = runtime_images()
    for path in [
        "deploy/Dockerfile",
        "commerce/Dockerfile",
        "sandbox/Dockerfile",
        "deploy/images/Dockerfile",
    ]:
        for line in Path(path).read_text(encoding="utf8").splitlines():
            match = re.match(r"FROM (\S+:\S+)", line)
            if match:
                images.add(match[1])
    return images


def counts(matches):
    critical = 0
    high_fix = 0
    for match in matches:
        vuln = match["vulnerability"]
        if vuln["severity"] == "Critical":
            critical += 1
        elif vuln["severity"] == "High" and vuln.get("fix", {}).get("state") == "fixed":
            high_fix += 1
    return critical, high_fix


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--grype", default="grype")
    parser.add_argument("--server", required=True, help="Tag of the locally built server image")
    parser.add_argument("--sandbox", default="clientops-sandbox:23")
    parser.add_argument(
        "--report", type=Path, help="Write package findings to a new local JSON file"
    )
    parser.add_argument(
        "--commerce",
        default="clientops-commerce:local",
        help="Tag built from the checkout Dockerfile",
    )
    args = parser.parse_args()
    runtime = runtime_images() | {args.server, args.sandbox}
    aliases = {"clientops-commerce:local": args.commerce}
    report = []
    failed = False
    for image in sorted(inventory() | runtime, key=lambda name: (name not in runtime, name)):
        tag = aliases.get(image, image)
        row = {
            "image": image,
            "scanned_tag": tag,
            "scope": "runtime" if image in runtime else "build",
            "status": "incomplete",
        }
        report.append(row)
        try:
            digest = subprocess.check_output(
                ["docker", "image", "inspect", "--format", "{{.Id}}", tag], text=True, timeout=30
            ).strip()
            if not re.fullmatch("sha256:[a-f0-9]{64}", digest):
                raise ValueError("Unexpected image identity")
            output = subprocess.check_output(
                [args.grype, "docker:" + digest, "-o", "json", "-q"], timeout=900
            )
            matches = json.loads(output)["matches"]
            critical, high = counts(matches)
            row.update(
                digest=digest,
                status="blocked" if critical or high else "passed",
                critical=critical,
                fixable_high=high,
                total=len(matches),
                findings=[
                    {
                        "package": m["artifact"]["name"],
                        "version": m["artifact"]["version"],
                        "advisory": m["vulnerability"]["id"],
                        "severity": m["vulnerability"]["severity"],
                        "fix": m["vulnerability"].get("fix", {}),
                    }
                    for m in matches
                ],
            )
            print(
                row["scope"],
                image,
                digest,
                len(matches),
                "matches,",
                critical,
                "critical,",
                high,
                "fixable high",
            )
            failed |= bool(critical or high)
        except (OSError, subprocess.SubprocessError, ValueError, KeyError):
            print(image, "scan incomplete")
            failed = True
    if args.report:
        with args.report.open("x", encoding="utf8") as stream:
            json.dump(report, stream, indent=2)
    if failed:
        raise SystemExit("Deployment blocked. Review findings and missing scans.")


if __name__ == "__main__":
    main()
