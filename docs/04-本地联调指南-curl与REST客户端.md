# FUNDAMENTAL MVP 本地联调指南（curl + REST 客户端）

适用场景：你不依赖 Postman 桌面应用，直接用 `curl` 或 Cursor/VSCode `.http` 文件联调。

---

## 1) 启动服务

在 `backend` 目录执行：

```bash
python3 -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

健康检查：

```bash
curl http://127.0.0.1:8000/health
```

---

## 2) 方案A：curl 快速联调（P1）

> 先创建组织与需求，再创建订单，然后测试 P1 接口。

### 2.1 创建 organization

```bash
curl -X POST "http://127.0.0.1:8000/api/organizations" \
  -H "Content-Type: application/json" \
  -H "X-Request-Id: req_manual_org_001" \
  -d '{
    "orgType":"fan_club",
    "name":"Demo Fan Club",
    "market":"JP"
  }'
```

### 2.2 P1 核心接口

- 创建工单：`POST /api/workorders`
- 查工单：`GET /api/workorders/{workorderId}`
- 推物流：`POST /api/shipments/events`
- 客服问答：`POST /api/support/ask`
- 查订单详情：`GET /api/orders/{orderId}`
- 按 requestId 查链路：`GET /api/traces/{requestId}`

---

## 3) 方案B：REST 客户端（Cursor/VSCode）

项目已提供请求文件：

- `docs/rest/FUNDAMENTAL-MVP-P1.http`

你可以逐条点击 `Send Request` 执行，并查看响应。

---

## 4) Postman collection JSON（已准备）

项目已提供可导入集合：

- `docs/postman/FUNDAMENTAL-Agent-MVP-P1.postman_collection.json`

即使没有 Postman 桌面端，也可以保留该文件用于团队共享与后续导入。

