import argparse
import asyncio

from data_pipeline.config import get_settings
from data_pipeline.runtime import (
    configure_logging,
    run_minio_event_worker,
    run_minio_reconciliation,
    run_scheduler,
    run_worker,
    trigger_tripoli,
)


def main() -> None:
    parser = argparse.ArgumentParser(description="GrainTrade.info data pipeline")
    parser.add_argument(
        "mode",
        choices=(
            "scheduler",
            "marketplace-worker",
            "minio-event-worker",
            "minio-reconcile",
            "trigger-tripoli",
        ),
    )
    args = parser.parse_args()
    configure_logging()
    settings = get_settings()

    if args.mode == "scheduler":
        asyncio.run(run_scheduler(settings))
    elif args.mode == "marketplace-worker":
        asyncio.run(run_worker(settings))
    elif args.mode == "minio-event-worker":
        asyncio.run(run_minio_event_worker(settings))
    elif args.mode == "minio-reconcile":
        print(asyncio.run(run_minio_reconciliation(settings)))
    else:
        asyncio.run(trigger_tripoli(settings))


if __name__ == "__main__":
    main()
