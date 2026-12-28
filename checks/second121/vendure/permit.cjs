// The only configured payment method. One-way permissions live outside
// Vendure's transaction so a rollback can never make a spent permit reusable.
const {PaymentMethodHandler, dummyPaymentHandler, LanguageCode, UserInputError} = require('@vendure/core')
const {DatabaseSync} = require('node:sqlite')
const {setTimeout: delay} = require('node:timers/promises')
const fs = require('node:fs')
const path = require('node:path')
const root = process.argv[2]
const open = () => {
  const db=new DatabaseSync(path.join(root,'permits.sqlite'),{open:true})
  db.exec('PRAGMA busy_timeout=10000')
  return db
}
// Test rendezvous, outside any permit transaction. These pause points
// make either side of the same race repeatable without guessing a timeout.
async function pause(id,at) {
  const base=path.join(root,String(id)+'-'+at)
  if (!fs.existsSync(base+'.arm')) return
  fs.writeFileSync(base+'.held','')
  for(let n=0;n<1500;n++){
    if(fs.existsSync(base+'.release')) return
    await delay(10)
  }
  throw new Error('Unreleased local test latch')
}
function claim(order,amount,metadata) {
  const db=open()
  try {
    db.exec('BEGIN IMMEDIATE')
    const r=db.prepare('SELECT * FROM permits WHERE cart=?').get(Number(order.id))
    const generation = r && metadata.attempt===r.first_ref ? 1 :
        r && r.next_ref && metadata.attempt===r.next_ref ? 2 : 0
    const l=order.lines[0]
    const exact = r && generation && order.code===r.code && order.active &&
      order.state==='ArrangingPayment' && order.customer?.emailAddress===r.buyer+'@example.invalid' &&
      Number(order.customer.id)===r.customer && order.currencyCode===r.currency &&
      amount===r.cents && order.totalWithTax===r.cents && order.shippingWithTax===0 &&
      order.shippingLines.length===1 && Number(order.shippingLines[0].shippingMethodId)===r.shipping &&
      order.lines.length===1 && l.quantity===1 && l.productVariant.sku===r.sku &&
      !order.payments.length && metadata.purchase===r.purchase &&
      Object.keys(metadata).sort().join(',')==='attempt,purchase'
    const allowed = exact && db.prepare(
      "UPDATE permits SET state='claimed' WHERE cart=? AND generation=? AND state='ready'"
    ).run(r.cart,generation).changes===1
    db.prepare('INSERT INTO history(cart,event,generation) VALUES(?,?,?)')
      .run(Number(order.id),allowed?'admitted':'refused',generation)
    db.exec('COMMIT')
    return Boolean(allowed)
  } finally {db.close()}
}
module.exports=new PaymentMethodHandler({
  code:'single-payment', description:[{languageCode:LanguageCode.en,value:'One payment for each approved cart'}],
  args:{},
  async createPayment(ctx,order,amount,args,metadata,method) {
    await pause(order.id,'before')
    if(!claim(order,amount,metadata)) throw new UserInputError('This attempt has no payment permission')
    await pause(order.id,'after')
    return dummyPaymentHandler.createPayment(ctx,order,amount,
      [{name:'automaticSettle',value:'true'}],metadata,method)
  },
  async settlePayment(){throw new Error('Automatic settlement only')}
})
