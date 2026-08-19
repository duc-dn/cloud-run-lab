# Cloud Run là gì?

Cloud Run là nền tảng application serverless được Google Cloud quản lý hoàn toàn. Cloud Run chạy code dưới dạng container trên hạ tầng của Google mà người dùng không phải tự tạo máy ảo, quản lý cluster Kubernetes, vá hệ điều hành hoặc tự cấu hình cơ chế scale cơ bản.

Cloud Run có thể chạy code bằng bất kỳ ngôn ngữ nào nếu code được đóng gói thành container image tương thích. Khi deploy trực tiếp từ source, Google Cloud dùng Cloud Build để tạo image và lưu image trong Artifact Registry trước khi Cloud Run chạy nó.

## 1. Cloud Run làm nhiệm vụ gì?

Cloud Run đứng giữa container application và hạ tầng compute:

```mermaid
flowchart LR
    A[Source code] --> B[Container image]
    B --> C[Cloud Run]
    C --> D[Provision compute]
    C --> E[Khởi động container]
    C --> F[Scaling]
    C --> G[HTTPS và TLS]
    C --> H[Revision và rollout]
    C --> I[Logs và metrics]
    C --> J[IAM và service identity]
```

Cloud Run chịu trách nhiệm:

- Tạo compute để chạy container.
- Khởi động và dừng container instance.
- Pull image từ container registry.
- Quản lý revision khi deploy phiên bản mới.
- Cung cấp HTTPS endpoint cho Service.
- Thực hiện autoscaling cho Service.
- Điều phối task và retry cho Job.
- Duy trì số instance được cấu hình cho Worker Pool.
- Tích hợp IAM, service account, Cloud Logging và Cloud Monitoring.
- Quản lý nền tảng, host, hệ điều hành và phần lớn hạ tầng bên dưới.

Người phát triển vẫn chịu trách nhiệm:

- Source code và logic nghiệp vụ.
- `Dockerfile` hoặc cấu hình build.
- Dependency và bảo mật bên trong image.
- CPU, memory, timeout, concurrency và số task phù hợp.
- IAM của runtime service account.
- Database, bucket và các dịch vụ downstream.
- Cách lưu dữ liệu lâu dài; filesystem container là tạm thời.

## 2. Ba loại tài nguyên Cloud Run

Cloud Run hỗ trợ ba loại tài nguyên chính:

1. **Service**: nhận request hoặc event.
2. **Job**: chạy công việc đến khi hoàn thành rồi thoát.
3. **Worker Pool**: chạy background worker liên tục, không cần HTTP endpoint.

### Bảng so sánh nhanh

| Tiêu chí | Service | Job | Worker Pool |
|---|---|---|---|
| Mục đích | Phục vụ request/event | Batch task chạy đến khi xong | Background processing liên tục |
| HTTPS endpoint | Có | Không | Không |
| Container cần listen port | Có | Không | Không |
| Vòng đời | Luôn sẵn sàng để nhận request | Bắt đầu, xử lý, kết thúc | Chạy liên tục |
| Điều kiện thành công | Request trả response | Process thoát với exit code `0` | Worker tiếp tục chạy và xử lý dữ liệu |
| Scaling | Tự động theo request hoặc metric hỗ trợ | Theo số task/parallelism của execution | Không autoscale mặc định; cấu hình thủ công hoặc tự xây autoscaler |
| Scale về 0 | Có thể | Không có instance khi không execute | Có thể đặt 0, nhưng worker sẽ không chạy |
| Chạy theo lịch | Có thể được Cloud Scheduler gọi | Có, phù hợp nhất | Không phải mô hình scheduling điển hình |
| Ví dụ | Web, API, webhook, inference | Training, migration, ETL batch | Kafka consumer, Pub/Sub pull, RabbitMQ consumer |

## 3. Cloud Run Service

### Service là gì?

Cloud Run Service chạy application cần nhận request HTTP/gRPC hoặc event. Mỗi Service có một HTTPS endpoint ổn định. Container phải listen trên port được Cloud Run truyền qua biến môi trường `PORT`.

```mermaid
flowchart LR
    A[Client hoặc Event] --> B[HTTPS endpoint]
    B --> C[Cloud Run Service]
    C --> D1[Container instance 1]
    C --> D2[Container instance 2]
    C --> D3[Container instance N]
```

### Đặc điểm

- Có URL dạng `*.run.app` và hỗ trợ custom domain.
- Google quản lý TLS.
- Hỗ trợ HTTP, HTTP/2, WebSockets và gRPC theo cấu hình nền tảng.
- Autoscale số instance theo lượng request và cấu hình scaling.
- Có thể scale về 0 khi không có traffic.
- Có thể cấu hình minimum instances để giảm cold start.
- Deploy phiên bản mới tạo revision mới.
- Có thể chia traffic giữa các revision để rollout hoặc rollback.

### Trường hợp sử dụng

- Website và backend web.
- REST, GraphQL hoặc gRPC API.
- Microservice nội bộ.
- Webhook receiver.
- Xử lý Pub/Sub push hoặc Eventarc event.
- Model inference cần endpoint online.

### Ví dụ deploy

```bash
gcloud run deploy iris-api \
  --project de-lab-505802 \
  --region asia-southeast1 \
  --source .
```

## 4. Cloud Run Job

### Job là gì?

Cloud Run Job dùng cho code thực hiện một công việc hữu hạn rồi kết thúc. Job không phục vụ HTTP request và không có public endpoint cho người dùng cuối.

Mỗi lần chạy Job tạo một **execution**. Mỗi execution có một hoặc nhiều **task**. Một task tương ứng với một container instance chạy công việc.

```mermaid
flowchart TD
    A[Cloud Run Job configuration] --> B[Execution]
    B --> C1[Task 0]
    B --> C2[Task 1]
    B --> C3[Task N]
    C1 --> D{Tất cả task thành công?}
    C2 --> D
    C3 --> D
    D -- Có --> E[Execution SUCCEEDED]
    D -- Không --> F[Retry theo cấu hình hoặc FAILED]
```

### Đặc điểm

- Không cần listen port.
- Process phải thoát khi công việc hoàn thành.
- Exit code `0` biểu thị task thành công.
- Exit code khác `0` biểu thị task thất bại.
- Hỗ trợ retry và task timeout.
- Hỗ trợ nhiều task chạy song song cho workload có thể chia nhỏ.
- Có thể execute thủ công, qua API/SDK, Workflow hoặc Cloud Scheduler.
- Chỉ phát sinh compute khi execution đang chạy.

### Trường hợp sử dụng

- Training hoặc batch inference model.
- ETL/ELT batch.
- Database migration.
- Tạo báo cáo định kỳ.
- Đồng bộ dữ liệu.
- Xử lý một tập file trong Cloud Storage.
- Script quản trị chạy một lần.

### Ví dụ project hiện tại

Project Iris training sử dụng Job vì `src/iris_training/train.py` chạy đến khi model được train xong rồi process thoát:

```bash
gcloud run jobs deploy iris-training \
  --project de-lab-505802 \
  --region asia-southeast1 \
  --source .

gcloud run jobs execute iris-training \
  --project de-lab-505802 \
  --region asia-southeast1 \
  --wait
```

## 5. Cloud Run Worker Pool

### Worker Pool là gì?

Cloud Run Worker Pool dành cho background workload cần chạy liên tục nhưng không nhận request qua load-balanced HTTP endpoint. Worker chủ động **pull** công việc từ queue hoặc hệ thống message.

```mermaid
flowchart LR
    A[Kafka / Pub/Sub pull / RabbitMQ] -->|Worker chủ động pull| B[Cloud Run Worker Pool]
    B --> C1[Worker instance 1]
    B --> C2[Worker instance 2]
    B --> C3[Worker instance N]
```

### Đặc điểm

- Không có load-balanced URL hoặc endpoint.
- Container không cần listen port.
- Thích hợp cho process chạy liên tục.
- Không autoscale mặc định.
- Người vận hành cấu hình số instance hoặc tự xây autoscaler theo queue lag/metric.
- Nếu đặt số instance bằng `0`, worker không chạy và không tự thức dậy khi queue có message.
- Deploy phiên bản mới tạo revision và hỗ trợ phân bổ instance giữa các revision.
- Tính phí trong thời gian worker instance chạy.

### Trường hợp sử dụng

- Kafka consumer chạy liên tục.
- Pub/Sub pull subscriber.
- RabbitMQ consumer.
- Background daemon đọc queue.
- Worker cần Direct VPC để kết nối hệ thống nội bộ.

### Ví dụ deploy

```bash
gcloud run worker-pools deploy data-consumer \
  --project de-lab-505802 \
  --region asia-southeast1 \
  --image asia-southeast1-docker.pkg.dev/de-lab-505802/REPOSITORY/consumer:latest
```

> Cloud Run Worker Pool khác với Cloud Build Private Worker Pool. Cloud Run Worker Pool chạy application background; Cloud Build Worker Pool cung cấp máy build image.

## 6. Nên chọn loại nào?

```mermaid
flowchart TD
    A{Workload nhận HTTP request hoặc event?}
    A -- Có --> B[Cloud Run Service]
    A -- Không --> C{Công việc có điểm kết thúc?}
    C -- Có --> D[Cloud Run Job]
    C -- Không --> E{Worker chủ động pull queue/message?}
    E -- Có --> F[Cloud Run Worker Pool]
    E -- Không --> G[Xem xét Service, GKE, Batch hoặc Compute Engine]
```

Quy tắc đơn giản:

- Cần URL và response: dùng **Service**.
- Chạy xong rồi thoát: dùng **Job**.
- Chạy nền liên tục và pull queue: dùng **Worker Pool**.

## 7. Cloud Run có hỗ trợ chạy schedule không?

**Có**, nhưng lịch được quản lý bởi **Cloud Scheduler**, không phải một cron engine nằm bên trong container Cloud Run.

### Schedule Cloud Run Job

Đây là lựa chọn phù hợp cho training, ETL, báo cáo hoặc batch định kỳ:

```text
Cloud Scheduler
      ↓ HTTP POST có OAuth
Cloud Run Jobs API: jobs.run
      ↓
Job execution
      ↓
Container chạy đến khi hoàn thành
```

Ví dụ chạy training lúc 02:00 mỗi ngày theo múi giờ Việt Nam:

```bash
gcloud services enable cloudscheduler.googleapis.com \
  --project de-lab-505802

gcloud scheduler jobs create http iris-training-daily \
  --project de-lab-505802 \
  --location asia-southeast1 \
  --schedule "0 2 * * *" \
  --time-zone "Asia/Ho_Chi_Minh" \
  --uri "https://run.googleapis.com/v2/projects/de-lab-505802/locations/asia-southeast1/jobs/iris-training:run" \
  --http-method POST \
  --oauth-service-account-email SCHEDULER_SERVICE_ACCOUNT
```

Service account của Scheduler cần role `roles/run.invoker` trên Job.

Cron `0 2 * * *` có nghĩa là chạy lúc 02:00 mỗi ngày theo `Asia/Ho_Chi_Minh`.

### Schedule Cloud Run Service

Cloud Scheduler cũng có thể gửi HTTP request theo lịch tới endpoint của Service:

```text
Cloud Scheduler → HTTPS request → Cloud Run Service
```

Phù hợp khi application đã được thiết kế như một HTTP handler. Với batch workload chạy đến khi hoàn thành, Job thường diễn đạt đúng bản chất hơn.

### Schedule Worker Pool

Worker Pool được thiết kế để chạy liên tục nên thường không dùng Cloud Scheduler để “execute”. Nếu chỉ cần worker hoạt động theo khung giờ, có thể tự động thay đổi số instance bằng API/automation, nhưng đây không phải cơ chế scheduled execution tự nhiên như Job.

## 8. Schedule, event và continuous workload khác nhau thế nào?

| Kiểu kích hoạt | Công cụ phù hợp | Ví dụ |
|---|---|---|
| Request trực tiếp | Cloud Run Service | REST API |
| Event push | Service + Eventarc/Pub/Sub | File được upload |
| Batch thủ công | Cloud Run Job | Chạy migration |
| Batch theo lịch | Job + Cloud Scheduler | Training mỗi đêm |
| Workflow nhiều bước | Job/Service + Workflows | ETL nhiều giai đoạn |
| Consumer liên tục | Cloud Run Worker Pool | Kafka consumer |

## 9. Điểm Cloud Run không thay thế

Cloud Run không tự động cung cấp:

- Database lâu dài.
- Persistent filesystem cho model và dữ liệu.
- Message broker hoặc queue.
- Cron scheduler tích hợp bên trong Job.
- Orchestration data pipeline nhiều bước hoàn chỉnh.
- Autoscaling mặc định cho Worker Pool.

Cloud Run thường kết hợp với:

- Cloud Storage để lưu file/model.
- Cloud SQL, Firestore hoặc AlloyDB để lưu dữ liệu.
- Pub/Sub để truyền message.
- Cloud Scheduler để chạy theo lịch.
- Workflows để orchestration nhiều bước.
- Secret Manager để quản lý secret.
- Cloud Logging và Monitoring để quan sát hệ thống.

## 10. Tóm tắt

```text
Cloud Run
├── Service
│   ├── Có HTTPS endpoint
│   ├── Nhận request/event
│   └── Autoscale theo workload
├── Job
│   ├── Không có endpoint người dùng
│   ├── Chạy đến khi hoàn thành
│   └── Có thể schedule bằng Cloud Scheduler
└── Worker Pool
    ├── Không có endpoint
    ├── Chạy background liên tục
    └── Không autoscale mặc định
```

Đối với project hiện tại, **Cloud Run Job** là lựa chọn đúng vì training là công việc hữu hạn: chạy `src/iris_training/train.py`, tạo model, ghi metrics và kết thúc.

## 11. Tài liệu chính thức

- [What is Cloud Run](https://cloud.google.com/run/docs/overview/what-is-cloud-run)
- [Cloud Run resource model](https://cloud.google.com/run/docs/resource-model)
- [Create Cloud Run jobs](https://cloud.google.com/run/docs/create-jobs)
- [Deploy Cloud Run worker pools](https://cloud.google.com/run/docs/deploy-worker-pools)
- [Execute Cloud Run jobs on a schedule](https://cloud.google.com/run/docs/execute/jobs-on-schedule)
- [Run Cloud Run services on a schedule](https://cloud.google.com/run/docs/triggering/using-scheduler)

