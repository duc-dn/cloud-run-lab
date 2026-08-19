# Báo cáo kỹ thuật: Google Cloud Run và Cloud Run Jobs

Phạm vi: Tổng quan Cloud Run và phân tích chuyên sâu Cloud Run Jobs cho batch/training workload

Project PoC: DE-Lab (de-lab-505802)

Region: asia-southeast1

## 1. Executive summary

Cloud Run là nền tảng serverless managed container của Google Cloud. Nhóm phát triển cung cấp source code hoặc container image; Google quản lý compute, container lifecycle, scaling, revision, networking nền tảng, logging và tích hợp IAM.

Cloud Run có ba loại workload chính:

- **Service:** nhận HTTP/gRPC request hoặc event, có endpoint và autoscaling.
- **Job:** chạy batch/task đến khi hoàn thành rồi thoát.
- **Worker Pool:** chạy background consumer liên tục, không có endpoint và không autoscale mặc định.

Đối với workload model training hiện tại, **Cloud Run Job** là lựa chọn phù hợp vì:

- Training có điểm bắt đầu và kết thúc rõ ràng.
- Không cần HTTP endpoint.
- Có thể chạy thủ công, qua SDK/API hoặc theo lịch.
- Chỉ sử dụng compute trong thời gian execution chạy.
- Có thể cấu hình CPU, memory, timeout, retry, task count và parallelism.

Hai luồng triển khai được hỗ trợ:

1. **Deploy từ source local:** `gcloud` đóng gói source, Cloud Build tạo image, Artifact Registry lưu image, Cloud Run chạy image.
2. **Deploy image có sẵn:** local Docker image được tag/push vào Artifact Registry, sau đó Cloud Run Job tham chiếu image đó mà không build lại.

Kết luận đề xuất:

- Dùng deploy từ source cho project nhỏ, source có Dockerfile và cần quy trình đơn giản.
- Dùng prebuilt image cho CI/CD, image lớn, cần kiểm soát version/digest và tách biệt build với runtime.
- Dùng Cloud Storage cho model artifacts; không dựa vào filesystem tạm thời của container.
- Dùng Cloud Scheduler để chạy Job định kỳ.
- Tách build service account, deployer/submitter service account và runtime service account theo nguyên tắc least privilege.

## 2. Cloud Run là gì?

Cloud Run chạy container trên hạ tầng được Google quản lý hoàn toàn. Nhóm phát triển không phải vận hành VM hoặc Kubernetes cluster.

```mermaid
flowchart LR
    A[Source code hoặc container image] --> B[Cloud Run]
    B --> C[Provision compute]
    B --> D[Container lifecycle]
    B --> E[Scaling]
    B --> F[Revision và rollout]
    B --> G[IAM và service identity]
    B --> H[Cloud Logging và Monitoring]
```

### Cloud Run quản lý

- Hạ tầng compute và execution environment.
- Pull image và khởi động container.
- Revision khi cấu hình hoặc image thay đổi.
- HTTPS/TLS và request routing cho Service.
- Autoscaling cho Service.
- Task, retry và execution state cho Job.
- Instance allocation cho Worker Pool.
- Tích hợp Cloud Logging, Monitoring và IAM.

### Nhóm phát triển quản lý

- Application code và logic nghiệp vụ.
- Dockerfile, dependency và image security.
- CPU, memory, timeout, task/parallelism.
- Runtime service account và quyền truy cập downstream.
- Data persistence, database, bucket và model registry.
- Monitoring nghiệp vụ, alert và quy trình retry phù hợp.

## 3. So sánh Service, Job và Worker Pool

| Tiêu chí       | Service                             | Job                                       | Worker Pool                          |
| ---------------- | ----------------------------------- | ----------------------------------------- | ------------------------------------ |
| Mục đích      | Request/event workload              | Batch workload hữu hạn                  | Background pull workload liên tục  |
| Endpoint         | Có HTTPS endpoint                  | Không                                    | Không                               |
| Cần listen port | Có                                 | Không                                    | Không                               |
| Vòng đời      | Chờ và xử lý request            | Chạy rồi thoát                         | Chạy liên tục                     |
| Thành công     | Trả HTTP response                  | Exit code`0`                            | Worker duy trì hoạt động         |
| Scaling          | Tự động                          | Theo task/parallelism mỗi execution      | Thủ công hoặc tự xây autoscaler |
| Schedule         | Scheduler gọi endpoint             | Scheduler gọi Jobs API                   | Không phải use case tự nhiên     |
| Use case         | API, web, webhook, online inference | Training, ETL, migration, batch inference | Kafka/Pub/Sub pull/RabbitMQ consumer |

```mermaid
flowchart TD
    A{Có nhận HTTP request hoặc event?}
    A -- Có --> B[Cloud Run Service]
    A -- Không --> C{Process chạy xong rồi thoát?}
    C -- Có --> D[Cloud Run Job]
    C -- Không --> E{Chủ động pull queue liên tục?}
    E -- Có --> F[Cloud Run Worker Pool]
    E -- Không --> G[Xem xét GKE, Batch hoặc Compute Engine]
```

## 4. Cloud Run Job: resource model

Cloud Run Job là cấu hình bất biến tương đối của workload. Mỗi lần chạy tạo một **execution**; mỗi execution tạo một hoặc nhiều **task**.

```mermaid
flowchart TD
    A[Job configuration] --> B1[Execution 1]
    A --> B2[Execution 2]
    B1 --> C1[Task 0]
    B1 --> C2[Task 1]
    B1 --> C3[Task N]
    C1 --> D{Tất cả task exit 0?}
    C2 --> D
    C3 --> D
    D -- Có --> E[Execution SUCCEEDED]
    D -- Không --> F[Retry theo maxRetries]
    F --> G[Execution FAILED nếu hết retry]
```

### Các khái niệm chính

- **Job:** image và cấu hình dùng để tạo execution.
- **Execution:** một lần chạy cụ thể của Job.
- **Task:** một container instance xử lý một phần công việc.
- **Task count:** tổng số task của execution.
- **Parallelism:** số task tối đa được chạy đồng thời.
- **Max retries:** số lần retry cho một task thất bại.
- **Task timeout:** thời gian tối đa của mỗi task.

Container Job phải:

- Không phụ thuộc HTTP server hoặc biến `PORT`.
- Thoát với code `0` khi thành công.
- Thoát khác `0` khi thất bại.
- Ghi log ra stdout/stderr để Cloud Logging thu thập.

## 5. “Submit Job” có hai nghĩa

Trong vận hành cần phân biệt hai thao tác thường cùng được gọi là submit:

### 5.1 Deploy/create/update Job

Thiết lập hoặc thay đổi:

- Container image.
- CPU, memory và timeout.
- Task count, parallelism và retry.
- Environment variables và secrets.
- Volume mounts.
- Runtime service account.

Deploy không nhất thiết chạy workload.

### 5.2 Execute Job

Tạo một execution từ cấu hình Job hiện tại. Execute không build image mới và không thay đổi cấu hình Job.

```mermaid
flowchart LR
    A[Build/push image] --> B[Deploy Job]
    B --> C[Job configuration ready]
    C --> D1[Execute thủ công]
    C --> D2[Execute bằng SDK/API]
    C --> D3[Execute theo lịch]
    D1 --> E[Execution]
    D2 --> E
    D3 --> E
```

## 6. Các cách deploy và submit

### 6.1 Google Cloud Console

Phù hợp cho thử nghiệm và thao tác thủ công:

1. Vào **Cloud Run → Jobs**.
2. Chọn **Deploy container**.
3. Chọn image, region, CPU, memory, timeout và service account.
4. Tạo Job.
5. Nhấn **Execute** để chạy.

Không nên dùng Console làm nguồn cấu hình duy nhất trong môi trường production vì khó review và tái lập.

### 6.2 gcloud CLI

Deploy từ source:

```bash
gcloud run jobs deploy JOB_NAME \
  --project PROJECT_ID \
  --region REGION \
  --source . \
  --memory 8Gi \
  --cpu 2 \
  --task-timeout 60m
```

`--source .` nghĩa là lấy mã nguồn trong thư mục hiện tại (`.`) làm đầu vào để
deploy. Cloud Run không chạy trực tiếp các file source. `gcloud` đóng gói và
upload source, sau đó yêu cầu Cloud Build tạo container image và lưu image vào
Artifact Registry. Cuối cùng, Cloud Run tạo hoặc cập nhật Job để sử dụng image
vừa được build.

```text
Source code → Cloud Build → Artifact Registry → Cloud Run Job
```

Cách Cloud Build tạo image phụ thuộc vào nội dung thư mục source:

- Nếu có `Dockerfile`, image được build theo `Dockerfile` đó.
- Nếu không có `Dockerfile`, Google Cloud Buildpacks cố gắng nhận diện runtime
  được hỗ trợ, chẳng hạn Python, Node.js, Go hoặc Java, rồi tự tạo image.
- `.gcloudignore` xác định những file không được upload cùng source.

Lệnh `deploy` chỉ tạo hoặc cập nhật cấu hình Job; Job chỉ chạy ngay nếu thêm
`--execute-now`. Nếu không, cần gọi `gcloud run jobs execute` riêng. Mỗi lần
source thay đổi, cần deploy lại để build image mới và cập nhật Job.

Deploy từ image:

```bash
gcloud run jobs deploy JOB_NAME \
  --project PROJECT_ID \
  --region REGION \
  --image REGION-docker.pkg.dev/PROJECT/REPOSITORY/IMAGE:TAG
```

Execute:

```bash
gcloud run jobs execute JOB_NAME \
  --project PROJECT_ID \
  --region REGION \
  --wait
```

Deploy và chạy ngay:

```bash
gcloud run jobs deploy JOB_NAME \
  --image IMAGE_URL \
  --execute-now \
  --wait
```

### 6.3 Python SDK

Python SDK có thể thực hiện cả hai thao tác **deploy** và **execute**, với điều
kiện container image đã được build và push lên một registry mà Cloud Run có thể
truy cập, ví dụ Artifact Registry. Khác với `gcloud ... --source .`, Cloud Run
Python SDK không tự đóng gói source hoặc gọi Cloud Build; cấu hình Job phải tham
chiếu trực tiếp đến URL của image.

```text
Image trong Artifact Registry
        → create/update Cloud Run Job
        → run Job
        → Cloud Run tạo Execution
        → SDK trả operation ID, Job tiếp tục chạy độc lập
```

Repository PoC cung cấp hai script:

- `scripts/deploy_image_job.py`: kiểm tra Job đã tồn tại hay chưa, sau đó gọi
  `JobsClient.create_job()` hoặc `JobsClient.update_job()` với image đã có. Khi
  thêm `--execute-now`, script tạo execution và trả về ngay theo mặc định.
- `scripts/submit_job.py`: gọi `JobsClient.run_job()` để tạo một execution mới và chờ
  execution hoàn thành.

Deploy hoặc cập nhật Job nhưng chưa chạy:

```bash
python scripts/deploy_image_job.py \
  --project de-lab-505802 \
  --region asia-southeast1 \
  --job semi-models-training \
  --image asia-southeast1-docker.pkg.dev/de-lab-505802/training-images/semi-models:latest \
  --cpu 2 \
  --memory 8Gi \
  --task-timeout 3600
```

Deploy, tạo execution rồi trả về ngay, không chờ training hoàn thành:

```bash
python scripts/deploy_image_job.py \
  --project de-lab-505802 \
  --region asia-southeast1 \
  --job semi-models-training \
  --image asia-southeast1-docker.pkg.dev/de-lab-505802/training-images/semi-models:latest \
  --cpu 2 \
  --memory 8Gi \
  --task-timeout 3600 \
  --execute-now
```

Sau khi Cloud Run chấp nhận yêu cầu, script in operation ID và kết thúc. Execution
không phụ thuộc vào process Python và tiếp tục chạy trên Cloud Run. Cách này phù
hợp khi backend không được giữ HTTP request trong suốt thời gian training.

Chỉ khi cần thao tác đồng bộ, thêm `--wait-for-execution`:

```bash
python scripts/deploy_image_job.py \
  --project de-lab-505802 \
  --region asia-southeast1 \
  --job semi-models-training \
  --image asia-southeast1-docker.pkg.dev/de-lab-505802/training-images/semi-models:latest \
  --task-timeout 3600 \
  --operation-timeout 4200 \
  --execute-now \
  --wait-for-execution
```

`--task-timeout` là thời gian tối đa Cloud Run cho phép mỗi task chạy.
`--operation-timeout` là thời gian Python chờ thao tác deploy và, nếu có
`--wait-for-execution`, chờ execution hoàn thành. Client hết thời gian chờ không
tự động hủy execution đang chạy trên Cloud Run.

Nếu Job đã được deploy từ trước, chỉ execute bằng:

```bash
python scripts/submit_job.py \
  --project de-lab-505802 \
  --region asia-southeast1 \
  --job semi-models-training \
  --timeout 4200
```

SDK sử dụng Application Default Credentials (ADC). Khi phát triển local có thể
khởi tạo ADC bằng `gcloud auth application-default login`; trong workload hoặc
CI/CD nên sử dụng service account thay cho tài khoản cá nhân.

Các quyền IAM chính:

- `roles/run.developer`: tạo hoặc cập nhật Cloud Run Job.
- `roles/run.invoker`: execute Job (`run.jobs.run`).
- `roles/run.viewer`: đọc trạng thái Job, execution và long-running operation.
- `roles/iam.serviceAccountUser`: cho phép deployer gán runtime service account
  cho Job.
- `roles/artifactregistry.reader`: đọc image trong Artifact Registry. Nếu image
  nằm ở project khác, Cloud Run Service Agent cũng phải được cấp quyền đọc trên
  repository đó.

Python SDK phù hợp khi backend, internal platform, MLOps pipeline hoặc CI/CD cần
tạo/cập nhật Job, kích hoạt execution và theo dõi kết quả hoàn toàn bằng code.

### 6.4 REST API

Execute Job bằng Cloud Run Admin API:

```http
POST https://run.googleapis.com/v2/projects/PROJECT/locations/REGION/jobs/JOB:run
Authorization: Bearer ACCESS_TOKEN
```

REST API phù hợp cho tích hợp không sử dụng Google Cloud client library.

### 6.5 Cloud Scheduler

Cloud Scheduler gọi endpoint `jobs.run` bằng OAuth để tạo execution theo cron.

### 6.6 Workflows hoặc orchestration platform

Google Cloud Workflows có thể execute Job, chờ kết quả và điều phối nhiều bước. Đây là lựa chọn phù hợp nếu pipeline gồm nhiều Job/API với dependency và error handling.

## 7. Cách A: tự build image từ repository local

Khi sử dụng `--source .`, luồng thực tế là:

```mermaid
sequenceDiagram
    actor Dev as Developer
    participant CLI as gcloud
    participant GCS as Cloud Storage
    participant CB as Cloud Build
    participant AR as Artifact Registry
    participant CR as Cloud Run Job

    Dev->>CLI: jobs deploy --source .
    CLI->>CLI: Lọc file và tạo source archive
    CLI->>GCS: Upload source archive
    CB->>GCS: Đọc và giải nén source
    CB->>CB: docker build hoặc buildpacks
    CB->>AR: Push image
    CLI->>CR: Create/update Job với image digest
```

Nếu source có `Dockerfile`, Cloud Build dùng Dockerfile. Nếu không có Dockerfile và runtime được hỗ trợ, source deployment có thể dùng buildpacks.

Ví dụ:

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

### Ưu điểm

- Một lệnh từ source đến Cloud Run.
- Không cần Docker daemon local.
- Google quản lý source upload, build và registry integration.
- Phù hợp PoC và project nhỏ.

### Hạn chế

- Build và deploy gắn chặt trong một thao tác.
- Khó tái sử dụng cùng image qua nhiều environment nếu không quản lý digest/tag riêng.
- Cần Cloud Build service account và các IAM role liên quan.
- Source archive được upload lên Cloud Storage trước khi build.

## 8. Cách B: dùng image có sẵn và push lên Artifact Registry

Artifact Registry là container registry chính của Google Cloud. Đây là “hub” lưu image; Cloud Run không lưu image trực tiếp.

```mermaid
sequenceDiagram
    actor Dev as Developer
    participant Docker as Local Docker
    participant AR as Artifact Registry
    participant CR as Cloud Run Job

    Dev->>Docker: docker load/build
    Dev->>Docker: docker tag IMAGE_URL
    Docker->>AR: docker push
    Dev->>CR: deploy --image IMAGE_URL
    CR->>AR: Pull image theo digest
    Dev->>CR: execute Job
```

Ví dụ PoC:

```bash
docker tag semi_models:latest \
  asia-southeast1-docker.pkg.dev/de-lab-505802/training-images/semi-models:latest

docker push \
  asia-southeast1-docker.pkg.dev/de-lab-505802/training-images/semi-models:latest

gcloud run jobs deploy semi-models-training \
  --project de-lab-505802 \
  --region asia-southeast1 \
  --image asia-southeast1-docker.pkg.dev/de-lab-505802/training-images/semi-models:latest \
  --cpu 2 \
  --memory 8Gi \
  --task-timeout 60m
```

### Ưu điểm

- Build và deploy được tách rời.
- Có thể scan/sign/promote image qua môi trường.
- Cùng một digest có thể triển khai dev/staging/prod.
- Deploy nhanh hơn vì không build lại.
- Phù hợp CI/CD và image do team khác cung cấp.

### Hạn chế

- Cần quản lý registry, tag và lifecycle policy.
- Cần Docker/BuildKit hoặc build system khác.
- Image lớn làm tăng thời gian push, pull và cold start.

### Khuyến nghị versioning

Không nên chỉ dùng `latest` trong production. Nên dùng tag bất biến hoặc digest:

```text
semi-models:2026.08.18
semi-models:git-<commit-sha>
semi-models@sha256:<digest>
```

Cloud Run revision resolve tag sang digest tại thời điểm deploy, nhưng sử dụng digest trực tiếp giúp audit và rollback rõ ràng hơn.

## 9. Volume và lưu model sau training

Filesystem mặc định của container Cloud Run là tạm thời. Khi task kết thúc, không được coi các file trong container là persistent storage.

Volume phải được mount **trước khi execution bắt đầu**. Không thể mount sau khi task đã kết thúc để lấy lại file của execution cũ.

### 9.1 Cloud Storage volume mount

Cloud Run hỗ trợ mount bucket qua Cloud Storage FUSE. Container thao tác với bucket như một directory.

```mermaid
flowchart LR
    A[Cloud Run Job container] --> B["/app/mlruns"]
    B --> C[Cloud Storage FUSE]
    C --> D[(Cloud Storage bucket)]
    D --> E[Model, metrics, artifacts tồn tại sau execution]
```

Ví dụ:

```bash
gcloud storage buckets create \
  gs://de-lab-505802-semi-models-artifacts \
  --project de-lab-505802 \
  --location asia-southeast1 \
  --uniform-bucket-level-access

gcloud storage buckets add-iam-policy-binding \
  gs://de-lab-505802-semi-models-artifacts \
  --member="serviceAccount:37370061570-compute@developer.gserviceaccount.com" \
  --role="roles/storage.objectUser"

gcloud run jobs update semi-models-training \
  --project de-lab-505802 \
  --region asia-southeast1 \
  --add-volume \
    mount-path=/app/mlruns,type=cloud-storage,bucket=de-lab-505802-semi-models-artifacts
```

Ưu điểm:

- Không cần cài `gcsfuse` trong image.
- File được lưu thành Cloud Storage object.
- Dễ quản lý lifecycle, retention và IAM.

Giới hạn:

- Không hoàn toàn POSIX compliant.
- Không có concurrency control cho nhiều writer cùng ghi một file.
- Rename/list metadata-heavy có thể chậm.
- Mỗi streaming write cần thêm memory.
- Mount phải hoàn thành trong startup mount timeout của Cloud Run.

### 9.2 Upload trực tiếp bằng SDK

Application có thể upload model sau training bằng `google-cloud-storage` hoặc MLflow artifact store `gs://...`.

```mermaid
flowchart LR
    A[Training] --> B[Local temporary model]
    B --> C[Cloud Storage SDK hoặc MLflow artifact client]
    C --> D[(Cloud Storage)]
    D --> E[Exit 0]
```

Đây thường là lựa chọn tốt hơn mount nếu application kiểm soát được code, vì:

- Rõ thời điểm upload thành công/thất bại.
- Dễ retry và checksum.
- Tránh phụ thuộc filesystem semantics của FUSE.
- Có thể tổ chức object theo execution ID/model version.

### 9.3 NFS/Filestore

Cloud Run Job có thể mount NFS, bao gồm Google Cloud Filestore. Phù hợp khi workload thực sự cần filesystem interface hoặc chia sẻ file với hệ thống khác.

Trade-off:

- Cần VPC/networking.
- Chi phí và vận hành cao hơn Cloud Storage.
- Cloud Run mount NFS theo chế độ không locking.

### 9.4 In-memory hoặc ephemeral volume

Phù hợp làm scratch/cache trong execution, không phù hợp lưu model lâu dài vì dữ liệu mất khi instance kết thúc.

### Khuyến nghị cho MLflow

Không nên dùng Cloud Storage FUSE làm backend database cho MLflow/SQLite do filesystem không hoàn toàn POSIX và không có locking phù hợp.

Kiến trúc nên là:

```text
MLflow tracking metadata → Cloud SQL/PostgreSQL hoặc tracking server
MLflow artifacts         → Cloud Storage bucket
```

Trong PoC một task, mount `/app/mlruns` có thể dùng để kiểm tra artifact file, nhưng không nên là thiết kế production cho concurrent training.

## 10. Schedule Cloud Run Job

Cloud Run Job không có cron engine bên trong. Cloud Scheduler quản lý cron và gọi Cloud Run Jobs API bằng OAuth.

```mermaid
sequenceDiagram
    participant Scheduler as Cloud Scheduler
    participant IAM as OAuth / Service Account
    participant API as Cloud Run Jobs API
    participant Job as Cloud Run Job
    participant Logs as Cloud Logging

    Scheduler->>IAM: Lấy OAuth token
    Scheduler->>API: POST jobs/JOB:run
    API->>Job: Tạo execution
    Job->>Job: Chạy task/container
    Job->>Logs: Gửi trạng thái và log
```

Ví dụ chạy lúc 02:00 hàng ngày theo giờ Việt Nam:

```bash
gcloud services enable cloudscheduler.googleapis.com \
  --project de-lab-505802

gcloud scheduler jobs create http semi-models-training-daily \
  --project de-lab-505802 \
  --location asia-southeast1 \
  --schedule "0 2 * * *" \
  --time-zone "Asia/Ho_Chi_Minh" \
  --uri "https://run.googleapis.com/v2/projects/de-lab-505802/locations/asia-southeast1/jobs/semi-models-training:run" \
  --http-method POST \
  --oauth-service-account-email SCHEDULER_SERVICE_ACCOUNT
```

Scheduler service account cần `roles/run.invoker` trên Job.

### Các lưu ý scheduling

- Cron trigger không đảm bảo business-level idempotency; application nên xử lý duplicate execution nếu cần.
- Cần đặt timezone rõ ràng.
- Cần alert khi Scheduler trigger lỗi hoặc Job execution thất bại.
- Nếu execution trước chưa xong mà lịch mới tới, có thể xuất hiện nhiều execution đồng thời; cần kiểm soát trong application hoặc orchestration layer.
- Với pipeline nhiều bước, nên dùng Scheduler → Workflows → Cloud Run Jobs.

## 11. IAM và service accounts

Nên tách ba identity:

```mermaid
flowchart TD
    A[Build service account] -->|Đọc source, build, push image| B[Artifact Registry]
    C[Deployer/submitter service account] -->|Create/update/run Job| D[Cloud Run Admin API]
    E[Runtime service account] -->|Đọc data, ghi model| F[Cloud Storage và downstream systems]
```

### Build service account

PoC đang dùng:

```text
37370061570-compute@developer.gserviceaccount.com
```

Role liên quan source deployment:

```text
roles/run.builder
```

### Deployer/submitter service account

PoC đang dùng:

```text
cloud-run-job-submitter@de-lab-505802.iam.gserviceaccount.com
```

Các role theo nhu cầu:

| Nhu cầu                  | Role                                              |
| ------------------------- | ------------------------------------------------- |
| Execute Job               | `roles/run.invoker`                             |
| Poll operation/read state | `roles/run.viewer`                              |
| Create/update Job         | `roles/run.developer`                           |
| Đọc image khi deploy    | `roles/artifactregistry.reader`                 |
| Gắn runtime identity     | `roles/iam.serviceAccountUser` trên runtime SA |

### Runtime service account

Runtime identity chỉ cần quyền ứng dụng thực sự sử dụng, ví dụ:

- `roles/storage.objectViewer` để đọc training data.
- `roles/storage.objectUser` trên artifacts bucket để đọc/ghi model.
- Secret Manager accessor nếu cần secret.

Không dùng service-account JSON key nếu có thể dùng ADC, impersonation hoặc Workload Identity Federation.

## 12. Logging, monitoring và kiểm tra execution

Liệt kê execution:

```bash
gcloud run jobs executions list \
  --job semi-models-training \
  --project de-lab-505802 \
  --region asia-southeast1
```

Đọc log:

```bash
gcloud logging read \
  'resource.type="cloud_run_job" AND resource.labels.job_name="semi-models-training"' \
  --project de-lab-505802 \
  --freshness 1d \
  --order desc \
  --limit 100
```

Nên tạo alert cho:

- Execution failed.
- Task retry vượt ngưỡng.
- Duration vượt baseline.
- Không tạo model/artifact như kỳ vọng.
- Scheduler không trigger.
- Chi phí hoặc số execution tăng bất thường.

Trạng thái `SUCCEEDED` chỉ chứng minh process exit `0`. Pipeline vẫn cần business validation, ví dụ kiểm tra metrics threshold và xác nhận model đã upload thành công.

## 13. Kết quả PoC trên DE-Lab

### Iris training

- Job: `iris-training`.
- Deploy từ source và Dockerfile.
- SDK execute thành công.
- Accuracy: `0.933`.

### Semi-model training

- Image: `semi_models:latest`.
- Image size local: khoảng `3.85 GB`.
- Image architecture: `linux/amd64`.
- Artifact Registry:

```text
asia-southeast1-docker.pkg.dev/de-lab-505802/training-images/semi-models:latest
```

- Job: `semi-models-training`.
- Execution: `semi-models-training-4gz67`.
- Status: `EXECUTION_SUCCEEDED`.
- Task: `1/1 succeeded`.
- ROC-AUC: `0.4700`.
- PR-AUC: `0.5479`.
- Pipeline log: `Pipeline run completed successfully`.

Artifacts bucket đã được tạo:

```text
gs://de-lab-505802-semi-models-artifacts
```

Runtime service account đã có `roles/storage.objectUser`. Cấu hình volume mount cần được áp dụng trước execution tiếp theo để lưu `/app/mlruns` ra bucket.

## 14. Rủi ro và khuyến nghị

### 14.1 Image quá lớn

Image semi-model hiện khoảng 3.85 GB. Điều này làm:

- Push/pull chậm.
- Cold start dài hơn.
- Tăng storage và network overhead.
- Tăng thời gian phục hồi hoặc scale task.

Khuyến nghị:

- Dùng multi-stage build.
- Loại bỏ notebook/cache/package build tools khỏi runtime image.
- Dùng `python:slim` nếu phù hợp.
- Không đóng model input hoặc dataset lớn vào image nếu có thể tải từ Cloud Storage.
- Kiểm tra layer bằng `docker history` hoặc công cụ image analysis.

### 14.2 `latest` tag

`latest` không thể hiện chính xác version. Nên dùng immutable tag/digest và ghi lại image digest trong execution metadata.

### 14.3 Artifact persistence

Job thành công nhưng model có thể mất nếu chỉ ghi filesystem local. Cần xem upload artifact là một bước bắt buộc trước khi process exit `0`.

### 14.4 Metrics thấp

Semi-model PoC trả ROC-AUC `0.4700`, thấp hơn random baseline gần `0.5`. Đây là vấn đề model/data, không phải vấn đề Cloud Run. Nên thiết lập metric gate để execution có thể kết thúc thất bại hoặc không promote model nếu metric dưới threshold.

### 14.5 MLflow local backend

MLflow local store bên trong container không phù hợp production. Nên tách tracking server/backend database và artifact store.

### 14.6 IAM

Không dùng Owner cho automation. Dùng service account riêng và role theo đúng chức năng build, deploy, execute và runtime.

## 15. Kiến trúc khuyến nghị cho production

```mermaid
flowchart TD
    A[Git repository] --> B[CI pipeline]
    B --> C[Build, test, scan image]
    C --> D[(Artifact Registry với immutable tag/digest)]
    D --> E[Deploy Cloud Run Job]

    F[Cloud Scheduler] --> G[Workflows hoặc Jobs API]
    G --> H[Cloud Run Job execution]

    I[(Cloud Storage training data)] --> H
    H --> J[(Cloud Storage model artifacts)]
    H --> K[(MLflow tracking server / Cloud SQL)]
    H --> L[Cloud Logging và Monitoring]

    L --> M[Alerts]
    J --> N[Model validation/promotion]
```

Quy trình đề xuất:

1. Commit source vào Git.
2. CI chạy test và build image.
3. Scan image và push bằng immutable tag/digest.
4. Deploy Job bằng IaC hoặc SDK có review.
5. Scheduler/Workflow tạo execution.
6. Runtime đọc data từ Cloud Storage.
7. Training ghi metrics và model ra external storage.
8. Validation gate quyết định promote hoặc reject model.
9. Monitoring theo dõi trạng thái kỹ thuật và chất lượng model.

## 16. Decision matrix

| Yêu cầu                     | Phương án đề xuất                              |
| ----------------------------- | ---------------------------------------------------- |
| PoC nhanh từ source          | `gcloud run jobs deploy --source .`                |
| Image có sẵn từ team khác | Push Artifact Registry rồi deploy`--image`        |
| CI/CD production              | Build riêng, immutable digest, deploy bằng IaC/SDK |
| Chạy thủ công              | `gcloud run jobs execute`                          |
| Backend submit training       | Python SDK`JobsClient.run_job`                     |
| Chạy định kỳ              | Cloud Scheduler → Jobs API                          |
| Pipeline nhiều bước        | Cloud Scheduler → Workflows → Jobs                 |
| Lưu model đơn giản        | Cloud Storage SDK                                    |
| Cần filesystem-like mount    | Cloud Storage FUSE volume                            |
| Cần shared filesystem        | Filestore/NFS, đánh giá networking và cost       |
| MLflow production             | External tracking server + DB + GCS artifact store   |

## 17. Tài liệu chính thức

- [What is Cloud Run](https://cloud.google.com/run/docs/overview/what-is-cloud-run)
- [Cloud Run resource model](https://cloud.google.com/run/docs/resource-model)
- [Create Cloud Run jobs](https://cloud.google.com/run/docs/create-jobs)
- [Execute Cloud Run jobs](https://cloud.google.com/run/docs/execute/jobs)
- [Deploy Cloud Run Jobs with gcloud](https://cloud.google.com/sdk/gcloud/reference/run/jobs/deploy)
- [Cloud Run Python client library](https://cloud.google.com/python/docs/reference/run/latest)
- [Cloud Storage volume mounts for Jobs](https://cloud.google.com/run/docs/configuring/jobs/cloud-storage-volume-mounts)
- [NFS volume mounts for Jobs](https://cloud.google.com/run/docs/configuring/jobs/nfs-volume-mounts)
- [Execute Jobs on a schedule](https://cloud.google.com/run/docs/execute/jobs-on-schedule)
- [Cloud Run IAM roles](https://cloud.google.com/run/docs/reference/iam/roles)
- [Artifact Registry documentation](https://cloud.google.com/artifact-registry/docs)
