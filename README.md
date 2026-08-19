# Google Cloud Run Job

Repository minh họa cách đóng gói một tác vụ machine learning bằng Docker và
chạy tác vụ đó dưới dạng Google Cloud Run Job. Workload sử dụng bộ dữ liệu Iris,
pipeline `StandardScaler + LogisticRegression` và lưu model cùng metrics sau khi
training.

## Luồng tổng quan

```text
Python source
    → Docker container image
    → Artifact Registry
    → Cloud Run Job
    → Model và metrics
```

Cloud Run không chạy source code trực tiếp. Source được build thành container
image trước khi Cloud Run tạo Job và execution.

## Cấu trúc repository

```text
.
├── src/iris_training/       # Mã training chạy trong container
├── scripts/                 # Deploy và execute Job bằng Python SDK
├── tests/                   # Kiểm thử
├── docs/                    # Báo cáo và hướng dẫn chi tiết
├── artifacts/               # Kết quả sinh ra khi chạy local, không commit
├── Dockerfile
├── requirements.txt
└── pyproject.toml
```

## Chạy local

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python src/iris_training/train.py
```

Kết quả được ghi vào thư mục `artifacts/`.

Chạy kiểm thử:

```bash
pytest
```

## Deploy nhanh

Deploy Cloud Run Job trực tiếp từ source:

```bash
gcloud run jobs deploy JOB_NAME \
  --project PROJECT_ID \
  --region REGION \
  --source .
```

Nếu image đã có trong Artifact Registry, có thể deploy và execute bằng Python
SDK. `--execute-now` chỉ gửi yêu cầu tạo execution rồi trả về; Cloud Run tiếp
tục chạy Job độc lập:

```bash
python scripts/deploy_image_job.py \
  --project PROJECT_ID \
  --region REGION \
  --job JOB_NAME \
  --image IMAGE_URL \
  --execute-now
```

Các lệnh trên yêu cầu Google Cloud CLI, Application Default Credentials và IAM
phù hợp. Chi tiết cấu hình được trình bày trong thư mục `docs/`.

## Tài liệu

- [Báo cáo tổng quan dành cho Tech Lead](docs/tech-lead-cloud-run-report.md)
- [Vòng đời source, image, Job và execution](docs/cloud-run-job-workflow.md)
- [Tổng quan các loại workload Cloud Run](docs/cloud-run-overview.md)
- [Hướng dẫn build và deploy từ source bằng CLI](docs/cloud-run-job-cli-source-build.md)
- [Runbook CLI từng bước](docs/iris-traning-demo-cli-step-by-step.md)

## Lưu ý

- Không commit credential, service-account key, file `.env` hoặc artifact local.
- Dùng service account với quyền tối thiểu khi chạy trong CI/CD.
- Source thay đổi thì cần build/deploy lại image trước khi tạo execution mới.
