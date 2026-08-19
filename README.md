# Iris Training trên Google Cloud Run Job

> Xem tài liệu chi tiết về toàn bộ vòng đời source, image và execution tại [docs/cloud-run-job-workflow.md](docs/cloud-run-job-workflow.md).
>
> Xem tổng quan Cloud Run, Services, Jobs, Worker Pools và scheduling tại [docs/cloud-run-overview.md](docs/cloud-run-overview.md).
>
> Báo cáo kiến trúc dành cho Tech Lead: [docs/tech-lead-cloud-run-report.md](docs/tech-lead-cloud-run-report.md).
>
> Hướng dẫn từng câu lệnh CLI để tự build image từ source local và chạy Cloud Run Job: [docs/cloud-run-job-cli-source-build.md](docs/cloud-run-job-cli-source-build.md).
>
> Runbook CLI tách riêng từng bước cho Job demo `iris-traning-demo`: [docs/iris-traning-demo-cli-step-by-step.md](docs/iris-traning-demo-cli-step-by-step.md).

Project minh hoạ quy trình training Data Science tối giản bằng Cloud Run Job:

```text
Source code + Dockerfile
          ↓
Cloud Build tạo container image
          ↓
Artifact Registry lưu image
          ↓
Cloud Run Job chạy python src/iris_training/train.py
          ↓
Training hoàn thành và container kết thúc
```

Cloud Run **không chạy trực tiếp source code**. Cloud Run luôn chạy container image. Khi dùng `--source .`, Google Cloud tự gọi Cloud Build để build `Dockerfile`, push image lên Artifact Registry và cấu hình Cloud Run Job sử dụng image đó.

## Cấu trúc project

```text
google-cloud-lab/
├── src/iris_training/       # Mã training chạy trong Cloud Run Job
│   ├── __init__.py
│   └── train.py
├── scripts/                 # Công cụ quản trị Cloud Run bằng Python SDK
│   ├── deploy_image_job.py
│   └── submit_job.py
├── tests/                   # Unit test
│   └── test_train.py
├── docs/                    # Báo cáo và runbook chi tiết
├── artifacts/               # Output local, không đưa vào image/source upload
├── Dockerfile
├── requirements.txt         # Dependency training, Cloud Run SDK và test
└── pyproject.toml            # Cấu hình pytest
```

Việc tách `src/` và `scripts/` giúp phân biệt rõ hai nhóm mã:

- `src/iris_training/train.py` chạy bên trong container để train model.
- Các file trong `scripts/` chạy bên ngoài container để deploy hoặc execute Job.

Model local được ghi vào `artifacts/iris_model.joblib`, còn kết quả đánh giá được
ghi vào `artifacts/metrics.json`. Thư mục `artifacts/` và các virtual environment
được ignore nên không nằm trong source upload hoặc bản commit.

Model sử dụng pipeline `StandardScaler + LogisticRegression`. Kết quả hiện tại trên tập test là khoảng **93,3% accuracy**.

## 1. Chạy thử local

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python src/iris_training/train.py
```

Kết quả được tạo trong thư mục `artifacts/`.

### Chạy kiểm thử

```bash
pip install -r requirements.txt
pytest
```

Test sử dụng thư mục tạm và không ghi đè model trong `artifacts/`.

## 2. Điều kiện sử dụng Cloud Run

Cần chuẩn bị:

- Một Google Cloud project đã liên kết Billing Account.
- Google Cloud CLI (`gcloud`) đã được cài đặt.
- Tài khoản có quyền dùng Cloud Run, Cloud Build và Artifact Registry.
- Các API `run.googleapis.com`, `cloudbuild.googleapis.com` và `artifactregistry.googleapis.com` đã bật.

### Xác thực trên máy local

`gcloud` CLI và Python SDK sử dụng hai kho credential khác nhau:

- `gcloud auth login`: xác thực cho các câu lệnh `gcloud`.
- `gcloud auth application-default login`: tạo Application Default Credentials (ADC) cho `scripts/submit_job.py` và các Google Cloud client library.

Đăng nhập bằng tài khoản Google Cloud của bạn:

```bash
gcloud auth login data.engineer.vnptai@gmail.com
gcloud auth application-default login
```

Cấu hình project và quota project cho ADC:

```bash
gcloud config set account data.engineer.vnptai@gmail.com
gcloud config set project de-lab-505802
gcloud config set run/region asia-southeast1

gcloud auth application-default set-quota-project de-lab-505802
```

Kiểm tra cấu hình đang sử dụng:

```bash
gcloud auth list
gcloud config list
gcloud projects describe de-lab-505802
```

Sau khi có ADC, `scripts/submit_job.py` tự tìm credential; không cần truyền token hoặc đường dẫn credential vào code.

Không commit credential, access token hoặc service-account key vào repository. Nếu chạy trong CI/CD, ưu tiên Workload Identity Federation hoặc service-account impersonation thay vì lưu JSON key lâu dài.

Bật API:

```bash
gcloud services enable \
  run.googleapis.com \
  cloudbuild.googleapis.com \
  artifactregistry.googleapis.com \
  --project de-lab-505802
```

> Project `de-lab-505802` (`DE-Lab`) đang ACTIVE và đã liên kết Billing Account.

## 3. Cách A — Submit bằng câu lệnh gcloud

### 3.1 Deploy từ source

Đây là cách đơn giản nhất. Chạy tại thư mục chứa `Dockerfile`:

```bash
gcloud run jobs deploy iris-training \
  --project de-lab-505802 \
  --region asia-southeast1 \
  --source . \
  --tasks 1 \
  --max-retries 0 \
  --task-timeout 10m \
  --memory 1Gi
```

Lệnh này tự động:

1. Upload source code cần thiết.
2. Build image theo `Dockerfile` bằng Cloud Build.
3. Push image lên Artifact Registry do Google Cloud quản lý.
4. Tạo mới hoặc cập nhật Cloud Run Job `iris-training`.

Deploy chỉ tạo/cập nhật Job, chưa nhất thiết chạy training.

### 3.2 Deploy và chạy ngay

Thêm `--execute-now --wait` để build, deploy và đợi training hoàn tất trong một lệnh:

```bash
gcloud run jobs deploy iris-training \
  --project de-lab-505802 \
  --region asia-southeast1 \
  --source . \
  --tasks 1 \
  --max-retries 0 \
  --memory 1Gi \
  --execute-now \
  --wait
```

### 3.3 Chạy lại Job đã deploy

Không cần build lại image nếu code không thay đổi:

```bash
gcloud run jobs execute iris-training \
  --project de-lab-505802 \
  --region asia-southeast1 \
  --wait
```

Nếu bỏ `--wait`, câu lệnh trả về ngay sau khi execution được tạo.

### 3.4 Deploy từ image có sẵn

Nếu image đã được build và push trước đó, dùng `--image` thay cho `--source`:

```bash
gcloud run jobs deploy iris-training \
  --project de-lab-505802 \
  --region asia-southeast1 \
  --image asia-southeast1-docker.pkg.dev/PROJECT_ID/REPOSITORY/iris-trainer:latest \
  --tasks 1 \
  --max-retries 0 \
  --memory 1Gi
```

Không được truyền đồng thời `--source` và `--image`.

## 4. Cách B — Submit bằng Python SDK

Python SDK thường được dùng khi một backend, scheduler hoặc pipeline cần kích hoạt training bằng code.

### Deploy Job từ image bằng SDK

Script `scripts/deploy_image_job.py` tạo mới hoặc cập nhật Job từ image đã có trên Artifact Registry:

```bash
python scripts/deploy_image_job.py
```

Mặc định script deploy:

```text
Project: de-lab-505802
Region:  asia-southeast1
Job:     semi-models-training
Image:   asia-southeast1-docker.pkg.dev/de-lab-505802/training-images/semi-models:latest
CPU:     1
Memory:  4Gi
Timeout: 3600 giây
```

Deploy và chạy ngay:

```bash
python scripts/deploy_image_job.py --execute-now
```

Tuỳ chỉnh cấu hình:

```bash
python scripts/deploy_image_job.py \
  --memory 16Gi \
  --cpu 4 \
  --task-timeout 7200 \
  --set-env MODEL_NAME=semi_models \
  --execute-now
```

Mount Cloud Storage bucket để giữ model sau khi container kết thúc:

```bash
python scripts/deploy_image_job.py \
  --project de-lab-505802 \
  --region asia-southeast1 \
  --job iris-training-demo-sdk \
  --image asia-southeast1-docker.pkg.dev/de-lab-505802/training-images/semi-models:latest \
  --service-account 37370061570-compute@developer.gserviceaccount.com \
  --cpu 2 \
  --memory 8Gi \
  --task-timeout 3600 \
  --gcs-bucket de-lab-505802-iris-training-demo-sdk-artifacts \
  --mount-path /app/mlruns \
  --execute-now
```

Image `semi-models:latest` ghi MLflow output vào `/app/mlruns`, vì vậy bucket phải được mount đúng tại path này. Runtime service account phải có `roles/storage.objectUser` trên bucket nếu cần ghi artifact. Chỉ truyền tên bucket cho `--gcs-bucket`; script cũng chấp nhận và tự bỏ tiền tố `gs://`.

Service account chạy script deploy cần `roles/run.developer`, `roles/run.viewer`, quyền đọc image trong Artifact Registry và `roles/iam.serviceAccountUser` nếu chỉ định runtime service account.

### 4.1 Cài SDK và xác thực

```bash
pip install -r requirements.txt
gcloud auth application-default login
```

Application Default Credentials được Python client tự động sử dụng.

### 4.2 Chạy một Job đã tồn tại

Job phải được deploy trước bằng `gcloud` hoặc được tạo từ một image có sẵn.

Project đã cung cấp script `scripts/submit_job.py`. Cài dependency dành cho máy submit:

```bash
pip install -r requirements.txt
gcloud auth application-default login
```

Submit training:

```bash
python scripts/submit_job.py \
  --project de-lab-505802 \
  --region asia-southeast1 \
  --job iris-training \
  --timeout 900
```

Script tạo một execution mới, chờ execution hoàn tất và trả exit code `0` khi thành công. Exit code `1` biểu thị lỗi Cloud Run API; exit code `2` biểu thị hết thời gian chờ.

Service account chạy script cần:

- `roles/run.invoker` trên Job để gọi `jobs.run`.
- `roles/run.viewer` trên project để SDK polling long-running operation bằng `run.operations.get` và đọc trạng thái execution.

Ví dụ cấp quyền đọc operation:

```bash
gcloud projects add-iam-policy-binding de-lab-505802 \
  --member="serviceAccount:cloud-run-job-submitter@de-lab-505802.iam.gserviceaccount.com" \
  --role="roles/run.viewer" \
  --condition=None
```

Phần code cốt lõi của script:

```python
from google.cloud import run_v2

PROJECT_ID = "de-lab-505802"
REGION = "asia-southeast1"
JOB_NAME = "iris-training"

client = run_v2.JobsClient()
name = client.job_path(PROJECT_ID, REGION, JOB_NAME)

operation = client.run_job(name=name)
execution = operation.result()

print(f"Execution hoàn thành: {execution.name}")
```

Đây là cách tương đương về mục đích với:

```bash
gcloud run jobs execute iris-training --wait
```

### 4.3 Tạo Job từ image bằng Python SDK

Cloud Run SDK nhận URL của **image đã tồn tại**; đoạn code này không build Dockerfile local.

```python
from google.cloud import run_v2

PROJECT_ID = "de-lab-505802"
REGION = "asia-southeast1"
JOB_NAME = "iris-training"
IMAGE = (
    "asia-southeast1-docker.pkg.dev/"
    "de-lab-505802/ds-training/iris-trainer:latest"
)

client = run_v2.JobsClient()
parent = f"projects/{PROJECT_ID}/locations/{REGION}"

job = run_v2.Job(
    template=run_v2.ExecutionTemplate(
        task_count=1,
        template=run_v2.TaskTemplate(
            containers=[run_v2.Container(image=IMAGE)],
            max_retries=0,
        ),
    )
)

operation = client.create_job(
    parent=parent,
    job=job,
    job_id=JOB_NAME,
)
created_job = operation.result()
print(f"Đã tạo Job: {created_job.name}")

run_operation = client.run_job(name=created_job.name)
execution = run_operation.result()
print(f"Execution hoàn thành: {execution.name}")
```

Nếu muốn SDK thực hiện toàn bộ từ source, cần gọi thêm Cloud Build API để build/push image trước, sau đó truyền URL image cho Cloud Run API. Với project nhỏ, `gcloud run jobs deploy --source .` ngắn và dễ vận hành hơn.

## 5. Xem trạng thái và log

Mô tả cấu hình Job:

```bash
gcloud run jobs describe iris-training \
  --project de-lab-505802 \
  --region asia-southeast1
```

Liệt kê các lần chạy:

```bash
gcloud run jobs executions list \
  --job iris-training \
  --project de-lab-505802 \
  --region asia-southeast1
```

Đọc log training:

```bash
gcloud logging read \
  'resource.type="cloud_run_job" AND resource.labels.job_name="iris-training"' \
  --project de-lab-505802 \
  --limit 50 \
  --format 'value(textPayload)'
```

Log thành công dự kiến:

```text
Model saved to /app/artifacts/iris_model.joblib
Test accuracy: 0.933
```

## 6. Lưu ý về file model

Filesystem của Cloud Run Job là tạm thời. Khi container kết thúc, file `/app/artifacts/iris_model.joblib` không phải nơi lưu trữ model lâu dài.

- Nếu chỉ target test training: xem accuracy trong Cloud Logging là đủ.
- Nếu cần sử dụng model sau training: sửa `src/iris_training/train.py` để upload model và metrics lên Cloud Storage.

## 7. Các lệnh thường dùng

```bash
# Build/deploy lại khi source thay đổi
gcloud run jobs deploy iris-training --source . --region asia-southeast1

# Submit một lần training mới
gcloud run jobs execute iris-training --region asia-southeast1 --wait

# Xem Job
gcloud run jobs describe iris-training --region asia-southeast1

# Xoá Job khi không còn sử dụng
gcloud run jobs delete iris-training --region asia-southeast1
```

## Tài liệu chính thức

- [Create Cloud Run jobs](https://cloud.google.com/run/docs/create-jobs)
- [Execute Cloud Run jobs](https://cloud.google.com/run/docs/execute/jobs)
- [gcloud run jobs deploy](https://cloud.google.com/sdk/gcloud/reference/run/jobs/deploy)
- [Python Cloud Run client library](https://cloud.google.com/python/docs/reference/run/latest)
