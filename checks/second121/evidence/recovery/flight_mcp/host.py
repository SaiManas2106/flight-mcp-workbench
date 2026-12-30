"""Trusted host CLI; do not expose approval or signing keys as agent tools."""
import argparse
import json
import os

from .partner import connect
from .security import issue_token
from .service import approve_quote


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    token = sub.add_parser("token", help="issue a local development token, not production OAuth")
    token.add_argument("--caller", default="demo-traveler")
    approve = sub.add_parser("approve", help="inspect and explicitly approve a simulated quote")
    approve.add_argument("--db", required=True)
    approve.add_argument("--quote-id", required=True)
    args = parser.parse_args()
    if args.command == "token":
        print(issue_token(os.environ["FLIGHT_SIGNING_KEY"], args.caller))
        return
    with connect(args.db) as db:
        row = db.execute("SELECT * FROM quotes WHERE id=?", (args.quote_id,)).fetchone()
    if not row:
        parser.error("quote not found")
    print("Trip:", row["trip"] if "trip" in row.keys() else "primary")
    print(json.dumps(json.loads(row["offer"]), indent=2))
    print("Fingerprint:", row["hash"])
    answer = input("Type APPROVE to authorize only this simulated quote: ")
    if answer != "APPROVE":
        parser.exit(1, "Not approved.\n")
    approve_quote(args.db, args.quote_id, row["hash"])
    print("Approved. No booking was made by this command.")


if __name__ == "__main__":
    main()
