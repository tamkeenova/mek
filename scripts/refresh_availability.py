#!/usr/bin/env python3
"""Refresh availability.json from the live MEK booking backend.

Reads the public getBootstrap endpoint, validates the payload, and writes the
static snapshot the booking page loads first. Exits non-zero (leaving the
existing file untouched) if the live data is missing or looks wrong.
"""

import json
import os
import re
import sys
import time
import urllib.request

API = "https://script.google.com/macros/s/AKfycbyyfJhVZTMsEA2J-OwVAfwq-kY0RukXo1RMGhebABs1kKKbMUZf_uOJuJnO6D3gKc9t/exec"
OUT_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "availability.json")
ATTEMPTS = 3


def fail(msg):
    print("ERROR: " + msg, file=sys.stderr)
    print("availability.json left untouched.", file=sys.stderr)
    sys.exit(1)


def fetch_live():
    last = None
    for attempt in range(1, ATTEMPTS + 1):
        url = API + "?api=1&t=%d&fn=getBootstrap&args=%%5B%%5D&callback=cb" % int(time.time() * 1000)
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "mek-availability-refresh"})
            with urllib.request.urlopen(req, timeout=60) as resp:
                body = resp.read().decode("utf-8", "replace")
            match = re.match(r"^[\w$]+\((.*)\);?\s*$", body, re.S)
            if not match:
                raise ValueError("response is not JSONP: %s" % body[:200].replace("\n", " "))
            data = json.loads(match.group(1))
            if not data.get("ok"):
                raise ValueError("backend returned ok=false: %s" % json.dumps(data, ensure_ascii=False)[:200])
            return data
        except Exception as exc:  # noqa: BLE001 - any failure means "try again, then give up"
            last = exc
            print("attempt %d/%d failed: %s" % (attempt, ATTEMPTS, exc), file=sys.stderr)
            if attempt < ATTEMPTS:
                time.sleep(5 * attempt)
    fail("could not read live data: %s" % last)


def validate(data):
    problems = []
    days = data.get("days")
    if not isinstance(days, list) or len(days) < 10:
        problems.append("days missing or too short (%r)" % (len(days) if isinstance(days, list) else days))
    elif not all(isinstance(d, str) and re.match(r"^\d{4}-\d{2}-\d{2}$", d) for d in days):
        problems.append("days contains malformed dates")
    sessions = data.get("sessions")
    if not isinstance(sessions, list) or not sessions:
        problems.append("sessions missing")
    if not isinstance(data.get("occupancy"), dict):
        problems.append("occupancy is not an object")
    lines = data.get("lines")
    if not isinstance(lines, int) or lines < 1:
        problems.append("lines invalid (%r)" % (lines,))
    if not isinstance(data.get("workdays"), str) or not data.get("workdays").strip():
        problems.append("workdays missing")
    if not data.get("endDate"):
        problems.append("endDate missing")
    if not data.get("seasonTitle") or not data.get("orgName"):
        problems.append("seasonTitle/orgName missing")
    if problems:
        fail("live data failed validation: " + "; ".join(problems))


def main():
    data = fetch_live()
    validate(data)
    data.pop("serverNow", None)
    data["generatedAt"] = int(time.time() * 1000)

    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    if not payload.lstrip().startswith("{"):
        fail("refusing to write a payload that is not a JSON object")

    target = os.path.abspath(OUT_PATH)
    tmp = target + ".tmp"
    with open(tmp, "w", encoding="utf-8") as handle:
        handle.write(payload)
    os.replace(tmp, target)

    print("wrote %s (%d bytes): %d days, %d sessions, %d lines, %d occupied slots"
          % (target, len(payload), len(data["days"]), len(data["sessions"]),
             data["lines"], len(data["occupancy"])))


if __name__ == "__main__":
    main()
