"""Create or update a Cloud Run Job from an existing container image."""

import argparse
import os
import sys
from concurrent.futures import TimeoutError

from google.api_core.exceptions import GoogleAPICallError, NotFound, RetryError
from google.auth.exceptions import GoogleAuthError
from google.cloud import run_v2
from google.protobuf.duration_pb2 import Duration

DEFAULT_PROJECT = os.environ.get("GOOGLE_CLOUD_PROJECT", "de-lab-505802")
DEFAULT_REGION = "asia-southeast1"
DEFAULT_JOB = "semi-models-training"
DEFAULT_IMAGE = (
    "asia-southeast1-docker.pkg.dev/de-lab-505802/training-images/semi-models:latest"
)


def parse_env(values: list[str]) -> list[run_v2.EnvVar]:
    """Convert repeated KEY=VALUE arguments to Cloud Run environment variables."""
    variables = []
    for item in values:
        if "=" not in item:
            raise argparse.ArgumentTypeError(
                f"Invalid environment variable {item!r}; expected KEY=VALUE"
            )
        name, value = item.split("=", 1)
        if not name:
            raise argparse.ArgumentTypeError(
                "Environment variable name cannot be empty"
            )
        variables.append(run_v2.EnvVar(name=name, value=value))
    return variables


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Deploy a container image as a Google Cloud Run Job."
    )
    parser.add_argument("--project", default=DEFAULT_PROJECT)
    parser.add_argument("--region", default=DEFAULT_REGION)
    parser.add_argument("--job", default=DEFAULT_JOB)
    parser.add_argument("--image", default=DEFAULT_IMAGE)
    parser.add_argument("--cpu", default="1", help="CPU limit (default: 1)")
    parser.add_argument("--memory", default="4Gi", help="Memory limit (default: 4Gi)")
    parser.add_argument("--tasks", type=int, default=1)
    parser.add_argument("--parallelism", type=int, default=1)
    parser.add_argument("--max-retries", type=int, default=0)
    parser.add_argument(
        "--task-timeout",
        type=int,
        default=3600,
        help="Task timeout in seconds (default: 3600)",
    )
    parser.add_argument(
        "--operation-timeout",
        type=int,
        default=900,
        help="API operation wait timeout in seconds (default: 900)",
    )
    parser.add_argument(
        "--service-account",
        help="Optional runtime service account email",
    )
    parser.add_argument(
        "--gcs-bucket",
        help="Cloud Storage bucket to mount; use the bucket name without gs://",
    )
    parser.add_argument(
        "--mount-path",
        default="/app/artifacts",
        help="Container path for the GCS mount (default: /app/artifacts)",
    )
    parser.add_argument(
        "--gcs-volume-name",
        default="artifacts",
        help="Cloud Run volume name (default: artifacts)",
    )
    parser.add_argument(
        "--gcs-read-only",
        action="store_true",
        help="Mount the Cloud Storage bucket as read-only",
    )
    parser.add_argument(
        "--gcs-mount-option",
        action="append",
        default=[],
        metavar="OPTION",
        help="GCS FUSE mount option, for example uid=1000; may be repeated",
    )
    parser.add_argument(
        "--set-env",
        action="append",
        default=[],
        metavar="KEY=VALUE",
        help="Set an environment variable; may be repeated",
    )
    parser.add_argument(
        "--execute-now",
        action="store_true",
        help="Start an execution after deployment and return immediately",
    )
    parser.add_argument(
        "--wait-for-execution",
        action="store_true",
        help="Wait for execution completion (requires --execute-now)",
    )
    args = parser.parse_args()

    if args.tasks < 1:
        parser.error("--tasks must be at least 1")
    if not 1 <= args.parallelism <= args.tasks:
        parser.error("--parallelism must be between 1 and --tasks")
    if args.max_retries < 0:
        parser.error("--max-retries cannot be negative")
    if args.task_timeout < 1 or args.operation_timeout < 1:
        parser.error("timeouts must be positive")
    if args.wait_for_execution and not args.execute_now:
        parser.error("--wait-for-execution requires --execute-now")
    if args.gcs_bucket:
        args.gcs_bucket = args.gcs_bucket.removeprefix("gs://").rstrip("/")
        if "/" in args.gcs_bucket:
            parser.error("--gcs-bucket must be a bucket name, not an object path")
        if not args.mount_path.startswith("/"):
            parser.error("--mount-path must be an absolute container path")
        if not args.gcs_volume_name:
            parser.error("--gcs-volume-name cannot be empty")
    try:
        args.environment = parse_env(args.set_env)
    except argparse.ArgumentTypeError as error:
        parser.error(str(error))
    return args


def build_job(args: argparse.Namespace, name: str) -> run_v2.Job:
    """Build a Cloud Run Job API resource from command-line arguments."""
    volume_mounts = []
    volumes = []
    if args.gcs_bucket:
        volume_mounts.append(
            run_v2.VolumeMount(
                name=args.gcs_volume_name,
                mount_path=args.mount_path,
            )
        )
        volumes.append(
            run_v2.Volume(
                name=args.gcs_volume_name,
                gcs=run_v2.GCSVolumeSource(
                    bucket=args.gcs_bucket,
                    read_only=args.gcs_read_only,
                    mount_options=args.gcs_mount_option,
                ),
            )
        )

    container = run_v2.Container(
        image=args.image,
        env=args.environment,
        volume_mounts=volume_mounts,
        resources=run_v2.ResourceRequirements(
            limits={"cpu": args.cpu, "memory": args.memory}
        ),
    )
    task = run_v2.TaskTemplate(
        containers=[container],
        volumes=volumes,
        max_retries=args.max_retries,
        timeout=Duration(seconds=args.task_timeout),
    )
    if args.service_account:
        task.service_account = args.service_account

    return run_v2.Job(
        name=name,
        template=run_v2.ExecutionTemplate(
            task_count=args.tasks,
            parallelism=args.parallelism,
            template=task,
        ),
    )


def deploy(args: argparse.Namespace) -> tuple[run_v2.JobsClient, run_v2.Job]:
    """Create the Job if absent, otherwise update it, then return the Job."""
    client = run_v2.JobsClient()
    parent = f"projects/{args.project}/locations/{args.region}"
    name = client.job_path(args.project, args.region, args.job)
    job = build_job(args, name)

    try:
        current = client.get_job(name=name)
    except NotFound:
        print(f"Creating Cloud Run Job: {name}", flush=True)
        # CreateJobRequest derives the resource name from parent + job_id and
        # rejects a name set on the Job object. UpdateJob requires the name.
        job.name = ""
        operation = client.create_job(parent=parent, job=job, job_id=args.job)
        action = "created"
    else:
        job.etag = current.etag
        print(f"Updating Cloud Run Job: {name}", flush=True)
        operation = client.update_job(job=job)
        action = "updated"

    deployed = operation.result(timeout=args.operation_timeout)
    print(f"Job {action} successfully: {deployed.name}", flush=True)
    print(f"Image: {args.image}", flush=True)
    if args.gcs_bucket:
        access = "read-only" if args.gcs_read_only else "read-write"
        print(
            f"GCS mount: gs://{args.gcs_bucket} -> {args.mount_path} ({access})",
            flush=True,
        )
    return client, deployed


def main() -> int:
    args = parse_args()
    try:
        client, job = deploy(args)
        if args.execute_now:
            print(f"Executing Cloud Run Job: {job.name}", flush=True)
            operation = client.run_job(name=job.name)
            print(
                f"Execution request accepted: {operation.operation.name}",
                flush=True,
            )
            if args.wait_for_execution:
                execution = operation.result(timeout=args.operation_timeout)
                print(
                    f"Execution completed successfully: {execution.name}",
                    flush=True,
                )
        return 0
    except TimeoutError:
        print(f"Timed out after {args.operation_timeout} seconds.", file=sys.stderr)
        return 2
    except (GoogleAPICallError, GoogleAuthError, RetryError) as error:
        print(f"Google Cloud API error: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
