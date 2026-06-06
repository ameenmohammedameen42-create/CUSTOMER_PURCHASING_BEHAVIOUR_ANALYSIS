# Buylytics — Customer Analytics Dashboard (PRD)

## Original Problem Statement
Build a Customer Analytics Dashboard with Flask + SQLite backend and HTML/CSS/JS frontend, featuring JWT auth, customer management, ML predictions, reports, and admin panel.

## Architecture
- **Backend**: Flask 3.x wrapped with `asgiref.WsgiToAsgi` → exposed as `app` for supervisor's uvicorn on port 8001
- **Database**: SQLite at `/app/backend/customer_analytics.db` via SQLAlchemy ORM
- **Auth**: JWT (Flask-JWT-Extended), tokens stored in `localStorage`, header: `Authorization: Bearer <token>`
- **Frontend**: Vanilla HTML/CSS/JS + Chart.js (CDN) + FontAwesome, served from `/app/frontend/public/` by CRA dev server (port 3000)
- **ML**: scikit-learn (KMeans, RandomForest classifier/regressor, LinearRegression)
- **Reports**: ReportLab (PDF), OpenPyXL (Excel)

## Personas
- **Admin** — full access including user management & activity logs
- **Analyst/User** — dashboard, customers, predictions, reports

## Implemented (2026-02)
- Auth: register, login, logout, JWT token, role-based access ✅
- Dashboard: 4 KPIs, monthly sales line chart, age distribution bar, category doughnut, top products, recent customers ✅
- Customers: list/search/filter/segment, add/edit/delete CRUD with modal ✅
- ML: KMeans Customer Segmentation, RandomForest Churn (with risk tiers), RandomForest CLV (with tiers Platinum→Bronze), LinearRegression sales forecast (3 months) ✅
- Reports: multi-section PDF (executive summary, charts, segmentation, categories, top customers, recommendations) + Excel (6 sheets with embedded line/pie/bar charts) ✅
- Admin: user management, role toggle, activity logs, system stats ✅
- Seed: 150 customers / 750 orders / 50 products / 2 users (admin@buylytics.com / Admin@123, user@buylytics.com / User@123) ✅
- Testing: 18/18 backend pytest pass + all critical frontend e2e flows pass ✅

## Backlog (Not implemented yet)
- P1: Email-based password reset
- P1: Customer detail page with order history timeline
- P1: Customer import (CSV upload)
- P2: Real-time dashboard auto-refresh (websockets)
- P2: Segment-specific email campaigns
- P2: Dark mode toggle
- P2: Sortable / paginated customers table for large datasets
- P3: Multi-tenant workspaces

## Next tasks
- If user wants more depth: add CSV import, customer detail page, password reset flow.
- Consider deploying via deployment_agent when user is ready.
