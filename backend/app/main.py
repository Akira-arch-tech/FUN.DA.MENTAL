from __future__ import annotations

import json
import os
import sqlite3
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel

app = FastAPI(title="FUNDAMENTAL Agent MVP", version="0.1.0")

BASE_DIR = Path(__file__).resolve().parents[1]
DB_PATH = Path(os.getenv("DB_PATH", str(BASE_DIR / "data" / "fundamental_mvp.db")))
SCHEMA_PATH = BASE_DIR / "sql" / "schema.sql"


def _utc_now() -> str:
    return datetime.utcnow().isoformat(timespec="seconds") + "Z"


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def _init_db() -> None:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    schema_sql = SCHEMA_PATH.read_text(encoding="utf-8")
    with _connect() as conn:
        conn.executescript(schema_sql)
        # Lightweight migration for existing local DB files.
        for table_name, column_name, definition in [
            ("agent_runs", "request_id", "TEXT"),
            ("support_tickets", "request_id", "TEXT"),
        ]:
            cols = conn.execute(f"PRAGMA table_info({table_name})").fetchall()
            col_names = {row["name"] for row in cols}
            if column_name not in col_names:
                conn.execute(f"ALTER TABLE {table_name} ADD COLUMN {column_name} {definition}")
        conn.commit()


def _row_to_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
    if row is None:
        return None
    return {key: row[key] for key in row.keys()}


class CreateOrganizationRequest(BaseModel):
    orgType: str
    name: str
    market: str
    contactName: str | None = None
    contactEmail: str | None = None


class CreateBriefRequest(BaseModel):
    organizationId: str
    title: str
    rawRequirement: str
    targetStar: str | None = None
    campaignScene: str | None = None
    budgetMin: float | None = None
    budgetMax: float | None = None
    deadlineDate: str | None = None


class RunBriefParserRequest(BaseModel):
    briefId: str


class RunDesignPlannerRequest(BaseModel):
    briefId: str
    styleHint: str | None = None


class CreateMockupRequest(BaseModel):
    briefId: str
    templatePath: str
    imagePath: str
    outputFormat: str = "png"


class OrderItemInput(BaseModel):
    skuCode: str
    productName: str
    quantity: int
    unitPrice: float
    spec: dict[str, Any] | None = None
    designAssetId: str | None = None


class CreateOrderRequest(BaseModel):
    briefId: str
    currency: str = "JPY"
    items: list[OrderItemInput]
    recipientName: str | None = None
    shippingCountry: str = "JP"
    shippingAddress: str | None = None


class CreateWorkorderRequest(BaseModel):
    orderId: str
    factoryName: str = "mock_factory"
    printFilePath: str | None = None
    metadata: dict[str, Any]


class CreateShipmentEventRequest(BaseModel):
    orderId: str
    trackingNo: str | None = None
    carrier: str | None = "mock_carrier"
    eventType: str
    eventTime: str
    location: str | None = None
    remark: str | None = None


class AskSupportRequest(BaseModel):
    orderId: str | None = None
    organizationId: str | None = None
    question: str


def _parse_json_field(value: str | None) -> dict[str, Any]:
    if not value:
        return {}
    try:
        loaded = json.loads(value)
        if isinstance(loaded, dict):
            return loaded
    except json.JSONDecodeError:
        pass
    return {}


def _build_error_response(
    *,
    request_id: str,
    code: str,
    message: str,
    http_status: int,
    detail: Any | None = None,
) -> JSONResponse:
    payload: dict[str, Any] = {"code": code, "message": message, "requestId": request_id}
    if detail is not None:
        payload["detail"] = detail
    response = JSONResponse(status_code=http_status, content=payload)
    response.headers["X-Request-Id"] = request_id
    return response


def _success_response(request: Request, payload: dict[str, Any]) -> dict[str, Any]:
    response = dict(payload)
    response["requestId"] = getattr(request.state, "request_id", f"req_{uuid.uuid4().hex[:16]}")
    return response


@app.on_event("startup")
def startup() -> None:
    _init_db()


@app.middleware("http")
async def add_request_id(request: Request, call_next):
    request_id = request.headers.get("X-Request-Id") or f"req_{uuid.uuid4().hex[:16]}"
    request.state.request_id = request_id
    response = await call_next(request)
    response.headers["X-Request-Id"] = request_id
    return response


@app.exception_handler(HTTPException)
async def handle_http_exception(request: Request, exc: HTTPException):
    code_map = {
        400: "BAD_REQUEST",
        401: "UNAUTHORIZED",
        403: "FORBIDDEN",
        404: "NOT_FOUND",
        409: "CONFLICT",
        422: "VALIDATION_ERROR",
    }
    code = code_map.get(exc.status_code, "HTTP_ERROR")
    request_id = getattr(request.state, "request_id", f"req_{uuid.uuid4().hex[:16]}")
    message = str(exc.detail) if isinstance(exc.detail, str) else "Request failed"
    detail = None if isinstance(exc.detail, str) else exc.detail
    return _build_error_response(
        request_id=request_id,
        code=code,
        message=message,
        http_status=exc.status_code,
        detail=detail,
    )


@app.exception_handler(RequestValidationError)
async def handle_validation_error(request: Request, exc: RequestValidationError):
    request_id = getattr(request.state, "request_id", f"req_{uuid.uuid4().hex[:16]}")
    return _build_error_response(
        request_id=request_id,
        code="VALIDATION_ERROR",
        message="Request body validation failed",
        http_status=422,
        detail=exc.errors(),
    )


@app.exception_handler(Exception)
async def handle_unexpected_error(request: Request, exc: Exception):
    request_id = getattr(request.state, "request_id", f"req_{uuid.uuid4().hex[:16]}")
    return _build_error_response(
        request_id=request_id,
        code="INTERNAL_ERROR",
        message="Internal Server Error",
        http_status=500,
        detail=str(exc),
    )


@app.get("/health")
def health(request: Request) -> dict[str, str]:
    return _success_response(request, {"status": "ok", "service": "fundamental-agent-mvp"})


@app.post("/api/organizations", status_code=201)
def create_organization(payload: CreateOrganizationRequest, request: Request) -> dict[str, Any]:
    org_id = f"ORG_{uuid.uuid4().hex[:12]}"
    with _connect() as conn:
        conn.execute(
            """
            INSERT INTO organizations (id, org_type, name, contact_name, contact_email, market)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                org_id,
                payload.orgType,
                payload.name,
                payload.contactName,
                payload.contactEmail,
                payload.market,
            ),
        )
        conn.commit()
    return _success_response(request, {
        "id": org_id,
        "orgType": payload.orgType,
        "name": payload.name,
        "market": payload.market,
        "createdAt": _utc_now(),
    })


@app.post("/api/briefs", status_code=201)
def create_brief(payload: CreateBriefRequest, request: Request) -> dict[str, Any]:
    brief_id = f"BRF_{uuid.uuid4().hex[:12]}"
    with _connect() as conn:
        org = conn.execute("SELECT id FROM organizations WHERE id = ?", (payload.organizationId,)).fetchone()
        if not org:
            raise HTTPException(status_code=404, detail="organization not found")

        conn.execute(
            """
            INSERT INTO briefs (
                id, organization_id, title, raw_requirement, target_star, campaign_scene,
                budget_min, budget_max, deadline_date, status
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'submitted')
            """,
            (
                brief_id,
                payload.organizationId,
                payload.title,
                payload.rawRequirement,
                payload.targetStar,
                payload.campaignScene,
                payload.budgetMin,
                payload.budgetMax,
                payload.deadlineDate,
            ),
        )
        conn.commit()

    return _success_response(request, {
        "id": brief_id,
        "organizationId": payload.organizationId,
        "title": payload.title,
        "status": "submitted",
        "createdAt": _utc_now(),
    })


@app.post("/api/agents/brief-parser/run")
def run_brief_parser(payload: RunBriefParserRequest, request: Request) -> dict[str, Any]:
    request_id = getattr(request.state, "request_id", f"req_{uuid.uuid4().hex[:16]}")
    with _connect() as conn:
        brief = conn.execute("SELECT * FROM briefs WHERE id = ?", (payload.briefId,)).fetchone()
        if not brief:
            raise HTTPException(status_code=404, detail="brief not found")

        raw = brief["raw_requirement"]
        product_type = "acrylic_keychain" if "钥匙" in raw or "keychain" in raw.lower() else "sticker"
        parsed_output = {
            "targetMarket": "JP",
            "productType": product_type,
            "estimatedQuantity": 100,
            "styleTags": ["idol", "cheering", "kawaii"],
            "constraints": ["copyright_check_required", "deadline_sensitive"],
        }
        run_id = f"AGR_{uuid.uuid4().hex[:12]}"
        conn.execute(
            """
            INSERT INTO agent_runs (id, brief_id, request_id, agent_type, input_json, output_json, run_status)
            VALUES (?, ?, ?, 'brief_parser', ?, ?, 'success')
            """,
            (run_id, payload.briefId, request_id, json.dumps(payload.model_dump()), json.dumps(parsed_output)),
        )
        conn.execute("UPDATE briefs SET status = 'parsed', updated_at = datetime('now') WHERE id = ?", (payload.briefId,))
        conn.commit()

    return _success_response(
        request,
        {"runId": run_id, "agentType": "brief_parser", "status": "success", "output": parsed_output},
    )


@app.post("/api/agents/design-planner/run")
def run_design_planner(payload: RunDesignPlannerRequest, request: Request) -> dict[str, Any]:
    request_id = getattr(request.state, "request_id", f"req_{uuid.uuid4().hex[:16]}")
    with _connect() as conn:
        brief = conn.execute("SELECT * FROM briefs WHERE id = ?", (payload.briefId,)).fetchone()
        if not brief:
            raise HTTPException(status_code=404, detail="brief not found")

        style = payload.styleHint or "oshi_kawaii"
        plan_output = {
            "headline": "推し活限定 | 応援アクリルキーホルダー",
            "primaryColor": "#FF4FA3",
            "accentColor": "#7A5CFF",
            "styleHint": style,
            "copyIdeas": [
                "推しの瞬間を、いつでも持ち歩く。",
                "ライブ記念を、世界に一つの周辺に。",
            ],
        }
        run_id = f"AGR_{uuid.uuid4().hex[:12]}"
        conn.execute(
            """
            INSERT INTO agent_runs (id, brief_id, request_id, agent_type, input_json, output_json, run_status)
            VALUES (?, ?, ?, 'design_planner', ?, ?, 'success')
            """,
            (run_id, payload.briefId, request_id, json.dumps(payload.model_dump()), json.dumps(plan_output)),
        )
        conn.execute("UPDATE briefs SET status = 'planned', updated_at = datetime('now') WHERE id = ?", (payload.briefId,))
        conn.commit()

    return _success_response(
        request,
        {"runId": run_id, "agentType": "design_planner", "status": "success", "output": plan_output},
    )


@app.post("/api/assets/mockup")
def create_mockup(payload: CreateMockupRequest, request: Request) -> dict[str, Any]:
    with _connect() as conn:
        brief = conn.execute("SELECT id FROM briefs WHERE id = ?", (payload.briefId,)).fetchone()
        if not brief:
            raise HTTPException(status_code=404, detail="brief not found")

        asset_id = f"AST_{uuid.uuid4().hex[:12]}"
        mockup_dir = BASE_DIR / "data" / "mockups"
        mockup_dir.mkdir(parents=True, exist_ok=True)
        file_path = mockup_dir / f"{asset_id}.{payload.outputFormat}"
        file_path.write_text(
            json.dumps(
                {
                    "briefId": payload.briefId,
                    "templatePath": payload.templatePath,
                    "imagePath": payload.imagePath,
                    "generatedAt": _utc_now(),
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )

        conn.execute(
            """
            INSERT INTO design_assets (id, brief_id, asset_type, source, file_path, qc_status)
            VALUES (?, ?, 'image_mockup', 'local_aigc', ?, 'pass')
            """,
            (asset_id, payload.briefId, str(file_path)),
        )
        conn.commit()

    return _success_response(request, {
        "assetId": asset_id,
        "briefId": payload.briefId,
        "assetType": "image_mockup",
        "filePath": str(file_path),
        "qcStatus": "pass",
    })


@app.post("/api/orders", status_code=201)
def create_order(payload: CreateOrderRequest, request: Request) -> dict[str, Any]:
    if not payload.items:
        raise HTTPException(status_code=400, detail="items required")

    with _connect() as conn:
        brief = conn.execute("SELECT id FROM briefs WHERE id = ?", (payload.briefId,)).fetchone()
        if not brief:
            raise HTTPException(status_code=404, detail="brief not found")

        order_id = f"ORD_{uuid.uuid4().hex[:12]}"
        order_no = f"FND-{datetime.utcnow().strftime('%Y%m%d')}-{uuid.uuid4().hex[:6].upper()}"
        amount_total = sum(item.quantity * item.unitPrice for item in payload.items)

        conn.execute(
            """
            INSERT INTO orders (
                id, brief_id, order_no, currency, amount_total, status,
                recipient_name, shipping_country, shipping_address
            )
            VALUES (?, ?, ?, ?, ?, 'draft', ?, ?, ?)
            """,
            (
                order_id,
                payload.briefId,
                order_no,
                payload.currency,
                amount_total,
                payload.recipientName,
                payload.shippingCountry,
                payload.shippingAddress,
            ),
        )

        for item in payload.items:
            item_id = f"ITM_{uuid.uuid4().hex[:12]}"
            conn.execute(
                """
                INSERT INTO order_items (
                    id, order_id, sku_code, product_name, quantity, unit_price, spec_json, design_asset_id
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    item_id,
                    order_id,
                    item.skuCode,
                    item.productName,
                    item.quantity,
                    item.unitPrice,
                    json.dumps(item.spec or {}),
                    item.designAssetId,
                ),
            )
        conn.commit()

    return _success_response(request, {
        "id": order_id,
        "orderNo": order_no,
        "status": "draft",
        "amountTotal": amount_total,
        "createdAt": _utc_now(),
    })


@app.get("/api/orders/{orderId}")
def get_order_detail(orderId: str, request: Request) -> dict[str, Any]:
    with _connect() as conn:
        order = conn.execute("SELECT * FROM orders WHERE id = ?", (orderId,)).fetchone()
        if not order:
            raise HTTPException(status_code=404, detail="order not found")

        item_rows = conn.execute("SELECT * FROM order_items WHERE order_id = ?", (orderId,)).fetchall()
        shipment_rows = conn.execute(
            "SELECT * FROM shipment_events WHERE order_id = ? ORDER BY event_time ASC, created_at ASC",
            (orderId,),
        ).fetchall()

    items = []
    for row in item_rows:
        spec_json = row["spec_json"]
        parsed_spec: dict[str, Any] = {}
        if spec_json:
            try:
                parsed_spec = json.loads(spec_json)
            except json.JSONDecodeError:
                parsed_spec = {}
        items.append(
            {
                "skuCode": row["sku_code"],
                "productName": row["product_name"],
                "quantity": row["quantity"],
                "unitPrice": row["unit_price"],
                "spec": parsed_spec,
                "designAssetId": row["design_asset_id"],
            }
        )

    shipment_events = [
        {
            "id": row["id"],
            "orderId": row["order_id"],
            "eventType": row["event_type"],
            "eventTime": row["event_time"],
            "trackingNo": row["tracking_no"],
        }
        for row in shipment_rows
    ]

    return _success_response(request, {
        "id": order["id"],
        "orderNo": order["order_no"],
        "status": order["status"],
        "amountTotal": order["amount_total"],
        "createdAt": order["created_at"],
        "items": items,
        "shipmentEvents": shipment_events,
    })


@app.post("/api/workorders", status_code=201)
def create_workorder(payload: CreateWorkorderRequest, request: Request) -> dict[str, Any]:
    workorder_id = f"WO_{uuid.uuid4().hex[:12]}"
    with _connect() as conn:
        order = conn.execute("SELECT id, status FROM orders WHERE id = ?", (payload.orderId,)).fetchone()
        if not order:
            raise HTTPException(status_code=404, detail="order not found")

        conn.execute(
            """
            INSERT INTO production_workorders (
                id, order_id, factory_name, print_file_path, metadata_json, status
            )
            VALUES (?, ?, ?, ?, ?, 'accepted')
            """,
            (
                workorder_id,
                payload.orderId,
                payload.factoryName,
                payload.printFilePath,
                json.dumps(payload.metadata, ensure_ascii=False),
            ),
        )
        conn.execute(
            "UPDATE orders SET status = 'in_production', updated_at = datetime('now') WHERE id = ?",
            (payload.orderId,),
        )
        conn.commit()

    return _success_response(request, {
        "id": workorder_id,
        "orderId": payload.orderId,
        "factoryName": payload.factoryName,
        "status": "accepted",
        "createdAt": _utc_now(),
    })


@app.get("/api/workorders/{workorderId}")
def get_workorder_detail(workorderId: str, request: Request) -> dict[str, Any]:
    with _connect() as conn:
        row = conn.execute(
            """
            SELECT w.*, o.order_no, o.status AS order_status
            FROM production_workorders w
            JOIN orders o ON o.id = w.order_id
            WHERE w.id = ?
            """,
            (workorderId,),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="workorder not found")

    return _success_response(request, {
        "id": row["id"],
        "orderId": row["order_id"],
        "factoryName": row["factory_name"],
        "printFilePath": row["print_file_path"],
        "metadata": _parse_json_field(row["metadata_json"]),
        "status": row["status"],
        "createdAt": row["created_at"],
        "orderSummary": {
            "orderNo": row["order_no"],
            "orderStatus": row["order_status"],
        },
    })


@app.post("/api/shipments/events", status_code=201)
def create_shipment_event(payload: CreateShipmentEventRequest, request: Request) -> dict[str, Any]:
    allowed_event_types = {"picked", "linehaul", "arrived", "delivered"}
    if payload.eventType not in allowed_event_types:
        raise HTTPException(status_code=400, detail="invalid eventType")

    shipment_id = f"SHP_{uuid.uuid4().hex[:12]}"
    with _connect() as conn:
        order = conn.execute("SELECT id FROM orders WHERE id = ?", (payload.orderId,)).fetchone()
        if not order:
            raise HTTPException(status_code=404, detail="order not found")

        conn.execute(
            """
            INSERT INTO shipment_events (
                id, order_id, tracking_no, carrier, event_type, event_time, location, remark
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                shipment_id,
                payload.orderId,
                payload.trackingNo,
                payload.carrier,
                payload.eventType,
                payload.eventTime,
                payload.location,
                payload.remark,
            ),
        )

        next_order_status = "delivered" if payload.eventType == "delivered" else "shipped"
        conn.execute(
            "UPDATE orders SET status = ?, updated_at = datetime('now') WHERE id = ?",
            (next_order_status, payload.orderId),
        )
        conn.commit()

    return _success_response(request, {
        "id": shipment_id,
        "orderId": payload.orderId,
        "eventType": payload.eventType,
        "eventTime": payload.eventTime,
        "trackingNo": payload.trackingNo,
    })


@app.post("/api/support/ask")
def ask_support(payload: AskSupportRequest, request: Request) -> dict[str, Any]:
    ticket_id = f"TKT_{uuid.uuid4().hex[:12]}"
    request_id = getattr(request.state, "request_id", f"req_{uuid.uuid4().hex[:16]}")
    answer = "已收到你的问题，我们会尽快处理。"

    with _connect() as conn:
        order_info = None
        if payload.orderId:
            order_info = conn.execute(
                "SELECT order_no, status FROM orders WHERE id = ?",
                (payload.orderId,),
            ).fetchone()

        lower_q = payload.question.lower()
        if order_info and ("状态" in payload.question or "status" in lower_q or "物流" in payload.question):
            status_map = {
                "draft": "待确认",
                "confirmed": "已确认",
                "in_production": "生产中",
                "shipped": "已发货",
                "delivered": "已签收",
                "cancelled": "已取消",
            }
            cn_status = status_map.get(order_info["status"], order_info["status"])
            answer = f"订单 {order_info['order_no']} 当前状态：{cn_status}。"
        elif "改图" in payload.question or "修改" in payload.question:
            answer = "可在生产前修改设计，若已进入生产中需走人工审批。"
        elif "售后" in payload.question or "退款" in payload.question:
            answer = "签收后7天内可提交售后申请，我们将在1个工作日内响应。"

        conn.execute(
            """
            INSERT INTO support_tickets (id, request_id, order_id, organization_id, question, answer, answer_source, status)
            VALUES (?, ?, ?, ?, ?, ?, 'agent', 'resolved')
            """,
            (
                ticket_id,
                request_id,
                payload.orderId,
                payload.organizationId,
                payload.question,
                answer,
            ),
        )
        conn.commit()

    return _success_response(request, {"ticketId": ticket_id, "answer": answer, "source": "agent"})


@app.get("/api/traces/{requestId}")
def get_trace_by_request_id(requestId: str, request: Request) -> dict[str, Any]:
    with _connect() as conn:
        agent_rows = conn.execute(
            """
            SELECT id, brief_id, agent_type, run_status, created_at
            FROM agent_runs
            WHERE request_id = ?
            ORDER BY created_at ASC
            """,
            (requestId,),
        ).fetchall()

        support_rows = conn.execute(
            """
            SELECT id, order_id, organization_id, question, answer, status, created_at, resolved_at
            FROM support_tickets
            WHERE request_id = ?
            ORDER BY created_at ASC
            """,
            (requestId,),
        ).fetchall()

    if not agent_rows and not support_rows:
        raise HTTPException(status_code=404, detail="trace not found")

    traces = {
        "agentRuns": [
            {
                "id": row["id"],
                "briefId": row["brief_id"],
                "agentType": row["agent_type"],
                "runStatus": row["run_status"],
                "createdAt": row["created_at"],
            }
            for row in agent_rows
        ],
        "supportTickets": [
            {
                "id": row["id"],
                "orderId": row["order_id"],
                "organizationId": row["organization_id"],
                "question": row["question"],
                "answer": row["answer"],
                "status": row["status"],
                "createdAt": row["created_at"],
                "resolvedAt": row["resolved_at"],
            }
            for row in support_rows
        ],
    }

    return _success_response(request, {"queryRequestId": requestId, "traces": traces})

