# Run Phase 1 as a private Cloud Run Job

This optional batch job runs the sample in `examples/pilot.json` once, with
downloads enabled and a 40 MB source budget. It imports only the files
that pass the same checks as the local CLI. It has no web endpoint, schedule
or social accounts.

**Planned AI jobs.** In the [daily workflow](docs/BUILD.md#where-ai-fits-in-the-proposed-daily-run),
Cloud Scheduler starts a topic picker that prepares a fresh brief for Scout.
The picker that exists today uses Apple's on-device model, so it runs on the
creator's Mac and is not part of this package.
After production, a separate QA job checks the private video, narration and
subtitles before the creator reviews the finished cut. The commands below
deploy only the fixed Phase 1 pilot.

The [Cloud Run service identity](https://docs.cloud.google.com/run/docs/securing/service-identity)
accesses a dedicated, private Cloud Storage bucket without a key file.
The job restores cached metadata, receipts and media from the chosen prefix
to a temporary directory. It sends changes back, writing the HTML report
last. It never removes cloud objects. Keep the bucket exclusive to this job
and trusted reviewers.

## Before deploying

These commands create billable Google Cloud resources. Review project billing,
[Cloud Run allowances](https://cloud.google.com/run/pricing), storage and
build charges first. Alerts alone do not stop spending. A billing-enabled
project, authenticated Google Cloud CLI and permission to provision the job,
service account, repository and bucket are required. Run from the project root.
Replace the project and globally unique bucket names.

~~~sh
PROJECT="your-project-id"
REGION="us-central1"
BUCKET="your-private-scout-bucket"
JOB="media-scout"
IDENTITY="${JOB}@${PROJECT}.iam.gserviceaccount.com"
IMAGE="${REGION}-docker.pkg.dev/${PROJECT}/scout/phase1:pilot"
PREFIX="gs://${BUCKET}/phase1"

gcloud services enable run.googleapis.com artifactregistry.googleapis.com \
  cloudbuild.googleapis.com storage.googleapis.com iam.googleapis.com --project="$PROJECT"
gcloud iam service-accounts create "$JOB" --project="$PROJECT"
gcloud storage buckets create "gs://$BUCKET" --project="$PROJECT" \
  --location="$REGION" --uniform-bucket-level-access --public-access-prevention
gcloud storage buckets add-iam-policy-binding "gs://$BUCKET" --project="$PROJECT" \
  --member="serviceAccount:$IDENTITY" --role=roles/storage.objectUser
gcloud artifacts repositories create scout --project="$PROJECT" \
  --location="$REGION" --repository-format=docker
~~~

The [object user role](https://cloud.google.com/storage/docs/access-control/iam-roles)
applies to the entire bucket. Keep unrelated data elsewhere. Use a Cloud
Build identity that can write to the repository. Do not give the runtime
identity access to build or deploy resources.

## Build and run

Confirm that the example contains only intended queries. The explicit
[build ignore file](https://docs.cloud.google.com/sdk/gcloud/reference/builds/submit)
keeps local media, credentials and the virtual environment out of the upload.

~~~sh
gcloud builds submit . --ignore-file=.dockerignore --project="$PROJECT" \
  --region="$REGION" --tag="$IMAGE"
gcloud run jobs deploy "$JOB" --project="$PROJECT" --region="$REGION" \
  --image="$IMAGE" --service-account="$IDENTITY" \
  --tasks=1 --parallelism=1 --max-retries=0 --task-timeout=15m \
  --cpu=2 --memory=2Gi --set-env-vars="SCOUT_GCS_URI=$PREFIX"
gcloud run jobs execute "$JOB" --project="$PROJECT" --region="$REGION" --wait
~~~

Wait for one execution to finish before starting another on the same prefix.
The [single-task configuration](https://docs.cloud.google.com/run/docs/create-jobs)
applies within a job execution. It does not serialize separate executions.
Object [generation checks](https://cloud.google.com/storage/docs/request-preconditions)
reject conflicting writes. Sync is per object, so a failed run can leave some
new files without an updated report. Check logs and rerun once the cause is
resolved.

## Inspect and reuse the results

Use a private local directory so the report can resolve relative video paths.
This operation can incur transfer charges.

~~~sh
mkdir -p library/cloud
gcloud storage rsync "$PREFIX" library/cloud --recursive --project="$PROJECT"
~~~

Open `library/cloud/report.html` locally. Check the run time, usable files,
source credits, receipts and any provider errors. Run the same job a second
time to check reuse. A successful job can still report missing source rights.

The [writable filesystem uses job memory](https://docs.cloud.google.com/run/docs/configuring/jobs/memory-limits).
The entrypoint rejects libraries over 256 MiB, including previews and receipts.
For a larger collection, plan selective retrieval before increasing that limit.
Keep prior builds, report versions, soft-deleted objects and cache storage in
the cost review. No recurring trigger is created.

A provider outage can leave a useful partial report. The job preserves verified
imports and the partial report, then exits nonzero to signal the failure.
An incomplete run without both reports leaves the prior snapshot in place.
