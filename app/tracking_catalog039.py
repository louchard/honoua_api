"""039 selection refers to the producer's existing 030 catalogue."""

import json
import unicodedata
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import select, text

from app.models.tracking_mvp import TrackingEvent
from app.models.tracking_mvp import TrackingFamily as Family
from app.models.tracking_mvp import TrackingProduct as Product


def key(label):
    return " ".join(unicodedata.normalize("NFKC", label).casefold().split())


def validate_selection(items, role, *, complete):
    if role != "producer" and items:
        raise HTTPException(403, "Catalogue réservé au producteur")
    if role == "producer" and complete and not items:
        raise HTTPException(422, "Catalogue requis")
    paths = set()
    categories = {}
    for item in items:
        fam, cat = key(item.family), key(item.category)
        path = (fam, key(item.product))
        if path in paths or categories.setdefault(fam, cat) != cat:
            raise HTTPException(409, "Doublon ou famille ambiguë")
        paths.add(path)


def index(rows, make_key):
    result = {}
    for row in rows:
        k = make_key(row)
        if k in result:
            result[k] = None
        else:
            result[k] = row
    return result


def event(db, owner, kind, row, **refs):
    db.add(
        TrackingEvent(
            id=str(uuid4()),
            event_type=kind.upper() + "_CREATED",
            aggregate_type=kind,
            aggregate_id=row.id,
            actor_partner_id=owner,
            idempotency_key="039/" + kind + "/" + row.id,
            payload_json=json.dumps(dict(name=row.name, **refs)),
        )
    )


def replace_selection(db, owner, items):
    """Called under the account lock. Never rename or delete 030 records."""
    categories = index(
        db.scalars(
            text("SELECT name FROM tracking_categories_030 WHERE owner_id=:o"),
            {"o": owner},
        ),
        key,
    )
    families = index(
        db.scalars(select(Family).where(Family.partner_id == owner)),
        lambda r: key(r.name),
    )
    products = index(
        db.scalars(
            select(Product)
            .join(Family, Family.id == Product.family_id)
            .where(Family.partner_id == owner)
        ),
        lambda r: (r.family_id, key(r.name)),
    )
    db.execute(
        text("DELETE FROM tracking_039.selection WHERE account_id=:o"), {"o": owner}
    )
    rows = []
    for position, item in enumerate(items):
        cat, fam = key(item.category), key(item.family)
        if cat not in categories:
            db.execute(
                text(
                    "INSERT INTO tracking_categories_030(id,owner_id,name) VALUES(:i,:o,:n)"
                ),
                {"i": str(uuid4()), "o": owner, "n": item.category},
            )
            categories[cat] = item.category
        category = categories[cat]
        if category is None:
            raise HTTPException(409, "Catégorie ambiguë")
        if fam not in families:
            f = Family(
                id=str(uuid4()), name=item.family, category=category, partner_id=owner
            )
            db.add(f)
            event(db, owner, "family", f, family_id=f.id)
            families[fam] = f
        f = families[fam]
        if f is None or key(f.category or "") != cat:
            raise HTTPException(409, "Famille existante à vérifier")
        pid = (f.id, key(item.product))
        if pid not in products:
            p = Product(id=str(uuid4()), family_id=f.id, name=item.product)
            db.add(p)
            event(db, owner, "product", p, product_id=p.id, family_id=f.id)
            products[pid] = p
        p = products[pid]
        if p is None:
            raise HTTPException(409, "Produit ambigu")
        item.category, item.family, item.product = f.category, f.name, p.name
        attrs = item.model_dump(exclude={"category", "family", "product"})
        rows.append(dict(o=owner, p=p.id, pos=position, attrs=json.dumps(attrs)))
    db.flush()
    if rows:
        db.execute(
            text("""INSERT INTO tracking_039.selection(account_id,product_id,position,attributes)
        VALUES(:o,:p,:pos,cast(:attrs AS jsonb))"""),
            rows,
        )


def read_selection(db, owner):
    rows = db.execute(
        text("""SELECT f.category,f.name AS family,p.name AS product,s.attributes
        FROM tracking_039.selection s JOIN tracking_products p ON p.id=s.product_id
        JOIN tracking_families f ON f.id=p.family_id
        WHERE s.account_id=:o AND f.partner_id=:o ORDER BY s.position"""),
        {"o": owner},
    )
    return [
        dict(
            category=row.category,
            family=row.family,
            product=row.product,
            **row.attributes,
        )
        for row in rows
    ]
