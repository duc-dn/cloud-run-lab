# Cloud Run Job `iris-traning-demo`: build image từ source local bằng CLI

Tài liệu này hướng dẫn toàn bộ quy trình bằng `gcloud` CLI cho project hiện tại:

- Project ID: `de-lab-505802`
- Region: `asia-southeast1`
- Job mới: `iris-traning-demo`
- Job có sẵn, không thay đổi: `iris-training`
- Runtime service account: `37370061570-compute@developer.gserviceaccount.com`
- Source workload: `iris-traning-demo`
- Bucket lưu model: `de-lab-505802-iris-traning-demo-artifacts`

Mỗi khối lệnh bên dưới có thể chạy độc lập theo đúng thứ tự. Chạy các lệnh từ thư mục gốc của project, nơi có `Dockerfile`, `src/iris_training/train.py` và `requirements.txt`.

> Cloud Run không tự build image bên trong lúc Job chạy. Khi nhận `--source .`, Cloud Run điều phối Cloud Build để build image, Cloud Build push image vào Artifact Registry, sau đó Cloud Run Job mới sử dụng image đó.

## 1. Luồng xử lý

```mermaid
flowchart LR
    A[Source local] --> B[Upload source]
    B --> C[Cloud Build]
    C --> D[Artifact Registry]
    D --> E[Cloud Run Job]
    E --> F[Job execution]
    F --> G[Cloud Storage artifacts]
    F --> H[Cloud Logging]
```

Lệnh chính của quy trình là:

```bash
gcloud run jobs deploy iris-traning-demo --source .
```

Lệnh này gộp ba thao tác: upload source của project Iris Training, build/push image và tạo hoặc cập nhật Job. Nó **không chạy training** nếu không có `--execute-now`.

Phân biệt hai loại dữ liệu trên Cloud Storage:

- **Source staging**: source của `iris-traning-demo` được `gcloud` đóng gói và upload tạm thời để Cloud Build sử dụng. Tên bucket/object staging do Google Cloud quản lý và có thể không mang đúng tên `iris-traning-demo`.
- **Training artifacts**: model và metrics sau khi train được lưu lâu dài trong bucket `de-lab-505802-iris-traning-demo-artifacts`.

## 2. Kiểm tra source trước khi upload

Di chuyển vào project:

```bash
cd /Users/ducdn/Desktop/VNPT/google-cloud-lab
```

Kiểm tra các file bắt buộc:

```bash
ls -l Dockerfile src/iris_training/train.py requirements.txt
```

Kiểm tra Dockerfile:

```bash
sed -n '1,160p' Dockerfile
```

Xem danh sách file mà `gcloud` sẽ upload:

```bash
gcloud meta list-files-for-upload
```

Không nên upload `venv/`, `.venv/`, file image `.tar`, model local hoặc dữ liệu lớn. Project này đã có `.gcloudignore` và `.dockerignore` để loại các file đó trước khi deploy.

Ví dụ `.gcloudignore` phù hợp:

```text
.git/
.venv/
venv/
__pycache__/
*.pyc
*.tar
artifacts/
docs/
```

## 3. Đăng nhập và chọn project

Kiểm tra Google Cloud CLI:

```bash
gcloud version
```

Đăng nhập tài khoản người dùng:

```bash
gcloud auth login data.engineer.vnptai@gmail.com
```

Chọn tài khoản vừa đăng nhập:

```bash
gcloud config set account data.engineer.vnptai@gmail.com
```

Chọn project:

```bash
gcloud config set project de-lab-505802
```

Chọn region mặc định cho Cloud Run:

```bash
gcloud config set run/region asia-southeast1
```

Kiểm tra cấu hình:

```bash
gcloud config list
```

Kiểm tra project tồn tại và đang hoạt động:

```bash
gcloud projects describe de-lab-505802
```

## 4. Bật API — chỉ làm một lần

Bật Cloud Run API:

```bash
gcloud services enable run.googleapis.com --project de-lab-505802
```

Bật Cloud Build API:

```bash
gcloud services enable cloudbuild.googleapis.com --project de-lab-505802
```

Bật Artifact Registry API:

```bash
gcloud services enable artifactregistry.googleapis.com --project de-lab-505802
```

Bật Cloud Logging API:

```bash
gcloud services enable logging.googleapis.com --project de-lab-505802
```

Bật Cloud Storage API nếu muốn lưu model ra bucket:

```bash
gcloud services enable storage.googleapis.com --project de-lab-505802
```

Kiểm tra các API đã bật:

```bash
gcloud services list --enabled --project de-lab-505802
```

## 5. IAM cho source deployment — quản trị viên làm một lần

Tài khoản deploy cần quyền triển khai trực tiếp từ source:

```bash
gcloud projects add-iam-policy-binding de-lab-505802 \
  --member="user:data.engineer.vnptai@gmail.com" \
  --role="roles/run.sourceDeveloper"
```

Tài khoản deploy cần sử dụng các API của project:

```bash
gcloud projects add-iam-policy-binding de-lab-505802 \
  --member="user:data.engineer.vnptai@gmail.com" \
  --role="roles/serviceusage.serviceUsageConsumer"
```

Cho phép tài khoản deploy gán runtime service account cho Job:

```bash
gcloud iam service-accounts add-iam-policy-binding \
  37370061570-compute@developer.gserviceaccount.com \
  --project de-lab-505802 \
  --member="user:data.engineer.vnptai@gmail.com" \
  --role="roles/iam.serviceAccountUser"
```

Cho phép build service account thực hiện source build:

```bash
gcloud projects add-iam-policy-binding de-lab-505802 \
  --member="serviceAccount:37370061570-compute@developer.gserviceaccount.com" \
  --role="roles/run.builder"
```

> Các lệnh IAM cần tài khoản có quyền quản trị IAM. Không cần chạy lại trong mỗi lần build.

## 6. Tạo bucket lưu kết quả — chỉ làm một lần

Kiểm tra bucket đã tồn tại chưa:

```bash
gcloud storage buckets describe gs://de-lab-505802-iris-traning-demo-artifacts
```

Nếu nhận `404`, tạo bucket:

```bash
gcloud storage buckets create \
  gs://de-lab-505802-iris-traning-demo-artifacts \
  --project de-lab-505802 \
  --location asia-southeast1 \
  --uniform-bucket-level-access
```

Cho phép runtime service account ghi model vào bucket:

```bash
gcloud storage buckets add-iam-policy-binding \
  gs://de-lab-505802-iris-traning-demo-artifacts \
  --member="serviceAccount:37370061570-compute@developer.gserviceaccount.com" \
  --role="roles/storage.objectUser"
```

## 7. Build image từ source và deploy Job

Liệt kê các Job hiện tại và xác nhận `iris-training` đang tồn tại:

```bash
gcloud run jobs list \
  --project de-lab-505802 \
  --region asia-southeast1
```

Kiểm tra Job demo chưa tồn tại:

```bash
gcloud run jobs describe iris-traning-demo \
  --project de-lab-505802 \
  --region asia-southeast1
```

Trong lần đầu, lệnh trên dự kiến trả về `NOT_FOUND`. Đây là trạng thái bình thường trước khi tạo Job demo.

Chạy tại thư mục chứa Dockerfile:

```bash
gcloud run jobs deploy iris-traning-demo \
  --project de-lab-505802 \
  --region asia-southeast1 \
  --source . \
  --service-account 37370061570-compute@developer.gserviceaccount.com \
  --tasks 1 \
  --max-retries 0 \
  --task-timeout 10m \
  --cpu 1 \
  --memory 1Gi
```

Trong lần chạy đầu tiên, CLI có thể hỏi xác nhận tạo Artifact Registry repository dành cho source deployment. Nhập `y` để tiếp tục.

Quá trình bên trong diễn ra theo thứ tự:

1. `gcloud` xác định file cần upload.
2. Source được đóng gói và upload lên Cloud Storage staging bucket.
3. Cloud Build phát hiện `Dockerfile` và build container image.
4. Image được push vào Artifact Registry.
5. Cloud Run tạo Job mới `iris-traning-demo` để trỏ tới image vừa build. Job `iris-training` có sẵn không bị thay đổi.
6. Training chưa chạy vì lệnh không có `--execute-now`.

Kiểm tra build gần nhất:

```bash
gcloud builds list \
  --project de-lab-505802 \
  --limit 5 \
  --sort-by=~createTime
```

Xem chi tiết một build bằng cách thay `BUILD_ID`:

```bash
gcloud builds describe BUILD_ID --project de-lab-505802
```

Đọc log của build:

```bash
gcloud builds log BUILD_ID --project de-lab-505802
```

## 8. Kiểm tra image do source deployment tạo ra

Liệt kê repository trong region:

```bash
gcloud artifacts repositories list \
  --project de-lab-505802 \
  --location asia-southeast1
```

Source deployment thường sử dụng repository tên `cloud-run-source-deploy`. Liệt kê image và tag:

```bash
gcloud artifacts docker images list \
  asia-southeast1-docker.pkg.dev/de-lab-505802/cloud-run-source-deploy \
  --include-tags
```

Kiểm tra image mà Job đang tham chiếu:

```bash
gcloud run jobs describe iris-traning-demo \
  --project de-lab-505802 \
  --region asia-southeast1 \
  --format="value(spec.template.spec.template.spec.containers[0].image)"
```

## 9. Mount Cloud Storage vào thư mục output

`src/iris_training/train.py` ghi kết quả vào `/app/artifacts`. Nếu không mount hoặc upload ra storage bên ngoài, file sẽ mất khi execution kết thúc.

Mount bucket vào đúng thư mục output:

```bash
gcloud run jobs update iris-traning-demo \
  --project de-lab-505802 \
  --region asia-southeast1 \
  --add-volume='mount-path=/app/artifacts,type=cloud-storage,bucket=de-lab-505802-iris-traning-demo-artifacts,readonly=false,mount-options=uid=1000;gid=1000'
```

`uid=1000;gid=1000` khớp với user `trainer` được tạo trong Dockerfile hiện tại, giúp process không chạy bằng root vẫn ghi được file.

Kiểm tra cấu hình Job sau khi mount:

```bash
gcloud run jobs describe iris-traning-demo \
  --project de-lab-505802 \
  --region asia-southeast1
```

## 10. Chạy training

Thực thi Job và chờ đến khi hoàn thành:

```bash
gcloud run jobs execute iris-traning-demo \
  --project de-lab-505802 \
  --region asia-southeast1 \
  --wait
```

Kết quả thành công phải cho biết execution đã hoàn thành và task thành công.

Liệt kê các execution gần nhất:

```bash
gcloud run jobs executions list \
  --job iris-traning-demo \
  --project de-lab-505802 \
  --region asia-southeast1
```

Xem execution gần nhất:

```bash
gcloud run jobs describe iris-traning-demo \
  --project de-lab-505802 \
  --region asia-southeast1 \
  --format="value(status.latestCreatedExecution.name)"
```

## 11. Xem log training

Đọc 100 dòng log gần nhất:

```bash
gcloud run jobs logs read iris-traning-demo \
  --project de-lab-505802 \
  --region asia-southeast1 \
  --limit 100
```

Chỉ xem lỗi:

```bash
gcloud run jobs logs read iris-traning-demo \
  --project de-lab-505802 \
  --region asia-southeast1 \
  --log-filter="severity>=ERROR" \
  --limit 100
```

## 12. Kiểm tra và tải model từ Cloud Storage

Liệt kê artifact:

```bash
gcloud storage ls gs://de-lab-505802-iris-traning-demo-artifacts/
```

Xem metrics trực tiếp:

```bash
gcloud storage cat gs://de-lab-505802-iris-traning-demo-artifacts/metrics.json
```

Tạo thư mục đích trên máy local:

```bash
mkdir -p downloaded-artifacts
```

Tải model về máy:

```bash
gcloud storage cp \
  gs://de-lab-505802-iris-traning-demo-artifacts/iris_model.joblib \
  downloaded-artifacts/iris_model.joblib
```

Tải metrics về máy:

```bash
gcloud storage cp \
  gs://de-lab-505802-iris-traning-demo-artifacts/metrics.json \
  downloaded-artifacts/metrics.json
```

## 13. Khi thay đổi code

Sau khi sửa `src/iris_training/train.py`, `requirements.txt` hoặc `Dockerfile`, build và deploy phiên bản mới bằng đúng lệnh source deployment:

```bash
gcloud run jobs deploy iris-traning-demo \
  --project de-lab-505802 \
  --region asia-southeast1 \
  --source . \
  --service-account 37370061570-compute@developer.gserviceaccount.com \
  --tasks 1 \
  --max-retries 0 \
  --task-timeout 10m \
  --cpu 1 \
  --memory 1Gi
```

Sau đó chạy lại training mà không cần cấu hình lại Job:

```bash
gcloud run jobs execute iris-traning-demo \
  --project de-lab-505802 \
  --region asia-southeast1 \
  --wait
```

Cloud Run lưu cấu hình volume hiện có khi cập nhật những trường khác. Tuy vậy, nên dùng `gcloud run jobs describe iris-traning-demo` để xác nhận mount vẫn tồn tại sau những thay đổi lớn.

## 14. Lệnh rút gọn: build, deploy và chạy ngay

Chỉ dùng cách này khi Job đã có cấu hình storage đúng hoặc không cần giữ model:

```bash
gcloud run jobs deploy iris-traning-demo \
  --project de-lab-505802 \
  --region asia-southeast1 \
  --source . \
  --service-account 37370061570-compute@developer.gserviceaccount.com \
  --tasks 1 \
  --max-retries 0 \
  --task-timeout 10m \
  --cpu 1 \
  --memory 1Gi \
  --execute-now \
  --wait
```

## 15. Phương án tách riêng build và deploy

Khi cần kiểm soát rõ tên repository, image và tag, không dùng source deployment gộp. Tạo repository riêng:

```bash
gcloud artifacts repositories create training-images \
  --project de-lab-505802 \
  --location asia-southeast1 \
  --repository-format docker \
  --description="Training container images"
```

Build trên Cloud Build và push thẳng vào Artifact Registry:

```bash
gcloud builds submit \
  --project de-lab-505802 \
  --tag asia-southeast1-docker.pkg.dev/de-lab-505802/training-images/iris-traning-demo:v1 \
  .
```

Deploy image vừa build:

```bash
gcloud run jobs deploy iris-traning-demo \
  --project de-lab-505802 \
  --region asia-southeast1 \
  --image asia-southeast1-docker.pkg.dev/de-lab-505802/training-images/iris-traning-demo:v1 \
  --service-account 37370061570-compute@developer.gserviceaccount.com \
  --tasks 1 \
  --max-retries 0 \
  --task-timeout 10m \
  --cpu 1 \
  --memory 1Gi
```

Phương án tách riêng phù hợp với CI/CD và production vì có thể đặt tag theo commit hoặc phiên bản. Tránh phụ thuộc lâu dài vào tag `latest`; nên dùng tag bất biến hoặc image digest.

## 16. Lỗi thường gặp

### `run.jobs.create denied`

Tài khoản deploy chưa có `roles/run.sourceDeveloper` hoặc `roles/run.developer` phù hợp.

### `iam.serviceAccounts.actAs denied`

Tài khoản deploy chưa có `roles/iam.serviceAccountUser` trên runtime service account.

### Build service account thiếu quyền

Kiểm tra `roles/run.builder` đã được cấp cho `37370061570-compute@developer.gserviceaccount.com`.

### Build upload quá nhiều file

Chạy `gcloud meta list-files-for-upload`, sau đó bổ sung `venv/`, `.venv/`, `*.tar`, data và model local vào `.gcloudignore`.

### Training thành công nhưng không thấy model

Container filesystem là tạm thời. Kiểm tra bucket đã được mount tại `/app/artifacts` trước khi execution bắt đầu và runtime service account có `roles/storage.objectUser`.

### `gs://... not found: 404`

Bucket chưa tồn tại hoặc đang chọn sai project. Chạy lại bước kiểm tra/tạo bucket ở mục 6.

## 17. Tài liệu chính thức

- [Build source thành container](https://cloud.google.com/run/docs/building/containers)
- [Tạo Cloud Run Job](https://cloud.google.com/run/docs/create-jobs)
- [Thực thi Cloud Run Job](https://cloud.google.com/run/docs/execute/jobs)
- [IAM roles của Cloud Run](https://cloud.google.com/run/docs/reference/iam/roles)
- [Mount Cloud Storage cho Job](https://cloud.google.com/run/docs/configuring/jobs/cloud-storage-volume-mounts)
- [Quản lý image trong Artifact Registry](https://cloud.google.com/artifact-registry/docs/docker/manage-images)
