"""Seed Buylytics database with realistic demo data."""
import random
from datetime import datetime, timedelta, timezone
from faker import Faker

from server import (
    SessionLocal, User, Customer, Product, Order, hash_password
)

fake = Faker()
random.seed(42)
Faker.seed(42)

CATEGORIES = ["Electronics", "Apparel", "Home & Kitchen", "Beauty", "Sports",
              "Books", "Toys", "Grocery", "Health", "Office"]
PRODUCT_TEMPLATES = {
    "Electronics": ["Headphones", "Smart Watch", "Bluetooth Speaker", "Laptop Stand", "Wireless Mouse"],
    "Apparel": ["Cotton T-Shirt", "Denim Jeans", "Hoodie", "Sneakers", "Cap"],
    "Home & Kitchen": ["Coffee Maker", "Air Fryer", "Cookware Set", "Bedding", "Vacuum Cleaner"],
    "Beauty": ["Face Serum", "Shampoo", "Perfume", "Lipstick", "Sunscreen"],
    "Sports": ["Yoga Mat", "Dumbbells", "Football", "Tennis Racket", "Cycling Helmet"],
    "Books": ["Novel", "Cookbook", "Biography", "Self-help", "Sci-fi"],
    "Toys": ["Building Blocks", "Action Figure", "Puzzle", "Board Game", "RC Car"],
    "Grocery": ["Olive Oil", "Pasta", "Coffee Beans", "Granola", "Honey"],
    "Health": ["Multivitamins", "Protein Powder", "First Aid Kit", "Thermometer", "Massager"],
    "Office": ["Notebook", "Pen Set", "Desk Organizer", "Printer Paper", "Stapler"],
}

CITIES = [("New York", "USA"), ("Los Angeles", "USA"), ("London", "UK"),
          ("Paris", "France"), ("Berlin", "Germany"), ("Tokyo", "Japan"),
          ("Sydney", "Australia"), ("Toronto", "Canada"), ("Mumbai", "India"),
          ("Singapore", "Singapore"), ("Dubai", "UAE"), ("Sao Paulo", "Brazil")]


def seed():
    s = SessionLocal()
    # Wipe (idempotent)
    s.query(Order).delete()
    s.query(Customer).delete()
    s.query(Product).delete()
    # keep users; just ensure required users exist
    if not s.query(User).filter_by(email="admin@buylytics.com").first():
        s.add(User(name="Admin", email="admin@buylytics.com",
                   password_hash=hash_password("Admin@123"), role="admin"))
    if not s.query(User).filter_by(email="user@buylytics.com").first():
        s.add(User(name="Test User", email="user@buylytics.com",
                   password_hash=hash_password("User@123"), role="user"))
    s.commit()

    # Products - 50
    products = []
    pid = 0
    while pid < 50:
        cat = random.choice(CATEGORIES)
        name = f"{random.choice(PRODUCT_TEMPLATES[cat])} {fake.word().title()}"
        price = round(random.uniform(8.99, 899.99), 2)
        p = Product(name=name, category=cat, price=price, stock=random.randint(10, 500))
        s.add(p); products.append(p); pid += 1
    s.commit()
    print(f"Seeded {len(products)} products")

    # Customers - 150
    customers = []
    for i in range(150):
        city, country = random.choice(CITIES)
        first = fake.first_name(); last = fake.last_name()
        email = f"{first.lower()}.{last.lower()}{i}@buylytics.io"
        c = Customer(
            name=f"{first} {last}", email=email, phone=fake.phone_number()[:20],
            age=random.randint(18, 70), gender=random.choice(["Male", "Female", "Other"]),
            city=city, country=country,
            created_at=fake.date_time_between(start_date="-2y", end_date="now", tzinfo=timezone.utc),
        )
        s.add(c); customers.append(c)
    s.commit()
    print(f"Seeded {len(customers)} customers")

    # Orders - 750 distributed with realistic patterns
    # Some customers are VIPs (many orders), some are inactive (few/none)
    weights = []
    for _ in customers:
        r = random.random()
        if r < 0.1: weights.append(15)      # VIP
        elif r < 0.3: weights.append(8)     # loyal
        elif r < 0.7: weights.append(4)     # regular
        elif r < 0.9: weights.append(1)     # new/low
        else: weights.append(0.2)           # at-risk
    order_count = 0
    target = 750
    while order_count < target:
        cust = random.choices(customers, weights=weights, k=1)[0]
        prod = random.choice(products)
        qty = random.randint(1, 4)
        # bias date toward recent for active, old for at-risk
        idx = customers.index(cust)
        if weights[idx] >= 8:
            order_date = fake.date_time_between(start_date="-6M", end_date="now", tzinfo=timezone.utc)
        elif weights[idx] >= 4:
            order_date = fake.date_time_between(start_date="-1y", end_date="now", tzinfo=timezone.utc)
        else:
            order_date = fake.date_time_between(start_date="-2y", end_date="-3M", tzinfo=timezone.utc)
        amount = round(prod.price * qty * random.uniform(0.85, 1.0), 2)
        o = Order(customer_id=cust.id, product_id=prod.id, quantity=qty,
                  amount=amount, order_date=order_date,
                  status=random.choices(["completed", "pending", "refunded"],
                                        weights=[90, 7, 3])[0])
        s.add(o); order_count += 1
        if order_count % 200 == 0:
            s.commit()
    s.commit()
    print(f"Seeded {order_count} orders")

    print("\nSummary:")
    print(f"  Users: {s.query(User).count()}")
    print(f"  Customers: {s.query(Customer).count()}")
    print(f"  Products: {s.query(Product).count()}")
    print(f"  Orders: {s.query(Order).count()}")
    s.close()


if __name__ == "__main__":
    seed()
