"""ML predictions: segmentation, churn, CLV, sales forecast."""
from datetime import datetime, timezone

import numpy as np
from flask import Blueprint, request
from flask_jwt_extended import jwt_required, get_jwt_identity
from sqlalchemy import func

from db import SessionLocal, Customer, Order
from utils import log_activity

bp = Blueprint("ml", __name__)


def _build_features(s):
    customers = s.query(Customer).all()
    totals = dict(s.query(Order.customer_id, func.sum(Order.amount)).group_by(Order.customer_id).all())
    counts = dict(s.query(Order.customer_id, func.count(Order.id)).group_by(Order.customer_id).all())
    last_dates = dict(s.query(Order.customer_id, func.max(Order.order_date)).group_by(Order.customer_id).all())
    now = datetime.now(timezone.utc)
    feats = []
    for c in customers:
        total = float(totals.get(c.id, 0.0))
        cnt = int(counts.get(c.id, 0))
        last = last_dates.get(c.id)
        if isinstance(last, str):
            try: last = datetime.fromisoformat(last)
            except Exception: last = None
        if last and last.tzinfo is None:
            last = last.replace(tzinfo=timezone.utc)
        recency = (now - last).days if last else 365
        feats.append({
            "customer": c, "total_spent": total, "orders": cnt,
            "recency_days": int(recency), "avg_order": total / cnt if cnt else 0.0,
            "age": c.age or 30,
        })
    return feats


@bp.post("/segmentation")
@jwt_required()
def segmentation():
    from sklearn.cluster import KMeans
    from sklearn.preprocessing import StandardScaler
    s = SessionLocal()
    feats = _build_features(s)
    if len(feats) < 5: return {"msg": "not enough data"}, 400
    X = np.array([[f["total_spent"], f["orders"], f["recency_days"], f["avg_order"]] for f in feats])
    Xs = StandardScaler().fit_transform(X)
    k = min(4, len(feats))
    km = KMeans(n_clusters=k, n_init=10, random_state=42).fit(Xs)
    labels = km.labels_
    cluster_avg = {}
    for i, lbl in enumerate(labels):
        cluster_avg.setdefault(lbl, []).append(feats[i]["total_spent"])
    ordered = sorted(cluster_avg.items(), key=lambda x: -sum(x[1]) / len(x[1]))
    names = ["VIP", "Loyal", "Regular", "At Risk"]
    name_map = {lbl: names[i] if i < len(names) else f"Segment {i+1}" for i, (lbl, _) in enumerate(ordered)}
    counts = {}
    for i, f in enumerate(feats):
        seg = name_map[labels[i]]; f["customer"].segment = seg
        counts[seg] = counts.get(seg, 0) + 1
    s.commit()
    log_activity(get_jwt_identity(), "ml_segmentation", f"k={k}")
    return {"segments": [{"name": k_, "count": v} for k_, v in counts.items()], "total": len(feats)}


@bp.post("/churn")
@jwt_required()
def churn():
    from sklearn.ensemble import RandomForestClassifier
    s = SessionLocal()
    feats = _build_features(s)
    if len(feats) < 10: return {"msg": "not enough data"}, 400
    X = np.array([[f["total_spent"], f["orders"], f["recency_days"], f["avg_order"], f["age"]] for f in feats])
    y = np.array([1 if (f["recency_days"] > 90 or f["orders"] == 0) else 0 for f in feats])
    if len(set(y)) < 2:
        proba = [0.5] * len(feats)
    else:
        proba = RandomForestClassifier(n_estimators=80, random_state=42).fit(X, y).predict_proba(X)[:, 1].tolist()
    results = []
    for f, p in zip(feats, proba):
        results.append({
            "customer_id": f["customer"].id, "name": f["customer"].name, "email": f["customer"].email,
            "churn_probability": round(float(p), 3),
            "risk": "High" if p > 0.7 else "Medium" if p > 0.4 else "Low",
            "recency_days": f["recency_days"], "orders": f["orders"],
        })
    results.sort(key=lambda r: -r["churn_probability"])
    high = sum(1 for r in results if r["risk"] == "High")
    medium = sum(1 for r in results if r["risk"] == "Medium")
    log_activity(get_jwt_identity(), "ml_churn", "")
    return {"summary": {"high": high, "medium": medium, "low": len(results) - high - medium, "total": len(results)},
            "top_risk": results[:25], "all": results}


@bp.post("/clv")
@jwt_required()
def clv():
    from sklearn.ensemble import RandomForestRegressor
    s = SessionLocal()
    feats = _build_features(s)
    if len(feats) < 10: return {"msg": "not enough data"}, 400
    X = np.array([[f["orders"], f["recency_days"], f["avg_order"], f["age"]] for f in feats])
    y = np.array([f["total_spent"] for f in feats])
    predicted = RandomForestRegressor(n_estimators=100, random_state=42).fit(X, y).predict(X)
    results = []
    for f, p in zip(feats, predicted):
        boost = 1 + min(f["orders"] / 10, 1.5)
        clv_value = float(p) * boost
        results.append({
            "customer_id": f["customer"].id, "name": f["customer"].name, "email": f["customer"].email,
            "historical": round(f["total_spent"], 2), "predicted_clv": round(clv_value, 2),
            "tier": "Platinum" if clv_value > 5000 else "Gold" if clv_value > 2000 else "Silver" if clv_value > 500 else "Bronze",
        })
    results.sort(key=lambda r: -r["predicted_clv"])
    tiers = {}
    for r in results:
        tiers[r["tier"]] = tiers.get(r["tier"], 0) + 1
    log_activity(get_jwt_identity(), "ml_clv", "")
    return {"tiers": [{"name": name, "count": count} for name, count in tiers.items()],
            "top_customers": results[:25], "all": results}


@bp.post("/purchase-prediction")
@jwt_required()
def purchase_prediction():
    from sklearn.linear_model import LinearRegression
    s = SessionLocal()
    rows = s.query(func.strftime("%Y-%m", Order.order_date).label("ym"),
                   func.sum(Order.amount)).group_by("ym").order_by("ym").all()
    if len(rows) < 3: return {"msg": "not enough history"}, 400
    months = [r[0] for r in rows]
    sales = [float(r[1] or 0) for r in rows]
    X = np.arange(len(sales)).reshape(-1, 1)
    model = LinearRegression().fit(X, np.array(sales))
    fX = np.arange(len(sales), len(sales) + 3).reshape(-1, 1)
    pred = model.predict(fX).tolist()
    last = datetime.strptime(months[-1], "%Y-%m")
    future_labels = []
    for i in range(1, 4):
        y_, m_ = last.year, last.month + i
        while m_ > 12:
            m_ -= 12; y_ += 1
        future_labels.append(f"{y_:04d}-{m_:02d}")
    log_activity(get_jwt_identity(), "ml_purchase_prediction", "")
    return {
        "history": [{"month": m, "sales": round(v, 2)} for m, v in zip(months, sales)],
        "forecast": [{"month": m, "sales": round(max(v, 0), 2)} for m, v in zip(future_labels, pred)],
    }
