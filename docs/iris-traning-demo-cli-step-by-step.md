 

# Runbook CLI từng bước: `iris-traning-demo`

Tài liệu này tạo một Cloud Run Job mới tên `iris-traning-demo`. Job `iris-training` đang tồn tại không bị cập nhật hoặc thực thi.

Luồng này cố ý **không dùng** `gcloud run jobs deploy --source .`, vì `--source` còn gộp cả deploy Cloud Run Job. Trong runbook này, `gcloud builds submit .` tự đóng gói/upload/build image; còn tạo Job, mount volume và execute được tách thành các lệnh riêng để có thể quan sát từng tài nguyên.

## Tài nguyên sử dụng

| Thành phần                  | Giá trị                                                                             |
| ----------------------------- | ------------------------------------------------------------------------------------- |
| Project                       | `de-lab-505802`                                                                     |
| Project number                | `37370061570`                                                                       |
| Region                        | `asia-southeast1`                                                                   |
| Job mới                      | `iris-traning-demo`                                                                 |
| Source staging prefix         | `gs://de-lab-505802-data/iris-traning-demo/source/`                                 |
| Artifact Registry repository  | `training-images`                                                                   |
| Container image               | `asia-southeast1-docker.pkg.dev/de-lab-505802/training-images/iris-traning-demo:v1` |
| Model bucket                  | `gs://de-lab-505802-iris-traning-demo-artifacts`                                    |
| Runtime/build service account | `37370061570-compute@developer.gserviceaccount.com`                                 |

## Flow

```mermaid
flowchart LR
    A[Source local] --> B[gcloud tự đóng gói]
    B --> C[Cloud Storage staging]
    C --> D[Cloud Build]
    D --> E[Artifact Registry]
    E --> F[Cloud Run Job]
    F --> G[Job execution]
    G --> H[Cloud Storage artifacts]
    G --> I[Cloud Logging]
```

## Bước 1 — Vào thư mục project

```bash
cd /Users/ducdn/Desktop/VNPT/google-cloud-lab
```

## Bước 2 — Kiểm tra các file source

```bash
ls -l Dockerfile src/iris_training/train.py requirements.txt
```

Kỳ vọng: cả ba file đều tồn tại.

## Bước 3 — Đăng nhập Google Cloud

```bash
gcloud auth login data.engineer.vnptai@gmail.com
```

## Bước 4 — Chọn tài khoản

```bash
gcloud config set account data.engineer.vnptai@gmail.com
```

## Bước 5 — Chọn project

```bash
gcloud config set project de-lab-505802
```

## Bước 6 — Chọn region Cloud Run

```bash
gcloud config set run/region asia-southeast1
```

## Bước 7 — Kiểm tra cấu hình CLI

```bash
gcloud config list
```

Kỳ vọng:

```text
account = data.engineer.vnptai@gmail.com
project = de-lab-505802
region = asia-southeast1
```

## Bước 8 — Bật Cloud Run API

Chỉ cần thực hiện một lần cho project.

```bash
gcloud services enable run.googleapis.com --project de-lab-505802
```

## Bước 9 — Bật Cloud Build API

```bash
gcloud services enable cloudbuild.googleapis.com --project de-lab-505802
```

## Bước 10 — Bật Artifact Registry API

```bash
gcloud services enable artifactregistry.googleapis.com --project de-lab-505802
```

## Bước 11 — Bật Cloud Storage API

```bash
gcloud services enable storage.googleapis.com --project de-lab-505802
```

## Bước 12 — Xác nhận Job cũ tồn tại

```bash
gcloud run jobs describe iris-training \
  --project de-lab-505802 \
  --region asia-southeast1
```

Bước này chỉ đọc cấu hình, không thay đổi Job cũ.

## Bước 13 — Xác nhận Job demo chưa tồn tại

```bash
gcloud run jobs describe iris-traning-demo \
  --project de-lab-505802 \
  --region asia-southeast1
```

Ở lần tạo đầu tiên, kết quả mong đợi là `NOT_FOUND`.

## Bước 14 — Kiểm tra source bucket

```bash
gcloud storage buckets describe gs://de-lab-505802-data
```

Bucket này đã có trong project và sẽ chứa source staging tại prefix `iris-traning-demo/source/`.

## Bước 15 — Xem trước các file gcloud sẽ đóng gói

```bash
gcloud meta list-files-for-upload
```

`gcloud` đọc `.gcloudignore` của project. Kỳ vọng danh sách chính gồm `Dockerfile`, `src/iris_training/train.py`, `requirements.txt` và các ignore file; không có `venv/`, model local hoặc image `.tar`.

## Bước 16 — Kiểm tra Artifact Registry repository

```bash
gcloud artifacts repositories describe training-images \
  --project de-lab-505802 \
  --location asia-southeast1
```

Nếu repository đã tồn tại, chuyển sang bước 18.

## Bước 17 — Tạo repository nếu chưa tồn tại

Chỉ chạy khi bước 16 trả về `NOT_FOUND`.

```bash
gcloud artifacts repositories create training-images \
  --project de-lab-505802 \
  --location asia-southeast1 \
  --repository-format docker \
  --description="Training container images"
```

## Bước 18 — Cấp quyền đọc source cho build service account

Chỉ cần cấu hình một lần.

```bash
gcloud storage buckets add-iam-policy-binding \
  gs://de-lab-505802-data \
  --member="serviceAccount:37370061570-compute@developer.gserviceaccount.com" \
  --role="roles/storage.objectViewer"
```

## Bước 19 — Cấp quyền push image cho build service account

```bash
gcloud artifacts repositories add-iam-policy-binding training-images \
  --project de-lab-505802 \
  --location asia-southeast1 \
  --member="serviceAccount:37370061570-compute@developer.gserviceaccount.com" \
  --role="roles/artifactregistry.writer"
```

## Bước 20 — Để gcloud tự đóng gói, upload và submit build

Chạy lệnh sau tại thư mục project:

```bash
gcloud builds submit . \
  --project de-lab-505802 \
  --region asia-southeast1 \
  --ignore-file .gcloudignore \
  --gcs-source-staging-dir gs://de-lab-505802-data/iris-traning-demo/source/ \
  --tag asia-southeast1-docker.pkg.dev/de-lab-505802/training-images/iris-traning-demo:v1
```

Một lệnh này thực hiện ba việc liên quan đến source:

1. `gcloud` đọc `.gcloudignore` và tự đóng gói source local thành archive staging.
2. `gcloud` upload archive vào prefix `gs://de-lab-505802-data/iris-traning-demo/source/`.
3. Cloud Build đọc archive, build Dockerfile và push image `iris-traning-demo:v1`.

Tên object archive được `gcloud` tự sinh và thường là archive nén dạng tar. Không thể vừa yêu cầu `gcloud` tự đóng gói vừa bắt buộc tên file chính xác là `source.zip`. Nếu bắt buộc file `.zip`, phải dùng `zip` và `gcloud storage cp` thủ công.

Cloud Run Job vẫn chưa được tạo ở bước này.

## Bước 21 — Kiểm tra archive staging do gcloud upload

```bash
gcloud storage ls -l \
  gs://de-lab-505802-data/iris-traning-demo/source/
```

## Bước 22 — Kiểm tra trạng thái Cloud Build

```bash
gcloud builds list \
  --project de-lab-505802 \
  --region asia-southeast1 \
  --limit 5 \
  --sort-by=~createTime
```

Kỳ vọng build gần nhất có trạng thái `SUCCESS`.

## Bước 23 — Xem log build khi cần

Thay `BUILD_ID` bằng ID ở bước 22.

```bash
gcloud builds log BUILD_ID \
  --project de-lab-505802 \
  --region asia-southeast1
```

## Bước 24 — Kiểm tra image trong Artifact Registry

```bash
gcloud artifacts docker images list \
  asia-southeast1-docker.pkg.dev/de-lab-505802/training-images/iris-traning-demo \
  --include-tags
```

Kỳ vọng thấy tag `v1` và một digest `sha256:...`.

## Bước 25 — Tạo Cloud Run Job từ image

```bash
gcloud run jobs create iris-traning-demo \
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

Lệnh `create` bảo đảm đây là thao tác tạo mới. Nếu Job đã tồn tại, lệnh sẽ báo lỗi thay vì âm thầm cập nhật.

Chưa chạy training ở bước này.

## Bước 26 — Kiểm tra Job vừa tạo

```bash
gcloud run jobs describe iris-traning-demo \
  --project de-lab-505802 \
  --region asia-southeast1
```

## Bước 27 — Kiểm tra bucket lưu model

```bash
gcloud storage buckets describe \
  gs://de-lab-505802-iris-traning-demo-artifacts
```

Nếu bucket tồn tại, chuyển sang bước 29.

## Bước 28 — Tạo bucket model nếu chưa tồn tại

Chỉ chạy khi bước 27 trả về `404` hoặc `NOT_FOUND`.

```bash
gcloud storage buckets create \
  gs://de-lab-505802-iris-traning-demo-artifacts \
  --project de-lab-505802 \
  --location asia-southeast1 \
  --uniform-bucket-level-access
```

## Bước 29 — Cấp quyền ghi model cho runtime service account

```bash
gcloud storage buckets add-iam-policy-binding \
  gs://de-lab-505802-iris-traning-demo-artifacts \
  --member="serviceAccount:37370061570-compute@developer.gserviceaccount.com" \
  --role="roles/storage.objectUser"
```

## Bước 30 — Mount bucket vào thư mục output của Job

`src/iris_training/train.py` ghi model vào `/app/artifacts`.

```bash
gcloud run jobs update iris-traning-demo \
  --project de-lab-505802 \
  --region asia-southeast1 \
  --add-volume='mount-path=/app/artifacts,type=cloud-storage,bucket=de-lab-505802-iris-traning-demo-artifacts,readonly=false,mount-options=uid=1000;gid=1000'
```

## Bước 31 — Kiểm tra cấu hình mount

```bash
gcloud run jobs describe iris-traning-demo \
  --project de-lab-505802 \
  --region asia-southeast1
```

Xác nhận cấu hình hiển thị bucket `de-lab-505802-iris-traning-demo-artifacts` và mount path `/app/artifacts`.

## Bước 32 — Chạy training

```bash
gcloud run jobs execute iris-traning-demo \
  --project de-lab-505802 \
  --region asia-southeast1 \
  --wait
```

Đây là bước đầu tiên container training thực sự chạy.

## Bước 33 — Liệt kê execution

```bash
gcloud run jobs executions list \
  --job iris-traning-demo \
  --project de-lab-505802 \
  --region asia-southeast1
```

Kỳ vọng execution mới nhất có trạng thái thành công.

## Bước 34 — Xem log training

```bash
gcloud run jobs logs read iris-traning-demo \
  --project de-lab-505802 \
  --region asia-southeast1 \
  --limit 100
```

Kỳ vọng log có:

```text
Model saved to /app/artifacts/iris_model.joblib
Test accuracy: 0.933
```

## Bước 35 — Kiểm tra model trên Cloud Storage

```bash
gcloud storage ls -l \
  gs://de-lab-505802-iris-traning-demo-artifacts/
```

Kỳ vọng có:

```text
iris_model.joblib
metrics.json
```

## Bước 36 — Xem metrics

```bash
gcloud storage cat \
  gs://de-lab-505802-iris-traning-demo-artifacts/metrics.json
```

## Bước 37 — Tải model về local

```bash
mkdir -p downloaded-artifacts
```

```bash
gcloud storage cp \
  gs://de-lab-505802-iris-traning-demo-artifacts/iris_model.joblib \
  downloaded-artifacts/iris_model.joblib
```

## Bước 38 — Chạy lại Job mà không build lại

```bash
gcloud run jobs execute iris-traning-demo \
  --project de-lab-505802 \
  --region asia-southeast1 \
  --wait
```

Lệnh này dùng lại image `v1` hiện tại.

## Khi sửa source và tạo image `v2`

Để `gcloud` tự đóng gói source hiện tại, upload archive staging và build image mới với tag `v2`:

```bash
gcloud builds submit . \
  --project de-lab-505802 \
  --region asia-southeast1 \
  --ignore-file .gcloudignore \
  --gcs-source-staging-dir gs://de-lab-505802-data/iris-traning-demo/source/ \
  --tag asia-southeast1-docker.pkg.dev/de-lab-505802/training-images/iris-traning-demo:v2
```

Cập nhật Job sang image `v2`:

```bash
gcloud run jobs update iris-traning-demo \
  --project de-lab-505802 \
  --region asia-southeast1 \
  --image asia-southeast1-docker.pkg.dev/de-lab-505802/training-images/iris-traning-demo:v2
```

Chạy phiên bản mới:

```bash
gcloud run jobs execute iris-traning-demo \
  --project de-lab-505802 \
  --region asia-southeast1 \
  --wait
```

## Tóm tắt ranh giới từng bước

| Bước                       | Lệnh chính                          | Kết quả                                                       |
| ---------------------------- | ------------------------------------- | --------------------------------------------------------------- |
| Kiểm tra source             | `gcloud meta list-files-for-upload` | Biết file nào sẽ được đóng gói                         |
| Đóng gói + upload + build | `gcloud builds submit .`            | Có archive staging trên GCS và image trong Artifact Registry |
| Create                       | `gcloud run jobs create`            | Có cấu hình Cloud Run Job                                    |
| Mount                        | `gcloud run jobs update`            | Job có persistent output path                                  |
| Execute                      | `gcloud run jobs execute`           | Training thực sự chạy                                        |
| Observe                      | `gcloud run jobs logs read`         | Có log và trạng thái                                        |
| Verify                       | `gcloud storage ls`                 | Có model và metrics lâu dài                                 |

## Tài liệu chính thức

- [Submit Cloud Build từ source local](https://cloud.google.com/sdk/gcloud/reference/builds/submit)
- [Build source thành container](https://cloud.google.com/run/docs/building/containers)
- [Tạo Cloud Run Job](https://cloud.google.com/run/docs/create-jobs)
- [Thực thi Cloud Run Job](https://cloud.google.com/run/docs/execute/jobs)
- [Mount Cloud Storage cho Job](https://cloud.google.com/run/docs/configuring/jobs/cloud-storage-volume-mounts)
