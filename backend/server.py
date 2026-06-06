"""Buylytics — Customer Analytics API. Flask app + blueprints, ASGI-wrapped for uvicorn."""
import io
import os
import logging
from datetime import datetime, timezone, timedelta
from pathlib import Path

from dotenv import load_dotenv
from flask import Flask, request, send_file
from flask_cors import CORS
from flask_jwt_extended import JWTManager, jwt_required
from sqlalchemy import func
from asgiref.wsgi import WsgiToAsgi

# Local modules
from db import SessionLocal, SessionFactory, User, Customer, Product, Order, PasswordReset, ActivityLog  # noqa: F401 (re-export for seed_data.py)
from utils import hash_password, verify_password, log_activity, customer_to_dict  # noqa: F401
from blueprints.auth import bp as auth_bp
from blueprints.customers import bp as customers_bp
from blueprints.ml import bp as ml_bp
from blueprints.admin import bp as admin_bp

ROOT_DIR = Path(__file__).parent
load_dotenv(ROOT_DIR / ".env")

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("buylytics")

flask_app = Flask(__name__)
flask_app.config["JWT_SECRET_KEY"] = os.environ.get("JWT_SECRET", "buylytics-dev-secret-change-me")
flask_app.config["JWT_ACCESS_TOKEN_EXPIRES"] = timedelta(days=7)
flask_app.config["MAX_CONTENT_LENGTH"] = 16 * 1024 * 1024  # 16 MB cap on uploads
JWTManager(flask_app)
CORS(flask_app, resources={r"/api/*": {"origins": "*"}}, supports_credentials=True)

# Register blueprints under /api
flask_app.register_blueprint(auth_bp, url_prefix="/api")
flask_app.register_blueprint(customers_bp, url_prefix="/api")
flask_app.register_blueprint(ml_bp, url_prefix="/api/ml")
flask_app.register_blueprint(admin_bp, url_prefix="/api/admin")


@flask_app.teardown_request
def _remove_session(_exc):
    SessionLocal.remove()


# Expose canonical `Session` symbol for the seed_data debug check
Session = SessionLocal


# ----- Reports -----
def _gather_report_data(s):
    customers = s.query(Customer).all()
    totals = dict(s.query(Order.customer_id, func.sum(Order.amount)).group_by(Order.customer_id).all())
    counts = dict(s.query(Order.customer_id, func.count(Order.id)).group_by(Order.customer_id).all())
    last_dates = dict(s.query(Order.customer_id, func.max(Order.order_date)).group_by(Order.customer_id).all())
    now = datetime.now(timezone.utc)
    feats = []
    for c in customers:
        last = last_dates.get(c.id)
        if last and last.tzinfo is None:
            last = last.replace(tzinfo=timezone.utc)
        recency = (now - last).days if last else 365
        feats.append({"customer": c, "total_spent": float(totals.get(c.id, 0.0)),
                      "orders": int(counts.get(c.id, 0)), "recency_days": recency})

    total_customers = len(feats)
    total_orders = sum(f["orders"] for f in feats)
    total_sales = sum(f["total_spent"] for f in feats)
    avg_purchase = total_sales / total_orders if total_orders else 0
    segments = {}
    for f in feats:
        seg = f["customer"].segment or "Unassigned"
        segments[seg] = segments.get(seg, 0) + 1
    cat_rows = s.query(Product.category, func.sum(Order.amount), func.count(Order.id))\
        .join(Order, Order.product_id == Product.id).group_by(Product.category).all()
    categories = [{"category": c or "Other", "sales": float(v or 0), "orders": int(o or 0)} for c, v, o in cat_rows]
    top = sorted(feats, key=lambda f: -f["total_spent"])[:10]
    top_customers = [{"name": f["customer"].name, "email": f["customer"].email,
                      "total_spent": round(f["total_spent"], 2), "orders": f["orders"],
                      "segment": f["customer"].segment} for f in top]
    rows = s.query(func.strftime("%Y-%m", Order.order_date), func.sum(Order.amount))\
        .group_by(func.strftime("%Y-%m", Order.order_date))\
        .order_by(func.strftime("%Y-%m", Order.order_date)).all()
    monthly = [{"month": r[0], "sales": float(r[1] or 0)} for r in rows][-12:]
    high_risk = sum(1 for f in feats if f["recency_days"] > 90)
    return {
        "kpis": {"total_customers": total_customers, "total_orders": total_orders,
                 "total_sales": round(total_sales, 2), "avg_purchase": round(avg_purchase, 2),
                 "high_risk_customers": high_risk},
        "segments": [{"name": k, "count": v} for k, v in segments.items()],
        "categories": categories, "top_customers": top_customers, "monthly": monthly,
    }


@flask_app.post("/api/reports/generate-pdf")
@jwt_required()
def report_pdf():
    from flask_jwt_extended import get_jwt_identity
    from reportlab.lib.pagesizes import A4
    from reportlab.lib import colors
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, PageBreak
    from reportlab.graphics.shapes import Drawing
    from reportlab.graphics.charts.barcharts import VerticalBarChart
    from reportlab.graphics.charts.piecharts import Pie
    from reportlab.graphics.charts.linecharts import HorizontalLineChart

    s = SessionLocal()
    data = _gather_report_data(s)
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=18*mm, rightMargin=18*mm, topMargin=18*mm, bottomMargin=18*mm)
    styles = getSampleStyleSheet()
    h1 = ParagraphStyle("h1", parent=styles["Title"], textColor=colors.HexColor("#2563EB"), fontSize=24)
    h2 = ParagraphStyle("h2", parent=styles["Heading2"], textColor=colors.HexColor("#1E293B"))
    body = styles["BodyText"]
    story = [Paragraph("Buylytics — Customer Analytics Report", h1),
             Paragraph(datetime.now().strftime("Generated on %B %d, %Y at %H:%M"), body), Spacer(1, 12)]
    k = data["kpis"]
    story.append(Paragraph("Executive Summary", h2))
    kt = Table([["Total Customers", "Total Orders", "Total Sales", "Avg Purchase", "High-Risk"],
                [str(k["total_customers"]), str(k["total_orders"]), f"${k['total_sales']:,.2f}",
                 f"${k['avg_purchase']:,.2f}", str(k["high_risk_customers"])]], colWidths=[35*mm]*5)
    kt.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#2563EB")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("BACKGROUND", (0, 1), (-1, 1), colors.HexColor("#F1F5F9")),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
        ("FONTSIZE", (0, 1), (-1, 1), 12), ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
    ]))
    story.append(kt); story.append(Spacer(1, 18))

    if data["monthly"]:
        story.append(Paragraph("Monthly Sales Trend", h2))
        d = Drawing(450, 180); ch = HorizontalLineChart()
        ch.x = 40; ch.y = 20; ch.height = 130; ch.width = 380
        ch.data = [[m["sales"] for m in data["monthly"]]]
        ch.categoryAxis.categoryNames = [m["month"][-2:] for m in data["monthly"]]
        ch.lines[0].strokeColor = colors.HexColor("#2563EB"); ch.lines[0].strokeWidth = 2
        d.add(ch); story.append(d); story.append(Spacer(1, 12))

    story.append(Paragraph("Customer Segmentation", h2))
    if data["segments"]:
        st = Table([["Segment", "Customers"]] + [[x["name"], x["count"]] for x in data["segments"]],
                   colWidths=[80*mm, 40*mm])
        st.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1E293B")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
        ]))
        story.append(st)
        d2 = Drawing(400, 200); pie = Pie(); pie.x = 130; pie.y = 30; pie.width = 140; pie.height = 140
        pie.data = [x["count"] for x in data["segments"]]; pie.labels = [x["name"] for x in data["segments"]]
        palette = ["#2563EB", "#10B981", "#F59E0B", "#EF4444", "#8B5CF6"]
        for i in range(len(pie.data)):
            pie.slices[i].fillColor = colors.HexColor(palette[i % len(palette)])
        d2.add(pie); story.append(d2)
    story.append(Spacer(1, 12)); story.append(PageBreak())

    story.append(Paragraph("Sales by Category", h2))
    if data["categories"]:
        ct = Table([["Category", "Orders", "Sales"]] +
                   [[c["category"], c["orders"], f"${c['sales']:,.2f}"] for c in data["categories"]],
                   colWidths=[70*mm, 40*mm, 50*mm])
        ct.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#10B981")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
        ]))
        story.append(ct); story.append(Spacer(1, 16))
        d3 = Drawing(450, 200); bc = VerticalBarChart()
        bc.x = 50; bc.y = 30; bc.height = 140; bc.width = 380
        bc.data = [[c["sales"] for c in data["categories"]]]
        bc.categoryAxis.categoryNames = [c["category"][:10] for c in data["categories"]]
        bc.bars[0].fillColor = colors.HexColor("#10B981")
        d3.add(bc); story.append(d3)
    story.append(Spacer(1, 16))

    story.append(Paragraph("Top Customers (CLV Insights)", h2))
    if data["top_customers"]:
        tc = Table([["Name", "Email", "Orders", "Total Spent", "Segment"]] +
                   [[c["name"], c["email"], c["orders"], f"${c['total_spent']:,.2f}", c["segment"] or "-"]
                    for c in data["top_customers"]], colWidths=[35*mm, 55*mm, 18*mm, 28*mm, 24*mm])
        tc.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#8B5CF6")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
            ("FONTSIZE", (0, 0), (-1, -1), 9),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
        ]))
        story.append(tc)
    story.append(Spacer(1, 16)); story.append(Paragraph("Business Recommendations", h2))
    for r in [
        f"Focus retention campaigns on {k['high_risk_customers']} high-risk customers (no purchase in 90+ days).",
        "Invest more inventory in top-performing categories shown above.",
        "Reward Platinum / VIP segments with loyalty perks to maximize Customer Lifetime Value.",
        "Onboard new customers with welcome offers to convert them into Loyal segment.",
    ]:
        story.append(Paragraph(f"• {r}", body))

    doc.build(story); buf.seek(0)
    log_activity(get_jwt_identity(), "report_pdf", "")
    return send_file(buf, mimetype="application/pdf", as_attachment=True,
                     download_name=f"buylytics_report_{datetime.now().strftime('%Y%m%d_%H%M')}.pdf")


@flask_app.post("/api/reports/generate-excel")
@jwt_required()
def report_excel():
    from flask_jwt_extended import get_jwt_identity
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    from openpyxl.chart import BarChart, LineChart, PieChart, Reference

    s = SessionLocal()
    data = _gather_report_data(s)
    wb = Workbook()
    header_fill = PatternFill(start_color="2563EB", end_color="2563EB", fill_type="solid")
    header_font = Font(color="FFFFFF", bold=True, size=12)
    thin = Side(border_style="thin", color="CBD5E1")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)

    def style_header(ws, ncols, row=1):
        for col in range(1, ncols + 1):
            c = ws.cell(row=row, column=col)
            c.fill = header_fill; c.font = header_font
            c.alignment = Alignment(horizontal="center"); c.border = border

    ws = wb.active; ws.title = "Executive Summary"
    ws["A1"] = "Buylytics — Customer Analytics Executive Report"
    ws["A1"].font = Font(size=18, bold=True, color="2563EB")
    ws["A2"] = datetime.now().strftime("Generated on %B %d, %Y %H:%M")
    ws["A4"] = "KPI"; ws["B4"] = "Value"; style_header(ws, 2, row=4)
    for i, (k_, v) in enumerate([
        ("Total Customers", data["kpis"]["total_customers"]),
        ("Total Orders", data["kpis"]["total_orders"]),
        ("Total Sales", f"${data['kpis']['total_sales']:,.2f}"),
        ("Average Purchase", f"${data['kpis']['avg_purchase']:,.2f}"),
        ("High-Risk Customers", data["kpis"]["high_risk_customers"]),
    ], start=5):
        ws.cell(row=i, column=1, value=k_).font = Font(bold=True)
        ws.cell(row=i, column=2, value=v)
    ws.column_dimensions["A"].width = 30; ws.column_dimensions["B"].width = 25

    ws2 = wb.create_sheet("Monthly Sales"); ws2.append(["Month", "Sales"]); style_header(ws2, 2)
    for m in data["monthly"]: ws2.append([m["month"], m["sales"]])
    if data["monthly"]:
        ch = LineChart(); ch.title = "Monthly Sales Trend"
        ch.add_data(Reference(ws2, min_col=2, min_row=1, max_row=len(data["monthly"]) + 1), titles_from_data=True)
        ch.set_categories(Reference(ws2, min_col=1, min_row=2, max_row=len(data["monthly"]) + 1))
        ws2.add_chart(ch, "D2")

    ws3 = wb.create_sheet("Segmentation"); ws3.append(["Segment", "Customers"]); style_header(ws3, 2)
    for seg in data["segments"]: ws3.append([seg["name"], seg["count"]])
    if data["segments"]:
        pc = PieChart(); pc.title = "Customer Segments"
        pc.add_data(Reference(ws3, min_col=2, min_row=1, max_row=len(data["segments"]) + 1), titles_from_data=True)
        pc.set_categories(Reference(ws3, min_col=1, min_row=2, max_row=len(data["segments"]) + 1))
        ws3.add_chart(pc, "D2")

    ws4 = wb.create_sheet("Categories"); ws4.append(["Category", "Orders", "Sales"]); style_header(ws4, 3)
    for c in data["categories"]: ws4.append([c["category"], c["orders"], c["sales"]])
    if data["categories"]:
        bc = BarChart(); bc.title = "Sales by Category"
        bc.add_data(Reference(ws4, min_col=3, min_row=1, max_row=len(data["categories"]) + 1), titles_from_data=True)
        bc.set_categories(Reference(ws4, min_col=1, min_row=2, max_row=len(data["categories"]) + 1))
        ws4.add_chart(bc, "E2")

    ws5 = wb.create_sheet("Top Customers")
    ws5.append(["Name", "Email", "Orders", "Total Spent", "Segment"]); style_header(ws5, 5)
    for c in data["top_customers"]:
        ws5.append([c["name"], c["email"], c["orders"], c["total_spent"], c["segment"]])

    ws6 = wb.create_sheet("Recommendations"); ws6.append(["Business Recommendations"]); style_header(ws6, 1)
    for r in [
        f"Focus retention campaigns on {data['kpis']['high_risk_customers']} high-risk customers (90+ days inactive).",
        "Invest in inventory of top-performing categories.",
        "Reward Platinum / VIP segments with loyalty perks.",
        "Onboard new customers with welcome offers.",
    ]:
        ws6.append([r])
    ws6.column_dimensions["A"].width = 80

    buf = io.BytesIO(); wb.save(buf); buf.seek(0)
    log_activity(get_jwt_identity(), "report_excel", "")
    return send_file(buf, mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                     as_attachment=True,
                     download_name=f"buylytics_report_{datetime.now().strftime('%Y%m%d_%H%M')}.xlsx")


# ----- Seed default users on boot -----
def ensure_default_admin():
    s = SessionFactory()
    try:
        if not s.query(User).filter_by(email="admin@buylytics.com").first():
            s.add(User(name="Admin", email="admin@buylytics.com",
                       password_hash=hash_password("Admin@123"), role="admin"))
        if not s.query(User).filter_by(email="user@buylytics.com").first():
            s.add(User(name="Test User", email="user@buylytics.com",
                       password_hash=hash_password("User@123"), role="user"))
        s.commit()
    finally:
        s.close()


ensure_default_admin()

# ASGI-wrapped Flask app for supervisor's uvicorn (server:app)
app = WsgiToAsgi(flask_app)
