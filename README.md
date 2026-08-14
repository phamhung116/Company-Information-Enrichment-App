sss# HiLab Prospector — Company Enrichment MVP

Backend services and a React demo for collecting company information and generating a grounded
Gemini opportunity assessment.

## Services

| Service | Source | Dockerfile | Responsibility |
|---|---|---|---|
| Frontend | `apps/web` | `apps/web/Dockerfile` | React SPA served by Nginx |
| API | `apps/api` | `apps/api/Dockerfile` | FastAPI, auth, CRUD, CSV, settings, job APIs, Swagger |
| Worker | `apps/api` | `apps/api/Dockerfile.worker` | Crawlers, normalization, PostgreSQL job queue, Gemini |
| Database | `infra/postgres` | `infra/postgres/Dockerfile` | PostgreSQL 16 durable storage |

The API and worker are separate runtime services but share one Python codebase to keep domain models
and adapter contracts consistent. See [service architecture](docs/architecture/services.md).

## Run everything with one command

Requirements: Docker Desktop with Docker Compose.

```powershell
Copy-Item .env.example .env
# Fill only the provider credentials needed for the demo, then run:
docker compose up --build
```

Use `docker compose up -d --build` to run in the background.

- Web app: http://localhost:3000
- Swagger UI: http://localhost:8000/docs
- OpenAPI JSON: http://localhost:8000/openapi.json
- Readiness: http://localhost:8000/health/ready

Migrations run automatically when the API starts. The worker waits for both PostgreSQL and the API
to be healthy. Stop the stack with `docker compose down`; database data remains in the named volume.

## Environment configuration

`.env.example` is the committed template. Copy it to the gitignored `.env`; never commit or paste
real passwords, session cookies, Apify tokens or Gemini API keys into source or logs.

### LinkedIn through Apify

1. Create an Apify token in the Apify Console.
2. Set `LINKEDIN_ENABLED=true` and `APIFY_API_TOKEN`.
3. Verify `APIFY_ACTOR_ID`, `APIFY_POSTS_ACTOR_ID` and `APIFY_EMPLOYEES_ACTOR_ID` are available to the
   account before the demo.
4. Keep the shared throttle defaults unless the provider allows otherwise:
   `LINKEDIN_MAX_CONCURRENCY=1`, `LINKEDIN_MIN_INTERVAL_SECONDS=5`,
   `LINKEDIN_MAX_RETRIES=3`.

Missing or rejected LinkedIn configuration marks only the LinkedIn source attempt `FAILED`; other
sources and their data remain intact. Throttling reduces request pressure but cannot guarantee that
LinkedIn or an Apify actor will never block or rate-limit access.

### Gemini opportunity analysis

Set `AI_PROVIDER=gemini`, `GEMINI_API_KEY`, and `GEMINI_MODEL`. The worker sends the active prompt
snapshot plus sanitized source evidence and requests structured JSON. Output is validated before it
is promoted. Edit or reset the business prompt from **Cài đặt**; the new active version applies only
to jobs created afterward.

## Demo workflow

1. Register or sign in.
2. Add a company manually (enrichment is queued automatically) or import CSV rows.
3. Open Company Detail to watch source and AI progress.
4. Correct company fields or crawl target URLs with the pencil controls.
5. Use **Retry enrich** to crawl the latest targets, or **Chạy lại AI** to reassess the latest stored
   factual data without refetching sources.

## API integration

FastAPI generates Swagger and OpenAPI from the running application. The approved handoff contract is
also versioned at `specs/001-company-enrichment-mvp/contracts/openapi.yaml`. Authentication uses an
HttpOnly session cookie, so UI/Postman clients must retain cookies between requests.

Common endpoints:

- `POST /api/v1/auth/register`, `POST /api/v1/auth/login`
- `GET|POST|PATCH /api/v1/companies`
- `GET /api/v1/companies/{companyId}`
- `POST /api/v1/companies/{companyId}/enrichment`
- `POST /api/v1/companies/{companyId}/ai-retries`
- `POST /api/v1/imports/preview`
- `GET|PUT /api/v1/settings/opportunity-prompt`

## Verification

```powershell
cd apps/api
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe -m ruff check --no-cache app tests

cd ..\web
npm.cmd test -- --run
npm.cmd run lint
npm.cmd run build
```

## Hiện trạng & Hướng phát triển

### Hiện trạng đã làm được

Dựa trên spec và mã hiện tại, hệ thống đã có các phần chính sau:

- Đăng ký, đăng nhập, đăng xuất bằng session cookie
- Danh sách công ty, tạo công ty, xem chi tiết công ty
- CSV import theo luồng preview, confirm, cancel, có xử lý dòng hợp lệ, lỗi và trùng lặp
- Enrichment bất đồng bộ với job, source attempt, AI attempt, retry và lưu provenance
- Crawl theo các nguồn Website, LinkedIn, Careers, News
- AI opportunity assessment dựa trên prompt có phiên bản và dữ liệu đã thu thập
- Cấu hình prompt cơ hội, xóa công ty, và các kiểm tra contract/test tự động

### Hướng phát triển đề xuất

1. **Xuất CSV**
   - Cho phép export danh sách công ty hoặc một company detail ra CSV.
   - Nên hỗ trợ chọn phạm vi export: chỉ dữ liệu canonical, hoặc kèm `additionalFields`, `sources`, `signals`, `people`.
   - Đây là bước nên làm sớm vì nó giúp người dùng lấy dữ liệu ra để làm việc tiếp trong Excel/CRM mà không phải chờ các tính năng AI phức tạp hơn.

2. **Nhập dữ liệu do người dùng tìm được**
   - Thêm luồng để người dùng nhập các thông tin họ tự tìm được: tên công ty, website, LinkedIn, mô tả, ghi chú, nguồn tham chiếu, và các field bổ sung.
   - Các dữ liệu này nên được lưu với provenance rõ ràng, tách biệt giữa dữ liệu người dùng nhập và dữ liệu do crawler/AI suy luận.
   - Có thể cho phép import dạng form hoặc CSV bổ sung để không làm mất dữ liệu thô.

3. **Agent lập kế hoạch crawl từ dữ liệu người dùng nhập**
   - Dùng agent để đọc dữ liệu đầu vào mà người dùng cung cấp, kể cả khi chỉ có tên công ty, website, LinkedIn, hoặc một vài ghi chú rời rạc.
   - Agent nên quyết định chiến lược crawl theo mức độ đầy đủ của dữ liệu:
     - Có website thì ưu tiên crawl website trước
     - Có LinkedIn thì dùng LinkedIn làm nguồn đối chiếu và bổ sung
     - Thiếu website/LinkedIn thì suy luận target hợp lý từ tên công ty và dữ liệu bổ sung, nhưng phải giữ trạng thái "cần xác minh"
   - Kết quả tốt nhất là tạo ra một "crawl plan" có lý do, nguồn ưu tiên, và mức tự tin trước khi chạy crawler.

4. **AI hỗ trợ làm giàu dữ liệu bán tự động**
   - Sau khi agent lập kế hoạch, hệ thống có thể đề xuất những field nên crawl, field nào nên để người dùng xác nhận, và field nào chỉ nên để AI tổng hợp.
   - Điều này giúp giảm crawl sai hướng và tăng chất lượng dữ liệu đầu ra.

### Đề xuất tốt hơn

Nếu ưu tiên hiệu quả sản phẩm, mình đề xuất thứ tự sau:

1. **Structured user intake + crawl plan agent**
   - Đây là bước tạo giá trị lớn nhất.
   - Người dùng nhập thông tin họ đã biết, agent tự chọn hướng crawl, rồi mới chạy enrichment.

2. **CSV export**
   - Là tính năng dễ dùng, hữu ích ngay cho vận hành và báo cáo.
   - Có thể làm song song hoặc ngay sau luồng intake, vì tận dụng gần như toàn bộ dữ liệu hiện có.

3. **Feedback loop cho agent**
   - Sau mỗi job, ghi lại cách agent chọn target, nguồn nào hiệu quả, nguồn nào thất bại.
   - Dữ liệu này giúp cải thiện chiến lược crawl về sau.

4. **Workflow review/approval**
   - Cho phép người dùng xem plan trước khi crawl, chỉnh target nếu cần, rồi mới chạy.
   - Đây là bước cần thiết nếu muốn kiểm soát chất lượng ở quy mô lớn.

Tóm lại, nếu chỉ chọn một hướng phát triển tốt hơn đề xuất ban đầu, mình nghiêng về **"người dùng nhập dữ liệu có cấu trúc trước, agent quyết định kế hoạch crawl sau đó"**. Export CSV vẫn rất nên làm, nhưng nó nên đứng sau hoặc đi cùng luồng intake này để tạo giá trị thực tế nhanh hơn.
