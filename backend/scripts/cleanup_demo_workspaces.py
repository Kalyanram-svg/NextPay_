"""Manually clean up expired rate-limit buckets and legacy abandoned visitor workspaces.

Run from backend/: python scripts/cleanup_demo_workspaces.py --dry-run
"""
import argparse
import json

from app.config import get_settings
from app.services.demo_cleanup_service import cleanup_demo_workspaces


def main() -> None:
    settings = get_settings()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="Report eligible accounts without deleting them.")
    parser.add_argument("--retention-days", type=int, default=settings.DEMO_RETENTION_DAYS)
    parser.add_argument("--batch-size", type=int, default=settings.DEMO_CLEANUP_BATCH_SIZE)
    parser.add_argument("--max-batches", type=int, default=settings.DEMO_CLEANUP_MAX_BATCHES)
    args = parser.parse_args()
    result = cleanup_demo_workspaces(
        dry_run=args.dry_run,
        retention_days=args.retention_days,
        batch_size=args.batch_size,
        max_batches=args.max_batches,
    )
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
