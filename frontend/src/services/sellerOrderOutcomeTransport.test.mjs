import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { registerHooks } from "node:module";
import { test } from "node:test";

const names = ["apiClient", "orderService", "customerService"];
const sources = names.map(name => new URL("./" + name + ".js", import.meta.url));
const apiURL = sources[0].href;
const urls = new Set(sources.map(url => url.href));
const testAuth = "staff-order-transport-test:auth";
const hooks = registerHooks({
  resolve(name, context, next) {
    if (!urls.has(context.parentURL)) return next(name, context);
    if (name === "./authService") return {url:testAuth,shortCircuit:true};
    if (name.startsWith(".") && !name.endsWith(".js")) return next(name + ".js", context);
    return next(name, context);
  },
  load(url, context, next) {
    if (url === testAuth) return {
      format:"module",
      source:"export const getCurrentUserToken = (...args) => globalThis.__staffOrderTransport.token(...args);",
      shortCircuit:true,
    };
    if (url === apiURL) return {
      format:"module",source:"import.meta.env = {};\n" + readFileSync(new URL(url), "utf8"),shortCircuit:true,
    };
    return next(url, context);
  },
});
const { createStaffOrder, createOrder } = await import(sources[1].href);
const { createCustomer } = await import(sources[2].href);
hooks.deregister();

function harness(t, token, reply) {
  const sends = [], tokens = [], originalFetch = globalThis.fetch;
  globalThis.__staffOrderTransport={token:(force)=>{tokens.push(Boolean(force));return token(force);}};
  globalThis.fetch=async(url, options)=>{
    sends.push({url,options,body:JSON.parse(options.body)});
    return reply(sends.length);
  };
  t.after(()=>{globalThis.fetch=originalFetch;delete globalThis.__staffOrderTransport;});
  return { sends, tokens };
}

const loginRejection = () => Response.json({error:{code:"invalid_authentication_token"}},{status:401});

test("opted-in order and its customer setup do not send across a token wait",async t=>{
  let release, active = true;
  const token=new Promise(resolve=>{release=resolve;});
  const h=harness(t,()=>token,()=>assert.fail("stale draft reached fetch"));
  const order=createStaffOrder("old-shop",{customerId:"fixture-only",receiptImage:"fictional-slip"},()=>active);
  const customer=createCustomer("old-shop",{name:"fixture only"},()=>active);
  const checks=[assert.rejects(order,{name:"AbortError"}),assert.rejects(customer,{name:"AbortError"})];
  active=false;release("fixture-token-from-other-epoch");
  await Promise.all(checks);
  assert.deepEqual(h.tokens,[false,false]);
  assert.deepEqual(h.sends,[]);
});

test("401 cannot refresh and repeat an opted-in business mutation",async t=>{
  const h=harness(t,()=>"fictional-token",loginRejection);
  await assert.rejects(createStaffOrder("fictional-shop",{customerId:"fixture-only"},()=>true),
                       {code:"invalid_authentication_token"});
  await assert.rejects(createCustomer("fictional-shop",{name:"fixture only"},()=>true),
                       {code:"invalid_authentication_token"});
  assert.deepEqual(h.tokens,[false,false]);
  assert.equal(h.sends.length,2);
  assert.equal(h.sends[0].body.staffOrderOutcome,"receipt-v1");
  assert.equal(h.sends[0].options.headers.has("Staff-Order-Outcome"),false);
  assert.equal(h.sends[1].body.staffOrderOutcome,undefined);
});

test("plain direct service calls retain established invalid-sign-in retry",async t=>{
  const h=harness(t,(force)=>force?"fictional-refreshed":"fictional-current",
    n=> n%2===1 ? loginRejection() : Response.json({
      order:{id:"legacy-normal"} ,customer:{id:"standalone-normal"},
    }));
  assert.equal((await createOrder("fictional-shop",{customerId:"a"})).id,"legacy-normal");
  assert.equal((await createCustomer("fictional-shop",{name:"a"})).id,"standalone-normal");
  assert.deepEqual(h.tokens,[false,true,false,true]);
  assert.equal(h.sends.length,4);
  assert.ok(h.sends.every(row=>!("staffOrderOutcome" in row.body)));
});

test("guarded create needs the same current private scope and a valid typed result",async t=>{
  const h=harness(t,()=>"fictional-current",n=>Response.json({
    order:{id:"fixture-confirmed-order"},
    ...(n===1?{}:{receiptAttachment:{status:"unconfirmed"}}),
  },{status:201}));
  await assert.rejects(createStaffOrder("fictional-shop",{},()=>true),/could not be confirmed/);
  const saved=await createStaffOrder("fictional-shop",{},()=>true);
  assert.deepEqual([saved.order.id,saved.receiptStatus],["fixture-confirmed-order","unconfirmed"]);
  assert.equal(h.sends.length,2);
});

test("reviewed positive order has its own path and cannot fall back if an older server lacks it",async t=>{
  const h=harness(t,()=>"fictional-current",
    n=> n===1 ? Response.json({error:{code:"not_found"}},{status:404})
      : Response.json({order:{id:"old-zero-mode"},receiptAttachment:{status:"not-requested"}},{status:201}));
  const positive={paymentMethod:"paid",paymentPending:false,staffPaymentReview:{receivedMinor:2551}};
  await assert.rejects(createStaffOrder("fixture-shop",positive,()=>true),{status:404});
  assert.equal(h.sends.length,1);
  assert.match(h.sends[0].url,/fixture-shop\/orders\/reviewed-payment$/);
  assert.equal(h.sends[0].body.staffPaymentReview.receivedMinor,2551);
  assert.deepEqual(h.tokens,[false]);
  await assert.rejects(createStaffOrder("fixture-shop",{paymentMethod:"paid",paymentPending:false},()=>true),/Review the received payment/);
  assert.equal(h.sends.length,1);
  await createStaffOrder("fixture-shop",{paymentMethod:"paid",paymentPending:true},()=>true);
  assert.match(h.sends[1].url,/fixture-shop\/orders$/);
});

test("reviewed deposit does not retry a stale authentication or apparent network failure",async t=>{
  const h=harness(t,()=>"fictional-current",n=>{
    if(n===2) throw new Error("fictional timeout after send");
    return loginRejection();
  });
  const deposit={paymentMethod:"deposit",paymentPending:false,staffPaymentReview:{receivedMinor:1}};
  await assert.rejects(createStaffOrder("fixture-shop",deposit,()=>true),{status:401});
  await assert.rejects(createStaffOrder("fixture-shop",deposit,()=>true),/fictional timeout/);
  assert.deepEqual(h.tokens,[false,false]);assert.equal(h.sends.length,2);
  assert.ok(h.sends.every(row=>row.url.endsWith("/orders/reviewed-payment")));
});
