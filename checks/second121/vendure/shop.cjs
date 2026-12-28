// Ephemeral guest storefront. All order placement uses Vendure's own Shop API.
process.env.VENDURE_DISABLE_TELEMETRY = 'true'
process.env.CREATING_VENDURE_APP = 'true'
const fs = require('node:fs')
const path = require('node:path')
const { randomUUID } = require('node:crypto')
const {
  bootstrap, Populator, ChannelService, RequestContextService, CustomerService,
  LanguageCode, CurrencyCode, DefaultLogger, LogLevel
} = require('@vendure/core')
const { importProductsFromCsv } = require('@vendure/core/cli')
const protectedPayment = require('./permit.cjs')
const root = process.argv[2]
const data = {
  defaultLanguage: LanguageCode.en,
  defaultZone: 'Local',
  countries: [{code:'SE', name:'Sweden', zone:'Local'}],
  taxRates: [{name:'Test rate', percentage:0}],
  shippingMethods: [{name:'Pickup', price:0}],
  paymentMethods: [{
    name:'Simulated',
    handler:{code:protectedPayment.code, arguments:[]}
  }],
  collections: []
}

async function start() {
  const app = await bootstrap({
    apiOptions:{hostname:'127.0.0.1', port:0, shopApiPath:'shop-api', cors:false},
    authOptions:{tokenMethod:'bearer', superadminCredentials:{identifier:randomUUID(),password:randomUUID()},
                 cookieOptions:{secret:randomUUID()}},
    logger:new DefaultLogger({level:LogLevel.Error}),
    dbConnectionOptions:{type:'postgres',host:root,port:5432,username:'postgres',
                         database:'postgres',synchronize:true,logging:false},
    paymentOptions:{paymentMethodHandlers:[protectedPayment]},
  })
  const populator=app.get(Populator)
  await populator.populateInitialData(data)
  const channels = app.get(ChannelService)
  const ctx=await app.get(RequestContextService).create({apiType:'admin'})
  const channel=await channels.getDefaultChannel()
  const changed=await channels.update(ctx,{id:channel.id, defaultCurrencyCode:CurrencyCode.EUR,
                                          availableCurrencyCodes:[CurrencyCode.EUR]})
  if(changed.errorCode)throw new Error(changed.errorCode)
  const imported=await importProductsFromCsv(app,path.join(__dirname,'catalogue.csv'),LanguageCode.en)
  if(imported.errors?.length || imported.imported !== 1)throw new Error(JSON.stringify(imported))
  // Pre-existing guest accounts avoid measuring simultaneous email registration.
  const buyers=JSON.parse(fs.readFileSync(path.join(root,'buyers.json'),'utf8'))
  for (const id of buyers) {
    const customer=await app.get(CustomerService).createOrUpdate(ctx,{
      emailAddress:id+'@example.invalid', firstName:'Demo', lastName:'Shopper'
    })
    if (!customer.id) throw new Error('Failed to seed a guest')
  }
  // Observe only the timing of the final test mutations. No request bodies,
  // session secrets or shopper details are recorded. The separate test latches are inside the payment handler.
  const log = path.join(root,'windows.jsonl')
  app.getHttpServer().on('request',(req,res)=>{
    const label=req.headers['x-replay-worker']
    if (typeof label !== 'string' || !/^[a-z0-9_-]+$/.test(label)) return
    const start=process.hrtime.bigint()
    res.once('finish',()=>fs.appendFileSync(log,JSON.stringify({
      label, start:String(start), end:String(process.hrtime.bigint()), status:res.statusCode
    })+'\n'))
  })
  const socket=app.getHttpServer().address()
  if(socket.address!=='127.0.0.1')throw new Error('Expected only the local Shop API')
  fs.writeFileSync(path.join(root,'port.tmp'),String(socket.port))
  fs.renameSync(path.join(root,'port.tmp'),path.join(root,'port'))
  process.once('SIGTERM',async()=>{await app.close();process.exit(0)})
}
start().catch(e=>{console.error(e.message);process.exit(1)})
