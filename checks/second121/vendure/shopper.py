"""One fresh anonymous Shop API session per submitted order. Loopback only."""
from http.client import HTTPConnection
import json

from second121.transactions import Order

SKU = "S121-STUDIO"
PRICE = 18000
TERMS = "one-pair-pickup"
FIELDS = """id code state active currencyCode totalWithTax shippingWithTax
        lines {quantity linePriceWithTax productVariant {sku}}"""


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def terms(buyer, purchase):
    return Order(buyer, purchase, SKU, PRICE, "EUR", TERMS)


class Basket:
    def __init__(self, path):
        self.port = int((path / "port").read_text())
        self.session = None

    def request(self, document, variables=None, *, label=None):
        headers = {"Content-Type": "application/json"}
        if self.session:
            headers["Authorization"] = "Bearer " + self.session
        if label:
            headers["x-replay-worker"] = label
        http = HTTPConnection("127.0.0.1", self.port, timeout=30)
        try:
            http.request("POST", "/shop-api", json.dumps({"query": document,
                         "variables": variables or {}}), headers=headers)
            response = http.getresponse()
            require(response.status == 200, f"Vendure returned HTTP {response.status}")
            self.session = response.getheader("vendure-auth-token") or self.session
            body = json.loads(response.read())
            if body.get("errors"):
                raise RuntimeError([e["message"] for e in body["errors"]])
            return body["data"]
        finally:
            http.close()

    def change(self, mutation, types="", variables=None, label=None):
        result = self.request("mutation Step" + types + "{ result:" + mutation +
                              "{ __typename ... on Order { " + FIELDS +
                              " } ... on ErrorResult {errorCode message}}}",
                              variables, label=label)["result"]
        if result.get("__typename") != "Order":
            raise RuntimeError((mutation.split("(")[0], result.get("errorCode"),result.get("message")))
        return result

    def prepare(self, order):
        require(order == terms(order.buyer, order.purchase), "Order outside the test catalogue")
        result = self.request('{ product(slug:"studio-headphones") {variants {id sku priceWithTax currencyCode}} }')
        variant, = result["product"]["variants"]
        require((variant["sku"], variant["priceWithTax"], variant["currencyCode"]) ==
                (order.item, order.cents, order.currency), "Catalogue changed")
        first = self.change("addItemToOrder(productVariantId:$id,quantity:1)",
                            "($id:ID!)", {"id":variant["id"]})
        require(self.session, "No Vendure guest session")
        self.change('setCustomerForOrder(input:{firstName:"Demo",lastName:"Shopper",emailAddress:$email})',
                    "($email:String!)", {"email":order.buyer+"@example.invalid"})
        self.change('setOrderShippingAddress(input:{streetLine1:"Test Street",city:"Test",postalCode:"00000",countryCode:"SE"})')
        methods = self.request("{eligibleShippingMethods {id code priceWithTax}}")["eligibleShippingMethods"]
        method, = methods
        require(method["code"] == "pickup" and method["priceWithTax"] == 0, "Pickup terms changed")
        self.change("setOrderShippingMethod(shippingMethodId:[$id])","($id:ID!)",{"id":method["id"]})
        ready = self.change('transitionOrderToState(state:"ArrangingPayment")')
        require(ready["state"] == "ArrangingPayment" and ready["active"], "Expected an unpaid cart")
        require(first["code"] == ready["code"] and first["id"] == ready["id"], "Order changed")
        self.check(ready, order)
        return ready

    @staticmethod
    def check(row, order):
        line, = row["lines"]
        require((row["totalWithTax"], row["currencyCode"], row["shippingWithTax"],
                 line["quantity"], line["linePriceWithTax"], line["productVariant"]["sku"]) ==
                (order.cents, order.currency, 0, 1, order.cents, order.item), "Order terms changed")

    def complete(self, req, ready, label):
        result = self.change('addPaymentToOrder(input:$p)',"($p:PaymentInput!)",
                             {"p":{"method":"simulated", "metadata":{
                                 "attempt":req.reference, "purchase":req.order.purchase}}},
                             label=label)
        self.check(result, req.order)
        require(not result["active"] and result["state"] == "PaymentSettled" and
                result["id"] == ready["id"] and result["code"] == ready["code"],
                "Unexpected shop response")
        return result
