"""One trusted checkout per purchase. Never accept a session or order from the shopper."""
from contextlib import contextmanager, closing
from dataclasses import replace
import json
import sqlite3

from flight_mcp.purchase_guard import Decision
from second121.transactions import Absent, Closed, Paid, Order
from second121.approvals import ApprovedPurchase
from shopper import terms, require, TERMS
from store import read_store


@contextmanager
def ledger(folder):
    # A missing store must not silently become an empty source of authority.
    uri = (folder / 'permits.sqlite').as_uri() + '?mode=rw'
    with closing(sqlite3.connect(uri, uri=True, timeout=10)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute('BEGIN IMMEDIATE')
        yield db


def provision(folder):
    with closing(sqlite3.connect(folder / 'permits.sqlite')) as db, db:
        db.executescript("""
        CREATE TABLE permits(
            cart INTEGER PRIMARY KEY, code TEXT UNIQUE NOT NULL, customer INTEGER NOT NULL,
            buyer TEXT NOT NULL, purchase TEXT NOT NULL, sku TEXT NOT NULL,
            cents INTEGER NOT NULL, currency TEXT NOT NULL, terms TEXT NOT NULL,
            shipping INTEGER NOT NULL, first_ref TEXT UNIQUE NOT NULL, next_ref TEXT UNIQUE,
            generation INTEGER NOT NULL CHECK(generation IN (1,2)),
            state TEXT NOT NULL CHECK(state IN ('ready','closed','claimed')),
            UNIQUE(buyer,purchase));
        CREATE TABLE history(seq INTEGER PRIMARY KEY, cart INTEGER, event TEXT, generation INTEGER);
        CREATE TABLE sessions(cart INTEGER PRIMARY KEY, token TEXT NOT NULL);
        CREATE TABLE renewals(event TEXT PRIMARY KEY, action TEXT NOT NULL, cart INTEGER UNIQUE,
            buyer TEXT NOT NULL, purchase TEXT NOT NULL, sku TEXT NOT NULL,
            cents INTEGER NOT NULL, currency TEXT NOT NULL, terms TEXT NOT NULL);
        """)


def notice(db, cart, event, generation):
    db.execute('INSERT INTO history(cart,event,generation) VALUES(?,?,?)',(cart,event,generation))


def exact(row):
    return Order(row['buyer'],row['purchase'],row['sku'],row['cents'],row['currency'],row['terms'])


def inspect(folder, cart, code, order):
    """Read the actual merchant cart, including delivery method, lines and payment."""
    with read_store(folder) as db:
        rows=db.execute("""
        SELECT o.state,o.active,o."currencyCode",o."subTotalWithTax",o."shippingWithTax",
            v.sku,l.quantity,l."orderPlacedQuantity",p.state,p.amount,p.metadata,p.method,
            c.id,sm.id,sm.code,o."orderPlacedAt" IS NOT NULL
        FROM "order" o
        JOIN customer c ON c.id=o."customerId"
        JOIN order_line l ON l."orderId"=o.id
        JOIN product_variant v ON v.id=l."productVariantId"
        JOIN shipping_line sl ON sl."orderId"=o.id
        JOIN shipping_method sm ON sm.id=sl."shippingMethodId"
        LEFT JOIN payment p ON p."orderId"=o.id
        WHERE o.id=%s AND o.code=%s AND c."emailAddress"=%s""",
           (cart,code,order.buyer+'@example.invalid')).fetchall()
    if len(rows)!=1:
        return None
    state,active,currency,total,shipping,sku,quantity,placed,paid,amount,meta,method,cid,sid,ship,dated=rows[0]
    if (currency,total,shipping,sku,quantity,ship,order.terms)!=(
            order.currency,order.cents,0,order.item,1,'pickup',TERMS):
        return None
    if (state,active,placed,paid,dated)==('ArrangingPayment',True,0,None,False):
        return cid,sid,None
    if (state,active,placed,paid,amount,method,dated)==('PaymentSettled',False,1,'Settled',total,'simulated',True):
        return cid,sid,json.loads(meta) if isinstance(meta,str) else meta
    return None


def register(folder,req,ready,token):
    o=req.order
    cart=int(ready['id'])
    snapshot=inspect(folder,cart,ready['code'],o)
    require(snapshot is not None and snapshot[2] is None and token,'Unexpected original cart')
    with ledger(folder) as db:
        db.execute("""INSERT INTO permits VALUES (?,?,?,?,?,?,?,?,?,?,?,NULL,1,'ready')""",
            (cart,ready['code'],snapshot[0],o.buyer,o.purchase,o.item,o.cents,o.currency,o.terms,
             snapshot[1],req.reference))
        # Local test secret in a private temporary directory only, never exported.
        db.execute('INSERT INTO sessions VALUES(?,?)',(cart,token))
        notice(db,cart,'opened',1)


def lookup(folder,req):
    with ledger(folder) as db:
        row=db.execute('SELECT * FROM permits WHERE first_ref=? OR next_ref=?',
                       (req.reference,req.reference)).fetchone()
    if not row or exact(row)!=req.order:
        return None
    first=row['first_ref']==req.reference
    if first and (row['generation']==2 or row['state']=='closed'):
        return Closed(req.reference)
    found=inspect(folder,row['cart'],row['code'],req.order)
    if not found or found[:2]!=(row['customer'],row['shipping']):
        return None
    if found[2] is None:
        return Absent(req.reference)
    if (row['state']=='claimed' and found[2]==dict(attempt=req.reference,purchase=req.order.purchase)):
        return Paid(req.reference,req.order,str(row['cart']))
    return None


def close_unspent(folder,req):
    """Only invoked after matching an unpaid cart. The merchant also uses this lock."""
    with ledger(folder) as db:
        row=db.execute('SELECT * FROM permits WHERE first_ref=?',(req.reference,)).fetchone()
        if not row or exact(row)!=req.order:
            return None
        if row['generation']==2 or row['state']=='closed':
            return Closed(req.reference)
        if db.execute("""UPDATE permits SET state='closed' WHERE cart=? AND
                      generation=1 AND state='ready'""",(row['cart'],)).rowcount==1:
            notice(db,row['cart'],'closed',1)
            return Closed(req.reference)
        # The payment handler already won. A missing receipt cannot disprove settlement.
        notice(db,row['cart'],'too_late',1)
        return None


def record_renewal(folder,bound,event,order):
    """Host only. Represents a *new* buyer decision after permanent closure."""
    if type(event) is not str or not event.strip() or event==bound.action:
        return False
    if type(order) is not Order or bound._order()!=order:
        return False
    with ledger(folder) as db:
        row=db.execute("""SELECT * FROM permits WHERE buyer=? AND purchase=?
                         AND generation=1 AND state='closed'""",(order.buyer,order.purchase)).fetchone()
        if not row or exact(row)!=order:
            return False
        values=(event,bound.action,row['cart'],order.buyer,order.purchase,order.item,order.cents,
                order.currency,order.terms)
        saved=db.execute('INSERT OR IGNORE INTO renewals VALUES(?,?,?,?,?,?,?,?,?)',values)
        if saved.rowcount:
            notice(db,row['cart'],'approved_again',2)
        stored=db.execute('SELECT * FROM renewals WHERE event=?', (event,)).fetchone()
        return bool(stored and tuple(stored)==values)


def continue_purchase(folder,bound,event):
    """Expose to a trusted controller only. Normal lookup never places an order."""
    order=bound._order()
    if not order:
        return Decision('blocked')
    with ledger(folder) as db:
        renewal=db.execute('SELECT * FROM renewals WHERE event=? AND action=?',
                           (event,bound.action)).fetchone()
    if not renewal or exact(renewal)!=order:
        return Decision('blocked')
    return bound.adapter.recover(order,reapprove=lambda:exact(renewal))


def reopen(folder,req,action,event):
    """One new permission for the SAME cart. No second cart can be opened here."""
    o=req.order
    with ledger(folder) as db:
        row=db.execute("""SELECT p.*,s.token FROM permits p JOIN sessions s USING(cart)
                       JOIN renewals r USING(cart) WHERE r.event=? AND r.action=?
                       AND p.generation=1 AND p.state='closed'""",(event,action)).fetchone()
        if not row or exact(row)!=o or row['first_ref']==req.reference:
            return None
    if inspect(folder,row['cart'],row['code'],o)!=(row['customer'],row['shipping'],None):
        return None
    with ledger(folder) as db:
        updated=db.execute("""UPDATE permits SET generation=2, state='ready', next_ref=?
            WHERE cart=? AND first_ref=? AND generation=1 AND state='closed' AND next_ref IS NULL""",
            (req.reference,row['cart'],row['first_ref']))
        if updated.rowcount!=1:
            return None
        notice(db,row['cart'],'reopened',2)
    return row['token'],dict(id=str(row['cart']),code=row['code'])
