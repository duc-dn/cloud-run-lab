"""Submit an execution of an existing Google Cloud Run Job."""

import argparse
import os
import sys
from concurrent.futures import TimeoutError

from google.api_core.exceptions import GoogleAPICallError, RetryError
from google.auth.exceptions import GoogleAuthError
from google.cloud import run_v2


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Submit and wait for a Google Cloud Run Job execution."
    )
    parser.add_argument(
        "--project",
        default=os.environ.get("GOOGLE_CLOUD_PROJECT", "de-lab-505802"),
        help="Google Cloud project ID (default: de-lab-505802)",
    )
    parser.add_argument(
        "--region", default="asia-southeast1", help="Cloud Run region"
    )
    parser.add_argument(
        "--job", default="iris-training", help="Existing Cloud Run Job name"
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=900,
        help="Maximum seconds to wait for the execution (default: 900)",
    )
    return parser.parse_args()


def submit_job(project: str, region: str, job: str, timeout: int) -> str:
    """Create a Job execution, wait for it, and return the execution name."""
    client = run_v2.JobsClient()
    job_name = client.job_path(project, region, job)

    print(f"Submitting Cloud Run Job: {job_name}", flush=True)
    operation = client.run_job(name=job_name)
    execution = operation.result(timeout=timeout)

    print(f"Execution completed successfully: {execution.name}", flush=True)
    return execution.name


def main() -> int:
    args = parse_args()
    try:
        submit_job(args.project, args.region, args.job, args.timeout)
        return 0
    except TimeoutError:
        print(
            f"Timed out after {args.timeout} seconds while waiting for the Job.",
            file=sys.stderr,
        )
        return 2
    except (GoogleAPICallError, GoogleAuthError, RetryError) as error:
        print(f"Cloud Run API error: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
