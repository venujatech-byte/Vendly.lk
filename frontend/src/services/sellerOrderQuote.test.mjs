import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { registerHooks } from "node:module";
import { test } from "node:test";
import { transformWithOxc } from "vite";
import { sellerOrderWeightGrams, usableSellerCourierQuotes } from "./sellerOrderQuote.js";

const row = (weightGrams, quantity = 1) => ({ weightGrams, quantity });
test("parcel grams are exact integers; unknown is not zero", () => {
  assert.equal(sellerOrderWeightGrams([row(500, 2)]), 1000);
  assert.equal(sellerOrderWeightGrams([row(1001)]), 1001);
  assert.equal(sellerOrderWeightGrams([row(1001, 2), row(0)]), 2002);
  assert.equal(sellerOrderWeightGrams([row(0)]), 0);
  for (const value of [undefined, null, "1001", NaN, -1, 1.5, true, Infinity]) {
    assert.equal(sellerOrderWeightGrams([row(value), row(500)]), null);
  }
  for (const count of [0, -1, 2.5, "2", null]) assert.equal(sellerOrderWeightGrams([row(1001, count)]), null);
  assert.equal(sellerOrderWeightGrams([row(Number.MAX_SAFE_INTEGER), row(1)]), null);
});

const rate = (id, deliveryFeeMinor) => ({ courier: {id, name: id, averageDeliveryDays: 3}, deliveryFeeMinor });
test("genuine zero from the rate endpoint is usable; unknown or invalid fees are not", () => {
  const zero = rate("fixture-zero", 0);
  assert.deepEqual(usableSellerCourierQuotes([rate("bad", null), rate("bad", "0"), rate("bad", -1), rate("bad", 1.5), rate("", 17), zero]), [zero]);
  assert.deepEqual(usableSellerCourierQuotes({courier: "object-not-array"}), []);
});

// Exercise actual compiled AddOrderModal renderer, effects, and UI callbacks
// with fake hooks/services/clock. Do not send real requests or create records.
const component = new URL("../components/AddOrderModal.jsx", import.meta.url);
const { code } = await transformWithOxc(readFileSync(component,"utf8"), component.pathname, {jsx:{runtime:"automatic"}});
const names = {
  react: ["useState","useMemo","useEffect","useLayoutEffect","useRef"],
  "lucide-react": ["Clock","Upload","ChevronDown","CheckCircle2","CreditCard","Minus","Package","Plus","Search","ShoppingBag","Trash2","Truck","UserRound","X"],
  "../services/customerService": ["createCustomer","getCustomers"],
  "../services/productService": ["getProducts"],
  "../services/courierService": ["getCouriers","recommendCouriers"],
  "../services/orderService": ["createStaffOrder"],
  "../services/readCache": ["getReadCacheSession"],
  "./Motion": ["Reveal"],
};
const loader = registerHooks({
  resolve(specifier, context, next) {
    if (context.parentURL !== component.href) return next(specifier,context);
    if (Object.hasOwn(names,specifier) || ["./ModalShell","./OrderReceipt","./AddOrderModal.css","../firebase/firebase"].includes(specifier)) {
      return {url:`vendly-add-order-test:${specifier}`,shortCircuit:true};
    }
    if (specifier === "../services/sellerOrderQuote") return next(specifier+".js",context);
    return next(specifier,context);
  },
  load(url,context,next) {
    if (url===component.href) return {format:"module",source:code,shortCircuit:true};
    if (!url.startsWith("vendly-add-order-test:")) return next(url,context);
    const spec = url.slice("vendly-add-order-test:".length);
    const exports = names[spec];
    const source = spec === "../firebase/firebase"
      ? "export const auth = { get currentUser() { return globalThis.__vendlyAddOrderTest?.firebaseUser(); } };"
      : exports ? exports.map((n) => `export const ${n} = (...args) => globalThis.__vendlyAddOrderTest.${n}?.(...args);`).join("\n")
      : "export default function Placeholder() {}";
    return {format:"module",source,shortCircuit:true};
  },
});
const { default: AddOrderModal } = await import(component.href);
loader.deregister();

function defer() {
  let resolve, reject;
  const p = new Promise((yes,no)=>{resolve=yes;reject=no;});
  return {p,resolve,reject};
}
const flush = () => new Promise(setImmediate);
const address = { line1:"Synthetic line", city:"Colombo", district:"Colombo" };
const product = (id, weightGrams) => ({id,name:id,stock:9,weightGrams,
  weightKg: weightGrams ? weightGrams / 1000 : 0.600, images:[],
  sizes:[{id:`${id}-option`, sku:`${id}-option`, stock:9, sellingPrice:75.51}],
});
const fixtureProducts = [product("1kg Fixture",1000), product("1001g Fixture",1001), product("Unknown Fixture",undefined), product("Zero Fixture",0)];
const ownKeys = (a,b) => a?.length===b.length && b.every((value,i)=>Object.is(value,a[i]));
const allNodes = (value) => Array.isArray(value) ? value.flatMap(allNodes) : !value?.props ? []
  : [value,...allNodes(value.props.children)];
const words = (value) => Array.isArray(value) ? value.map(words).join("") : value?.props
  ? words(value.props.children) : String(typeof value === "string" || typeof value === "number" ? value : "");

function host(t, products = fixtureProducts, options = {}) {
  const saved = [], customerWrites = [], requested = [], created = [], file = [], checked = [];
  let actorUid = "fictional-seller", epoch = 0;
  const props = { isOpen:true, businessId:"fixture-shop", business:{}, onClose(){props.isOpen=false;},
    onCreated:(order)=>created.push(order), onCheckOrders(){checked.push(true);props.isOpen=false;} };
  let cursor = 0, pending = [], tree;
  const slots = [], timers = new Map();
  let timer = 0;
  const originalSetTimer = globalThis.setTimeout, originalClearTimer = globalThis.clearTimeout;
  const originalDocument = globalThis.document, originalReader = globalThis.FileReader;
  globalThis.document = {addEventListener(){},removeEventListener(){}};
  globalThis.FileReader = class {
    readAsDataURL(input) { file.push({input, finish:(result)=>{this.result=result;this.onload();}, fail:()=>this.onerror()}); }
  };
  const effect = (fn,deps) => {
    const index = cursor++;
    if (ownKeys(slots[index]?.deps,deps)) return;
    pending.push(()=>{
      slots[index]?.cleanup?.();
      slots[index]={deps,cleanup:fn()};
    });
  };
  const mocks = {
    useState(initial) {
      const index=cursor++;
      if (!(index in slots)) slots[index]=typeof initial==="function" ? initial() : initial;
      return [slots[index],(update)=>{ slots[index]=typeof update==="function" ? update(slots[index]) : update; }];
    },
    useMemo(run,deps) {
      const index=cursor++;
      if (!ownKeys(slots[index]?.deps,deps)) slots[index]={deps,value:run()};
      return slots[index].value;
    },
    useRef(current) { const index=cursor++; return slots[index] ??= {current}; },
    useLayoutEffect:effect, useEffect:effect,
    getCustomers:async()=>[
      {id:"fixture-customer",name:"Synthetic buyer",phoneNumber:"0700000000",defaultAddress:address},
      {id:"other-fixture-customer",name:"Second synthetic buyer",phoneNumber:"0700000001",
        defaultAddress:{...address,city:"Galle",district:"Galle"}},
    ],
    getProducts:async()=>products,
    getCouriers:async()=>[{id:"courier-a",status:"active"},{id:"courier-b",status:"active"}],
    recommendCouriers:(...args)=>{ const wait=defer(); requested.push({args,...wait}); return wait.p; },
    createCustomer:async(...args)=>{
      customerWrites.push(args);
      return options.createCustomer ? options.createCustomer(...args) : {id:"fixture-new-customer"};
    },
    firebaseUser:()=>({uid:actorUid}),
    getReadCacheSession:()=>epoch,
    createStaffOrder:async(...args)=>{
      saved.push(args);
      return options.createStaffOrder ? options.createStaffOrder(...args)
        : {order:{id:"fixture-local-order"},receiptStatus:"not-requested"};
    },
  };
  globalThis.__vendlyAddOrderTest = mocks;
  const render = () => {
    cursor=0; pending=[];
    tree=AddOrderModal(props);
    globalThis.setTimeout=(fn,ms)=>{
      assert.equal(ms,300);
      timers.set(++timer,fn);
      return timer;
    };
    globalThis.clearTimeout=(id)=>timers.delete(id);
    try { for (const run of pending) run(); }
    finally { globalThis.setTimeout=originalSetTimer;globalThis.clearTimeout=originalClearTimer; }
    return tree;
  };
  t.after(()=>{
    for (const s of slots) if (s?.cleanup) {
      globalThis.clearTimeout=(id)=>timers.delete(id);
      try{s.cleanup();} finally{globalThis.clearTimeout=originalClearTimer;}
    }
    globalThis.document=originalDocument;globalThis.FileReader=originalReader;
    delete globalThis.__vendlyAddOrderTest;
  });
  const find = (fn) => {
    const node = allNodes(tree).find(fn);
    assert.ok(node,"expected real component element");
    return node.props;
  };
  const button = (text) => find((n)=>n.type==="button" && words(n).includes(text));
  const clazz = (text) => find((n)=>n.props.className?.split(" ").includes(text));
  const chooseBuyer = (value) => {
    const select = find((n)=>n.type==="select" && words(n).includes("Search existing customer"));
    select.onChange({target:{value}});render();
  };
  const start = async(id="fixture-customer") => {
    render();await flush();render();chooseBuyer(id);
  };
  const add = (name) => {
    find((n)=>n.props.placeholder==="Search product name, SKU, or barcode...").onChange({target:{value:name}});
    render();button(name).onClick();render();button("Add to order").onClick();render();
  };
  const district = (value) => {
    find((n)=>n.props.name==="address.district").onChange({target:{name:"address.district",value}});render();
  };
  const tick = () => { const callbacks=[...timers.values()];timers.clear();callbacks.forEach((run)=>run()); };
  const submitForm = () => {
    clazz("order-dialog").onSubmit({preventDefault(){}});render();
  };
  const choosePayment = (label) => {
    const control = allNodes(tree).find((n)=>n.type==="label" && words(n).includes(label));
    allNodes(control).find((n)=>n.type==="input" && n.props.name==="payment").props.onChange();
    render();
  };
  const setAmount = (value) => {
    find((n)=>n.type==="input" && n.props.min==="0.01").onChange({target:{value}});render();
  };
  const attach = (name="seller-fixture-slip.jpg") => {
    find((n)=>n.props.type==="file").onChange({target:{files:[{name}]}});render();
  };
  const changeActor = (uid, newEpoch) => { actorUid=uid; epoch=newEpoch; };
  return {props,saved,customerWrites,requested,created,file,checked,render,start,add,district,tick,tree:()=>tree,
    find,button,clazz,submitForm,choosePayment,chooseBuyer,setAmount,attach,changeActor};
}

test("exact 1,001 g and multiplied quantity reach quote transport; a rate refusal cannot open or fake review", async (t)=>{
  const h=host(t);await h.start();h.add("1kg Fixture");h.tick();
  assert.deepEqual(h.requested[0].args,["fixture-shop",1000,"Colombo"]);
  h.requested[0].resolve([rate("courier-a",7127)]);await flush();h.render();
  assert.equal(h.button("Review & Checkout").disabled,false);
  h.clazz("order-dialog__btn-delete").onClick();h.render();h.add("1001g Fixture");
  assert.equal(h.button("Review & Checkout").disabled,true);
  h.tick();assert.deepEqual(h.requested[1].args,["fixture-shop",1001,"Colombo"]);
  h.requested[1].reject(new Error("Fictional quote unavailable"));await flush();h.render();
  assert.match(words(h.tree()),/Delivery quote unavailable/);
  assert.equal(h.button("Review & Checkout").disabled,true);
  h.submitForm();assert.doesNotMatch(words(h.tree()),/Quoted|LKR 0\.00/);
  assert.deepEqual(h.saved,[]);assert.deepEqual(h.customerWrites,[]);
  const quantity=allNodes(h.tree()).find((n)=>n.props.className==="order-dialog__quantity");
  allNodes(quantity).filter((n)=>n.type==="button")[1].props.onClick();h.render();h.tick();
  assert.deepEqual(h.requested[2].args,["fixture-shop",2002,"Colombo"]);
  h.requested[2].resolve([rate("courier-b",14045)]);await flush();h.render();h.submitForm();
  assert.match(words(h.tree()),/QuotedLKR 140\.45/);
  assert.equal(h.button("Create order").disabled,false);
});

test("late first A and late B cannot authorize a new same-weight A review", async (t)=>{
  const h=host(t);await h.start();h.add("1001g Fixture");h.tick();
  h.district("Kandy");h.tick();h.district("Colombo");h.tick();
  assert.deepEqual(h.requested.map((q)=>q.args.slice(1)),[[1001,"Colombo"],[1001,"Kandy"],[1001,"Colombo"]]);
  h.requested[0].resolve([rate("stale-a",7400)]);await flush();h.render();
  assert.equal(h.button("Review & Checkout").disabled,true);
  h.requested[2].resolve([rate("fresh-a",10586)]);await flush();h.render();
  h.requested[1].resolve([rate("stale-kandy",13915)]);await flush();h.render();h.submitForm();
  assert.match(words(h.tree()),/QuotedLKR 105\.86/);
  assert.doesNotMatch(words(h.tree()),/stale-kandy|LKR 139\.15/);
  assert.deepEqual(h.saved,[]);
});

test("payment context requires current quote; a true zero permits exactly the chosen courier", async (t)=>{
  const h=host(t);await h.start();h.add("1kg Fixture");h.tick();
  h.requested[0].resolve([rate("courier-a",7127)]);await flush();h.render();h.submitForm();
  const oldSubmit=h.button("Create order").onClick;
  h.choosePayment("To be paid");
  assert.equal(h.button("Create order").disabled,true);
  assert.doesNotMatch(words(h.tree()),/Quoted|LKR 0\.00/);
  await oldSubmit();assert.deepEqual(h.saved,[]);
  h.tick();h.requested[1].resolve([rate("courier-b",0)]);await flush();h.render();
  assert.match(words(h.tree()),/QuotedLKR 0\.00/);
  assert.equal(h.button("Create order").disabled,false);
  const submit=h.button("Create order").onClick;
  await Promise.all([submit(),submit()]);
  assert.equal(h.saved.length,1);
  assert.equal(h.saved[0][1].courierId,"courier-b");
  assert.equal(h.saved[0][1].paymentMethod,"paid");assert.equal(h.saved[0][1].paymentPending,true);
  assert.equal(h.created.length,1);
});

test("missing weight never quotes from display kg or another line; explicit zero is not missing", async (t)=>{
  const h=host(t);await h.start();h.add("Zero Fixture");h.tick();
  assert.deepEqual(h.requested,[]);
  h.add("1kg Fixture");h.tick();assert.deepEqual(h.requested[0].args,["fixture-shop",1000,"Colombo"]);
  h.requested[0].resolve([rate("courier-a",7127)]);await flush();h.render();
  assert.equal(h.button("Review & Checkout").disabled,false);
  h.add("Unknown Fixture");h.tick();assert.equal(h.requested.length,1);
  assert.equal(h.button("Review & Checkout").disabled,true);
  assert.match(words(h.tree()),/Item weight unavailable/);
});

test("a changed payment scope while reading a file never posts the old order", async(t)=>{
  const h=host(t);await h.start();h.add("1001g Fixture");h.tick();
  h.requested[0].resolve([rate("courier-a",10586)]);await flush();h.render();h.submitForm();
  h.choosePayment("Money already received");h.tick();
  h.requested[1].resolve([rate("courier-a",10586)]);await flush();h.render();
  h.setAmount("30.00");h.attach("synthetic-slip.png");
  const old=h.button("Create order").onClick();assert.equal(h.file.length,1);
  h.choosePayment("Cash on delivery");
  h.file[0].finish("data:image/png;base64,AA==");await old;
  assert.deepEqual(h.saved,[]);assert.deepEqual(h.customerWrites,[]);assert.deepEqual(h.created,[]);
});


test("a visible rate failure can be retried, and manual courier selection is bound to the refreshed basket", async (t)=>{
  const h=host(t);await h.start();h.add("1001g Fixture");h.tick();
  h.requested[0].reject(new Error("Fictional carrier timeout"));await flush();h.render();
  h.button("Retry rates").onClick();h.render();h.tick();
  h.requested[1].resolve([rate("courier-a",10586),rate("courier-b",11742)]);await flush();h.render();
  h.clazz("order-dialog__courier-chip").onClick();h.render();
  h.button("courier-b").onClick();h.render();h.submitForm();
  assert.match(words(h.tree()),/QuotedLKR 117\.42/);
  const oldSubmit=h.button("Create order").onClick;
  h.button("Back to items").onClick();h.render();
  const quantity=allNodes(h.tree()).find((n)=>n.props.className==="order-dialog__quantity");
  allNodes(quantity).filter((n)=>n.type==="button")[1].props.onClick();h.render();h.tick();
  await oldSubmit();assert.deepEqual(h.saved,[]);
  assert.equal(h.button("Review & Checkout").disabled,true);
  h.requested[2].resolve([rate("courier-a",14045),rate("courier-b",16214)]);await flush();h.render();h.submitForm();
  assert.match(words(h.tree()),/QuotedLKR 162\.14/);
  await h.button("Create order").onClick();
  assert.equal(h.saved.length,1);
  assert.equal(h.saved[0][1].courierId,"courier-b");
  assert.equal(h.saved[0][1].items[0].quantity,2);
});


const imageData = "data:image/jpeg;base64,/9j/SElTIFNZTlRIRVRJQyBGSUxF";
async function settleSellerRate(h, name="courier-a", fee=10586) {
  h.tick();h.requested.at(-1).resolve([rate(name,fee)]);await flush();h.render();
}
async function prepareReview(h) {
  await h.start();h.add("1001g Fixture");await settleSellerRate(h);h.submitForm();
}
async function choosePaid(h) {
  h.choosePayment("Money already received");await settleSellerRate(h);
}

test("Paid waits for explicitly valid positive cents; malformed, blank, zero, and over-total never create or read", async(t)=>{
  const h=host(t);await prepareReview(h);await choosePaid(h);h.attach();
  assert.equal(h.button("Create order").disabled,true);
  for (const amount of ["","0","0.00","-0.01","0.001","not money","1e2","99999","Infinity"]) {
    h.setAmount(amount);
    assert.equal(h.button("Create order").disabled,true);
    await h.button("Create order").onClick();
  }
  assert.deepEqual(h.saved,[]);assert.deepEqual(h.customerWrites,[]);assert.deepEqual(h.file,[]);
  assert.match(words(h.tree()),/Enter the amount received/);
  h.setAmount(".01");
  assert.equal(h.button("Create order").disabled,false);
  const save=h.button("Create order").onClick();
  h.file[0].finish(imageData);await save;
  assert.equal(h.saved.length,1);
  assert.equal(h.saved[0][1].paymentMethod,"deposit");
  assert.equal(h.saved[0][1].staffPaymentReview.receivedMinor,1);
  assert.equal("depositAmount" in h.saved[0][1],false);
  assert.equal(h.saved[0][1].receiptImage,imageData);
});

test("Paid in full sends only the current optional proof, without classifying an exact total as a deposit", async(t)=>{
  const h=host(t);await prepareReview(h);await choosePaid(h);h.attach("valid-paid-slip.jpg");
  h.button("Paid in full").onClick();h.render();
  assert.equal(h.button("Create order").disabled,false);
  const save=h.button("Create order").onClick();
  assert.equal(h.file[0].input.name,"valid-paid-slip.jpg");
  h.file[0].finish(imageData);await save;
  assert.equal(h.saved[0][1].paymentMethod,"paid");
  assert.equal(h.saved[0][1].staffPaymentReview.receivedMinor,h.saved[0][1].staffPaymentReview.totalMinor);
  assert.equal("depositAmount" in h.saved[0][1],false);
  assert.equal(h.saved[0][1].receiptImage,imageData);
});

for(const [label,method,pending] of [["Cash on delivery","cod",false],["To be paid","paid",true]]) {
  test(`switching away from Paid to ${label} discards the old image before any read or send`,async(t)=>{
    const h=host(t);await prepareReview(h);await choosePaid(h);
    h.setAmount("30.00");h.attach("different-payment-slip.jpg");
    h.choosePayment(label);await settleSellerRate(h);
    assert.equal(allNodes(h.tree()).some(n=>n.props.type==="file"),false);
    await h.button("Create order").onClick();
    assert.deepEqual(h.file,[]);
    const payload=h.saved[0][1];
    assert.equal(payload.paymentMethod,method);assert.equal(payload.paymentPending,pending);
    assert.equal(payload.depositAmount,0);
    assert.equal("receiptImage" in payload,false);
  });
}

test("selecting Paid again does not resurrect the old file; explicitly paid orders may omit proof",async(t)=>{
  const h=host(t);await prepareReview(h);await choosePaid(h);
  h.setAmount("30.00");h.attach("old-file.jpg");
  h.choosePayment("Cash on delivery");await settleSellerRate(h);
  await choosePaid(h);
  assert.doesNotMatch(words(h.tree()),/old-file\.jpg/);
  h.setAmount("30.00");await h.button("Create order").onClick();
  assert.deepEqual(h.file,[]);
  assert.equal(h.saved[0][1].paymentMethod,"deposit");
  assert.equal("receiptImage" in h.saved[0][1],false);
});

test("closing and reopening the same mounted seller form does not transfer an earlier buyer's image",async(t)=>{
  const h=host(t);await prepareReview(h);await choosePaid(h);
  h.setAmount("30.00");h.attach("prior-buyer.jpg");
  h.button("Back to items").onClick();h.render();
  h.button("Cancel").onClick();h.render();assert.equal(h.props.isOpen,false);
  h.props.isOpen=true;await h.start("other-fixture-customer");
  h.add("1001g Fixture");await settleSellerRate(h);h.submitForm();
  await h.button("Create order").onClick();
  assert.deepEqual(h.file,[]);
  const payload=h.saved[0][1];
  assert.equal(payload.customerId,"other-fixture-customer");
  assert.equal(payload.paymentMethod,"cod");assert.equal("receiptImage" in payload,false);
});

test("another buyer selected in the same draft never inherits the previous proof",async(t)=>{
  const h=host(t);await prepareReview(h);await choosePaid(h);
  h.setAmount("30.00");h.attach("buyer-one.jpg");
  h.button("Back to items").onClick();h.render();h.chooseBuyer("other-fixture-customer");
  await settleSellerRate(h);h.submitForm();
  assert.equal(h.button("Create order").disabled,true);
  h.setAmount("30.00");assert.doesNotMatch(words(h.tree()),/buyer-one\.jpg/);
  await h.button("Create order").onClick();
  assert.deepEqual(h.file,[]);
  assert.equal(h.saved[0][1].customerId,"other-fixture-customer");
  assert.equal(h.saved[0][1].paymentMethod,"deposit");
  assert.equal("receiptImage" in h.saved[0][1],false);
});

test("same buyer's intentional proof survives a fresh district quote but never submits on quote resolution",async(t)=>{
  const h=host(t);await prepareReview(h);await choosePaid(h);
  h.setAmount("33.57");h.attach("current-buyer.jpg");
  h.button("Back to items").onClick();h.render();h.district("Kandy");
  h.tick();assert.equal(h.button("Review & Checkout").disabled,true);assert.deepEqual(h.saved,[]);
  h.requested.at(-1).resolve([rate("courier-b",11287)]);await flush();h.render();h.submitForm();
  assert.deepEqual(h.saved,[]);assert.match(words(h.tree()),/current-buyer\.jpg/);
  const save=h.button("Create order").onClick();
  h.file[0].finish(imageData);await save;
  assert.equal(h.saved[0][1].deliveryAddress.district,"Kandy");
  assert.equal(h.saved[0][1].courierId,"courier-b");
  assert.equal(h.saved[0][1].receiptImage,imageData);
  assert.equal(h.saved[0][1].staffPaymentReview.receivedMinor,3357);
});

test("a delayed file read from a closed review cannot create an order or change a reopened draft",async(t)=>{
  const h=host(t);await prepareReview(h);await choosePaid(h);
  h.setAmount("30.00");h.attach("prior-draft-slow.jpg");
  const old=h.button("Create order").onClick();assert.equal(h.file.length,1);
  h.button("Back to items").onClick();h.render();
  h.button("Cancel").onClick();h.render();
  h.props.isOpen=true;await h.start("other-fixture-customer");
  h.add("1001g Fixture");await settleSellerRate(h);h.submitForm();
  h.file[0].finish(imageData);await old;h.render();
  assert.deepEqual(h.saved,[]);assert.deepEqual(h.created,[]);
  await h.button("Create order").onClick();
  assert.equal(h.file.length,1);
  assert.equal(h.saved[0][1].customerId,"other-fixture-customer");
  assert.equal("receiptImage" in h.saved[0][1],false);
});

test("Paid in full uses the displayed cents even when the quoted total is 0.1 + 0.2",async(t)=>{
  const low=product("Tiny priced fixture",1001);
  low.sizes[0].sellingPrice=0.1;
  const h=host(t,[low]);await h.start();h.add(low.name);await settleSellerRate(h,"courier-a",20);h.submitForm();
  h.choosePayment("Money already received");await settleSellerRate(h,"courier-a",20);
  h.button("Paid in full").onClick();h.render();
  const amount=h.find(n=>n.type==="input"&&n.props.min==="0.01");
  assert.equal(amount.value,"0.30");
  assert.equal(h.button("Create order").disabled,false);
  await h.button("Create order").onClick();
  assert.equal(h.saved[0][1].paymentMethod,"paid");
  assert.equal(h.saved[0][1].staffPaymentReview.receivedMinor,30);
  assert.deepEqual(h.file,[]);
});

async function readyPositiveSlip(h) {
  h.add("1001g Fixture");h.tick();h.requested.at(-1).resolve([rate("receipt-courier",2387)]);
  await flush();h.render();h.submitForm();
  h.choosePayment("Money already received");h.tick();h.requested.at(-1).resolve([rate("receipt-courier",2387)]);
  await flush();h.render();h.setAmount("33.17");h.attach("current-fictional-slipped-image.png");
}

for(const status of ["not-attached","unconfirmed","attached"]) {
  test("a known saved order is shown once with its exact "+status+" receipt status",async t=>{
    const h=host(t,fixtureProducts,{createStaffOrder:()=>({
      order:{id:"saved-known-order-471",orderNumber:"VD-207471"},receiptStatus:status,
    })});
    await h.start();await readyPositiveSlip(h);
    const submit=h.button("Create order").onClick;
    const active=submit();h.file[0].finish(imageData);await active;
    // Keep the original captured handler and don't commit a new render yet.
    const oldClick=submit();
    assert.equal(h.file.length,1);
    await oldClick;h.render();
    assert.equal(h.saved.length,1);assert.equal(h.created.length,1);
    assert.equal(h.created[0].id,"saved-known-order-471");
    const confirmation=h.find(n=>n.props.staffReceiptStatus===status);
    assert.equal(confirmation.order.orderNumber,"VD-207471");
    assert.equal(confirmation.order.id,"saved-known-order-471");
    assert.equal(h.file.length,1);
    assert.doesNotMatch(words(h.tree()),/Attach the slip or screenshot|Create order/);
  });
}

test("lost POST cannot be retried from the draft, and Check Orders only reopens the orders view",async t=>{
  const h=host(t,fixtureProducts,{createStaffOrder:()=>{throw new SyntaxError("Fictional lost JSON result");}});
  await h.start();await readyPositiveSlip(h);
  const submit=h.button("Create order").onClick, active=submit();h.file[0].finish(imageData);await active;
  const oldClick=submit();assert.equal(h.file.length,1);await oldClick;h.render();
  assert.match(words(h.tree()),/Couldn’t confirm whether the order was saved/);
  assert.doesNotMatch(words(h.tree()),/VD-|Create order|Fictional lost JSON/);
  await submit();assert.equal(h.saved.length,1);assert.equal(h.created.length,0);
  h.button("Check Orders").onClick();h.render();
  assert.deepEqual(h.checked,[true]);assert.equal(h.saved.length,1);assert.equal(h.file.length,1);
});

test("local file error and explicitly rejected precommit data can be corrected",async t=>{
  const h=host(t,fixtureProducts,{createStaffOrder:()=>{throw Object.assign(new Error("Deposit exceeds order."),
    {status:422,details:{staffOrderRejected:true}});}});
  await h.start();await readyPositiveSlip(h);
  let form=h.button("Create order").onClick();
  h.file[0].fail();await form;h.render();
  assert.match(words(h.tree()),/That image could not be read/);assert.equal(h.saved.length,0);
  h.submitForm();form=h.button("Create order").onClick();
  h.file[1].finish(imageData);await form;h.render();
  assert.match(words(h.tree()),/Deposit exceeds order/);
  assert.doesNotMatch(words(h.tree()),/Check before continuing|Couldn’t confirm/);
  assert.equal(h.saved.length,1);assert.equal(h.created.length,0);
  assert.equal(h.button("Review & Checkout").disabled,false);
});

test("obsolete new-buyer setup does not proceed to a receipt-bearing order",async t=>{
  const late=defer(), h=host(t,fixtureProducts,{createCustomer:()=>late.p});
  await h.start();
  h.chooseBuyer("");
  await readyPositiveSlip(h);
  const send=h.button("Create order").onClick();
  h.file[0].finish(imageData);await flush();h.render();
  assert.equal(h.customerWrites.length,1);
  const canSend=h.customerWrites[0][2];
  assert.equal(canSend(),true);
  h.changeActor("different-authorized-fixture",1);
  h.props.businessId="different-shop";h.render();
  assert.equal(canSend(),false);
  late.resolve({id:"old-private-buyer"});await send;h.render();
  assert.equal(h.saved.length,0);assert.equal(h.created.length,0);
  assert.doesNotMatch(words(h.tree()),/old-private-buyer|current-fictional-slipped-image/);
});

for(const scenario of ["same shop new authentication epoch","different tenant","closed and reopened buyer"]) {
  test("late accepted payment-proof order does not cross "+scenario,async t=>{
    const late=defer(), h=host(t,fixtureProducts,{createStaffOrder:()=>late.p});
    await h.start();await readyPositiveSlip(h);
    const old=h.button("Create order").onClick();h.file[0].finish(imageData);await flush();h.render();
    assert.equal(h.saved.length,1);
    const canSend=h.saved[0][2];
    assert.equal(canSend(),true);
    if(scenario==="same shop new authentication epoch") h.changeActor("fictional-seller",1);
    if(scenario==="different tenant") h.props.businessId="other-fixture-shop";
    if(scenario==="closed and reopened buyer"){h.props.isOpen=false;h.render();h.props.isOpen=true;}
    await h.start("other-fixture-customer");
    assert.equal(canSend(),false);
    late.resolve({order:{id:"earlier-private-order",orderNumber:"VD-010101"},receiptStatus:"unconfirmed"});
    await old;h.render();
    assert.equal(h.saved.length,1);assert.equal(h.created.length,0);
    assert.doesNotMatch(words(h.tree()),/VD-010101|current-fictional-slipped-image|Couldn’t confirm whether the order/);
  });
}

test("closing while an order is pending shows authorized Check Orders rather than the old draft",async t=>{
  const waiting=defer(),h=host(t,fixtureProducts,{createStaffOrder:()=>waiting.p});
  await h.start();await readyPositiveSlip(h);
  const submit=h.button("Create order").onClick, running=submit();
  h.file[0].finish(imageData);await flush();h.render();
  const wrapper=h.find(n=>n.props.title==="Saving order");
  wrapper.onClose();h.render();
  assert.match(words(h.tree()),/The order may already be saved/);
  assert.equal(h.find(n=>n.props.title==="Add Order").isOpen,false);
  assert.doesNotMatch(words(h.tree()),/Create order/);
  assert.equal(h.checked.length,0);
  h.button("Check Orders").onClick();
  assert.equal(h.saved[0][2](),false); // synchronous scope revoke, no render yet
  await submit();
  assert.equal(h.saved.length,1);assert.equal(h.file.length,1);
  waiting.resolve({order:{id:"fictional-departed"},receiptStatus:"unconfirmed"});
  await running;h.render();
  assert.deepEqual(h.checked,[true]); assert.equal(h.created.length,0);
});

test("closing pending customer setup cannot send an order or suggest it was submitted",async t=>{
  const wait=defer(),h=host(t,fixtureProducts,{createCustomer:()=>wait.p});
  await h.start();h.chooseBuyer("");await readyPositiveSlip(h);
  const running=h.button("Create order").onClick();
  h.file[0].finish(imageData);await flush();h.render();
  h.find(n=>n.props.title==="Saving customer details").onClose();
  assert.equal(h.customerWrites[0][2](),false); // before render
  wait.resolve({id:"fictional-customer-only"});await running;h.render();
  assert.match(words(h.tree()),/No order was submitted/);
  assert.equal(h.saved.length,0);assert.equal(h.file.length,1);
});

test("proven order rejection allows a corrected review without recreating its saved customer",async t=>{
  let calls=0;
  const h=host(t,fixtureProducts,{createCustomer:()=>({id:"known-customer-246",name:"Fictional Buyer"}),
    createStaffOrder:()=>{
      if(++calls===1) throw Object.assign(new Error("Wrong deposit."),{status:422,details:{staffOrderRejected:true}});
      return {order:{id:"finally-confirmed"},receiptStatus:"attached"};
    },
  });
  await h.start();h.chooseBuyer("");await readyPositiveSlip(h);
  const first=h.button("Create order").onClick();
  h.file[0].finish(imageData);await first;h.render();
  assert.match(words(h.tree()),/Wrong deposit/);
  h.submitForm();h.setAmount("21.14");const retry=h.button("Create order").onClick();
  h.file[1].finish(imageData);await retry;h.render();
  assert.equal(h.customerWrites.length,1);
  assert.deepEqual(h.saved.map(([,body])=>body.customerId),["known-customer-246","known-customer-246"]);
  assert.equal(h.created.length,1);
});

test("a retained customer-stage Close uses the actual order phase even before rerender",async t=>{
  const customer=defer(),order=defer();
  const h=host(t,fixtureProducts,{createCustomer:()=>customer.p,createStaffOrder:()=>order.p});
  await h.start();h.chooseBuyer("");await readyPositiveSlip(h);
  const running=h.button("Create order").onClick();
  h.file[0].finish(imageData);await flush();h.render();
  const oldClose=h.find(n=>n.props.title==="Saving customer details").onClose;
  customer.resolve({id:"fictional-reviewed-new-customer"});await flush();
  assert.equal(h.saved.length,1); // actual order operation began; no new component render yet.
  oldClose();h.render();
  assert.match(words(h.tree()),/The order may already be saved/);
  assert.doesNotMatch(words(h.tree()),/No order was submitted/);
  h.button("Check Orders").onClick();
  order.resolve({order:{id:"fictional-saved-on-older-view"},receiptStatus:"unconfirmed"});
  await running;h.render();
  assert.equal(h.saved.length,1);assert.equal(h.created.length,0);
  assert.deepEqual(h.checked,[true]);
});

test("the reviewed route input uses exact displayed line, discount, courier, district, and received cents", async t=>{
  const priced = product("Authoritative display option", 675);
  priced.sizes[0].sellingPriceMinor = 7551;
  const h = host(t,[priced]);
  await h.start(); h.add(priced.name); await settleSellerRate(h,"courier-a",1922); h.submitForm();
  h.choosePayment("Money already received"); await settleSellerRate(h,"courier-a",1922);
  h.find(n=>n.props["aria-label"]==="Discount amount").onChange({target:{value:"1.13"}}); h.render();
  h.setAmount("73.09");
  assert.match(words(h.tree()),/LKR 93\.60 total less LKR 73\.09 already paid/);
  await h.button("Create order").onClick();
  assert.equal(h.saved.length,1);
  const [,body] = h.saved[0];
  assert.equal(body.paymentMethod,"deposit");
  assert.equal("discountAmount" in body,false); assert.equal("depositAmount" in body,false);
  assert.deepEqual(body.staffPaymentReview,{
    currency:"LKR",courierId:"courier-a",district:"Colombo",
    lines:[{productId:priced.id,variantId:priced.sizes[0].id,quantity:1,unitPriceMinor:7551,unitWeightGrams:675}],
    subtotalMinor:7551,discountMinor:113,deliveryFeeMinor:1922,taxMinor:0,totalMinor:9360,receivedMinor:7309,
  });
});

test("changed staff rate refreshes the amount, revokes old click and file, requires explicit fresh review, and keeps the known buyer", async t=>{
  let called = 0;
  const h=host(t,fixtureProducts,{
    createCustomer:()=>({id:"fixture-known-new-customer",name:"Synthetic buyer"}),
    createStaffOrder:(_id,body)=>{
      if (++called !== 1) return {order:{id:"new-reviewed-order"},receiptStatus:"not-requested"};
      const {receivedMinor, ...seen} = body.staffPaymentReview;
      throw Object.assign(new Error("The order was not saved."),{
        code:"staff_payment_review_changed",status:409,
        details:{staffOrderRejected:true,currentReview:{
          ...seen, totalMinor:seen.totalMinor+1003, deliveryFeeMinor:seen.deliveryFeeMinor+1001,
          subtotalMinor:seen.subtotalMinor+2,
          lines:seen.lines.map(line=>({...line,unitPriceMinor:line.unitPriceMinor+2,unitWeightGrams:1002})),
        }},
      });
    },
  });
  await h.start(); h.chooseBuyer(""); await readyPositiveSlip(h);
  h.button("Paid in full").onClick();h.render();
  const original=h.button("Create order").onClick;
  const pending=original();h.file[0].finish(imageData);await pending;
  await original(); // no render: the previously captured click cannot repeat the POST.
  assert.equal(h.saved.length,1);assert.equal(h.customerWrites.length,1);assert.deepEqual(h.created,[]);
  h.render();
  assert.match(words(h.tree()),/The order was not saved.*enter what you actually received/);
  assert.doesNotMatch(words(h.tree()),/current-fictional-slipped-image\.png/);
  assert.equal(h.button("Create order").disabled,true);
  h.tick();assert.deepEqual(h.requested.at(-1).args,["fixture-shop",1002,"Colombo"]);
  h.requested.at(-1).resolve([rate("receipt-courier",3388)]);await flush();h.render();
  assert.equal(h.button("Create order").disabled,true);
  assert.equal(h.find(n=>n.type==="input"&&n.props.min==="0.01").value,"0");
  assert.equal(h.saved.length,1);assert.equal(h.file.length,1);
  const oldReceived=h.saved[0][1].staffPaymentReview.receivedMinor;
  h.setAmount((oldReceived/100).toFixed(2));await h.button("Create order").onClick();h.render();
  assert.equal(h.customerWrites.length,1);
  const [first, second]=h.saved.map(([,body])=>body);
  assert.equal(first.customerId,"fixture-known-new-customer");
  assert.equal(second.customerId,first.customerId);
  assert.equal(second.staffPaymentReview.totalMinor,first.staffPaymentReview.totalMinor+1003);
  assert.equal(second.staffPaymentReview.receivedMinor,oldReceived);
  assert.equal(second.paymentMethod,"deposit");
  assert.equal("receiptImage" in second,false);
  assert.equal(h.file.length,1);assert.equal(h.created.length,1);
});

test("a stale response with a different variant or destination cannot update the current seller review", async t=>{
  const h=host(t,fixtureProducts,{createStaffOrder:(_id,body)=>{
    const {receivedMinor,...seen}=body.staffPaymentReview;
    throw Object.assign(new Error("The order was not saved. Select the correct exact item again."),{
      code:"staff_payment_review_changed",status:409,
      details:{staffOrderRejected:true,currentReview:{...seen, district:"Kandy"}},
    });
  }});
  await prepareReview(h); await choosePaid(h);
  h.setAmount("12.34"); await h.button("Create order").onClick();h.render();
  assert.match(words(h.tree()),/Select the correct exact item again/);
  assert.equal(h.saved.length,1);assert.equal(h.created.length,0);
  h.tick();
  assert.equal(h.requested.at(-1).args[2],"Colombo");
});

test("a positive stage cannot confirm an unsupported fractional discount as a rounded reviewed amount", async t=>{
  const h=host(t);
  await prepareReview(h);await choosePaid(h);
  h.find(n=>n.props["aria-label"]==="Discount amount").onChange({target:{value:"0.013"}});h.render();
  assert.equal(h.button("Paid in full").disabled,true);
  assert.equal(h.button("Create order").disabled,true);
  await h.button("Create order").onClick();
  assert.equal(h.saved.length,0);assert.equal(h.customerWrites.length,0);
});
