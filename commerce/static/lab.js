"use strict";
const el = id => document.getElementById(id);
function renderRows(target, rows, format, empty) {
  const list = el(target);
  list.replaceChildren();
  if (!rows.length) list.textContent = empty;
  for (const row of rows) {
    const [label, value, detail] = format(row);
    const item = document.createElement("li");
    const title = document.createElement("b");
    title.textContent = label;
    item.append(title, value);
    if (detail) {
      const sub = document.createElement("span");
      sub.textContent = detail;
      item.append(sub);
    }
    list.append(item);
  }
}
function show(order) {
  el("placeholder").hidden = true;
  el("result").hidden = false;
  el("outcome").className = order.status;
  const message = order.result.error || "Confirmed · ₹" + (order.result.total_cents/100).toFixed(2);
  el("outcome").textContent = [order.tenant, order.version, order.http_status, message].join(" · ");
  for (const field of ["id", "trace_id", "revision"]) el(field).textContent = order[field];
  renderRows("events",order.events, e => [
    e.service, e.event.replaceAll("_"," "),
    Object.entries(e.attributes).map(([k,v]) => k+"="+v).join("  ")
  ],"No service events recorded. The cause is unconfirmed.");
  renderRows("payments",order.payments, p => [
    "₹"+(p.amount_cents/100).toFixed(2), "Simulated charge", p.charge_key
  ],"No charges recorded.");
}
el("order").addEventListener("submit",async event => {
  event.preventDefault();
  el("run").disabled = true;
  el("result").hidden = true;
  el("placeholder").hidden = false;
  el("notice").textContent = "Running checkout…";
  const headers = {Authorization:"Bearer "+el("key").value.trim(),"Content-Type":"application/json"};
  try {
    const response = await fetch("/checkout",{method:"POST",headers,body:JSON.stringify({
      fault:el("fault").value,version:el("version").value,sku:el("sku").value
    })});
    if (response.status === 401) throw Error("Check the commerce key for this tenant.");
    const result = await response.json();
    if (!result.id) throw Error("The gateway could not create an order.");
    const read = await fetch("/orders/"+encodeURIComponent(result.id),{headers,cache:"no-store"});
    if (!read.ok) throw Error("Could not retrieve order "+result.id);
    show(await read.json());
    el("notice").textContent = "";
  } catch (error) { el("notice").textContent = error.message; }
  finally { el("run").disabled = false; }
});
