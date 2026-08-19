# Quy trình chạy training bằng Cloud Run Job

Tài liệu này giải thích cách source code trong project được build và chạy trên Google Cloud Run Job.

## 1. Các thành phần tham gia

| Thành phần | Vai trò |
|---|---|
| Máy local | Chứa source code, `Dockerfile` và chạy lệnh `gcloud` |
| Cloud Storage | Lưu tạm gói source ZIP để Cloud Build sử dụng |
| Cloud Build | Đọc source và build container image theo `Dockerfile` |
| Artifact Registry | Lưu container image đã build |
| Cloud Run Job | Lưu cấu hình Job và tạo execution để chạy image |
| Cloud Logging | Thu thập stdout, stderr và trạng thái execution |

Project được sử dụng trong tài liệu:

```text
Project name: DE-Lab
Project ID:   de-lab-505802
Region:       asia-southeast1
Job name:     iris-training
```

## 2. Sơ đồ tổng thể

```mermaid
sequenceDiagram
    actor User as Người dùng
    participant CLI as gcloud CLI
    participant GCS as Cloud Storage
    participant Build as Cloud Build
    participant AR as Artifact Registry
    participant Run as Cloud Run Job
    participant Logs as Cloud Logging

    User->>CLI: gcloud run jobs deploy --source .
    CLI->>CLI: Lọc file và tạo source ZIP
    CLI->>GCS: Upload source ZIP
    Build->>GCS: Tải source ZIP
    Build->>Build: Giải nén và docker build
    Build->>AR: Push container image
    CLI->>Run: Tạo/cập nhật Job với image mới
    User->>Run: Execute Job
    Run->>AR: Pull container image
    Run->>Run: Tạo container và chạy src/iris_training/train.py
    Run->>Logs: Gửi stdout, stderr, trạng thái
    Run-->>User: Execution thành công hoặc thất bại
```

### Flow chart deploy và chạy training

```mermaid
flowchart TD
    A([Bắt đầu]) --> B{Source code đã thay đổi?}

    B -- Có --> C[Chạy gcloud run jobs deploy --source .]
    C --> D[Lọc file theo .gcloudignore hoặc .gitignore]
    D --> E[Đóng gói source thành ZIP]
    E --> F[Upload ZIP lên Cloud Storage]
    F --> G[Cloud Build tải và giải nén ZIP]
    G --> H[Build image theo Dockerfile]
    H --> I{Build thành công?}
    I -- Không --> J[Đọc Cloud Build logs và sửa lỗi]
    J --> C
    I -- Có --> K[Push image lên Artifact Registry]
    K --> L[Tạo hoặc cập nhật Cloud Run Job]

    B -- Không --> M{Cloud Run Job đã tồn tại?}
    M -- Không --> C
    M -- Có --> N[Giữ nguyên image hiện tại]

    L --> O{Có execute-now?}
    O -- Không --> P[Chờ lệnh jobs execute hoặc scripts/submit_job.py]
    O -- Có --> Q[Tạo Job execution]
    P --> Q
    N --> Q

    Q --> R[Cloud Run pull image]
    R --> S[Tạo task và container]
    S --> T[Chạy python src/iris_training/train.py]
    T --> U{Exit code bằng 0?}
    U -- Không --> V[Execution FAILED]
    U -- Có --> W[Execution SUCCEEDED]

    V --> X[Đọc lỗi trong Cloud Logging]
    W --> Y[Đọc accuracy trong Cloud Logging]
    Y --> Z{Cần lưu model lâu dài?}
    Z -- Không --> AA([Kết thúc])
    Z -- Có --> AB[Upload model và metrics lên Cloud Storage]
    AB --> AA
```

Nhánh bên trái là quy trình **deploy** và tạo image mới. Nhánh bên phải bỏ qua build, sử dụng image hiện tại và chỉ tạo một **execution** mới.

## 3. Giai đoạn deploy từ source

Lệnh deploy:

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

### Bước 1: Đóng gói source

`gcloud` đọc thư mục hiện tại và loại bỏ các file không cần upload theo `.gcloudignore`. Nếu không có `.gcloudignore`, `gcloud` có thể tạo quy tắc dựa trên `.gitignore`.

Các file cần thiết cho build gồm:

```text
Dockerfile
src/iris_training/train.py
requirements.txt
```

Source còn lại được đóng gói thành file ZIP.

### Bước 2: Upload source lên Cloud Storage

Gói ZIP được upload vào bucket do quá trình source deployment sử dụng. Với project này, object có dạng:

```text
gs://run-sources-de-lab-505802-asia-southeast1/jobs/iris-training/<source-id>.zip
```

Cloud Storage ở bước này chỉ lưu **source build**, không phải nơi tự động lưu model sau training.

### Bước 3: Cloud Build đọc và giải nén source

Cloud Build service account cần quyền đọc object ZIP. Service account hiện dùng cho build:

```text
37370061570-compute@developer.gserviceaccount.com
```

Service account đã được cấp role:

```text
roles/run.builder
```

Role này cung cấp các quyền cần thiết cho quá trình build Cloud Run từ source. Project này cũng cấp `roles/storage.objectViewer` ở source bucket để service account đọc gói ZIP.

### Bước 4: Build container image

Vì thư mục source có `Dockerfile`, Cloud Build thực hiện tương đương:

```bash
docker build -t IMAGE_URL .
```

Các bước trong `Dockerfile`:

1. Dùng base image `python:3.11-slim`.
2. Cài dependency từ `requirements.txt`.
3. Copy `src/iris_training/train.py` vào image.
4. Tạo user không phải root.
5. Đặt lệnh mặc định:

```dockerfile
CMD ["python", "src/iris_training/train.py"]
```

Training chưa chạy trong lúc build. `src/iris_training/train.py` chỉ chạy khi Cloud Run tạo container từ image.

### Bước 5: Push image lên Artifact Registry

Sau khi build thành công, Cloud Build push image vào Artifact Registry. Khi deploy bằng `--source`, Google Cloud có thể tạo và quản lý repository source-deploy tự động. Image của project có dạng:

```text
asia-southeast1-docker.pkg.dev/de-lab-505802/cloud-run-source-deploy/iris-training:<tag>
```

Artifact Registry lưu image để Cloud Run có thể pull lại ở nhiều lần execution. Source ZIP và container image là hai artifact khác nhau:

| Artifact | Nơi lưu | Mục đích |
|---|---|---|
| Source ZIP | Cloud Storage | Đầu vào cho Cloud Build |
| Container image | Artifact Registry | Đầu vào chạy của Cloud Run |

### Bước 6: Tạo hoặc cập nhật Cloud Run Job

Cloud Run lưu cấu hình Job, bao gồm:

- Image cần chạy.
- Số task.
- CPU và memory.
- Timeout.
- Số lần retry.
- Environment variables và secrets nếu có.
- Runtime service account nếu được cấu hình.

Deploy không đồng nghĩa với execute. Nếu không có `--execute-now`, Job chỉ được tạo hoặc cập nhật và chưa chạy training.

## 4. Giai đoạn execute training

Chạy một Job đã deploy:

```bash
gcloud run jobs execute iris-training \
  --project de-lab-505802 \
  --region asia-southeast1 \
  --wait
```

Cloud Run thực hiện các bước:

1. Tạo một execution mới.
2. Pull image được cấu hình từ Artifact Registry.
3. Tạo một task và container.
4. Chạy `CMD ["python", "src/iris_training/train.py"]` từ image.
5. Thu thập exit code, stdout và stderr.
6. Đánh dấu execution thành công nếu task trả exit code `0`.
7. Đánh dấu execution thất bại nếu task trả exit code khác `0`, timeout hoặc không thể khởi động.

Với `--wait`, terminal chờ đến khi execution kết thúc. Nếu bỏ `--wait`, câu lệnh trả về sau khi execution được tạo và training tiếp tục chạy trên Cloud Run.

## 5. Deploy và execute trong một lệnh

Có thể build, deploy và chạy ngay:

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

`--execute-now` tạo execution sau khi deploy thành công. `--wait` yêu cầu CLI chờ execution hoàn tất.

## 6. Chạy bằng Python SDK

Script `scripts/submit_job.py` không upload source và không build lại image. Script chỉ yêu cầu Cloud Run tạo một execution từ Job đã deploy:

```bash
python scripts/submit_job.py \
  --project de-lab-505802 \
  --region asia-southeast1 \
  --job iris-training
```

Service account của script cần `roles/run.invoker` để tạo execution. Vì script gọi `operation.result()` và chờ kết quả, service account cũng cần `run.operations.get`; project này cấp quyền đó qua role read-only `roles/run.viewer`.

Luồng SDK:

```text
scripts/submit_job.py
     ↓
Application Default Credentials
     ↓
Cloud Run Jobs API: jobs.run
     ↓
Execution mới sử dụng image hiện tại của Job
```

Nếu source code thay đổi, cần deploy lại bằng `gcloud run jobs deploy --source .` trước. Chạy `scripts/submit_job.py` nhiều lần chỉ tạo nhiều execution từ image đang được Job tham chiếu.

## 7. Log và kết quả

`src/iris_training/train.py` ghi kết quả ra stdout:

```text
Model saved to /app/artifacts/iris_model.joblib
Test accuracy: 0.933
```

Cloud Run chuyển stdout và stderr sang Cloud Logging. Đọc log bằng:

```bash
gcloud logging read \
  'resource.type="cloud_run_job" AND resource.labels.job_name="iris-training"' \
  --project de-lab-505802 \
  --limit 50 \
  --format 'value(textPayload)'
```

Liệt kê các execution:

```bash
gcloud run jobs executions list \
  --job iris-training \
  --project de-lab-505802 \
  --region asia-southeast1
```

## 8. Vòng đời của model

Container có filesystem tạm thời. File sau được tạo trong container:

```text
/app/artifacts/iris_model.joblib
```

Khi task kết thúc, không nên xem filesystem container là nơi lưu model lâu dài.

- Nếu mục tiêu chỉ là kiểm tra training: đọc accuracy trong Cloud Logging.
- Nếu cần sử dụng model sau training: upload `iris_model.joblib` và `metrics.json` lên Cloud Storage trước khi process kết thúc.

Luồng lưu model lâu dài nên là:

```text
Cloud Run Job
     ↓
src/iris_training/train.py tạo model
     ↓
Upload model + metrics
     ↓
Cloud Storage model bucket
```

## 9. Hai identity cần phân biệt

### Build service account

Được Cloud Build sử dụng để:

- Đọc source ZIP.
- Build image.
- Push image lên Artifact Registry.

Project hiện dùng:

```text
37370061570-compute@developer.gserviceaccount.com
```

### Runtime service account

Được container sử dụng trong lúc training. Nếu `src/iris_training/train.py` cần upload model lên Cloud Storage, runtime service account phải có quyền ghi vào model bucket.

Không nên nhầm quyền build với quyền runtime. `roles/run.builder` không có nghĩa là container training tự động có quyền ghi model vào mọi bucket.

## 10. Khi nào Cloud Build chạy lại?

| Thao tác | Build image mới? | Tạo execution? |
|---|---:|---:|
| `jobs deploy --source .` | Có | Không, trừ khi có `--execute-now` |
| `jobs deploy --image IMAGE` | Không | Không, trừ khi có `--execute-now` |
| `jobs execute` | Không | Có |
| `scripts/submit_job.py` | Không | Có |

Quy tắc thực tế:

- Code thay đổi: deploy lại để build image mới.
- Chỉ muốn chạy lại training với image hiện tại: execute Job.
- Cấu hình CPU, memory hoặc environment thay đổi: update/deploy lại Job; không nhất thiết build image mới nếu dùng `--image`.

## 11. Tài liệu chính thức

- [Deploy Cloud Run Job](https://cloud.google.com/sdk/gcloud/reference/run/jobs/deploy)
- [Create Cloud Run jobs](https://cloud.google.com/run/docs/create-jobs)
- [Execute Cloud Run jobs](https://cloud.google.com/run/docs/execute/jobs)
- [Deploy from source](https://cloud.google.com/run/docs/deploying-source-code)
- [Cloud Run service identity](https://cloud.google.com/run/docs/securing/service-identity)
