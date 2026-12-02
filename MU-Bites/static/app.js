'use strict';
const $ = id => document.getElementById(id);
const escapeHTML = value => String(value).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const money = cents => `HK$${(cents / 100).toFixed(2)}`;
const labels = {placed:'Placed',accepted:'Accepted',preparing:'Preparing',ready:'Ready for pickup',claimed:'Awaiting pickup',delivering:'Delivering',delivered:'Delivered'};
const roles = {student:'Student',staff:'Staff',restaurant:'Restaurant',driver:'Deliverer'};
const domains = {student:'live.hkmu.edu.hk',staff:'hkmu.edu.hk',restaurant:'demo.test',driver:'demo.test'};
let csrf = '', user = null, menu = [], cart = {}, busy = false, polling = false, requestKey = null, toastTimer;
function toast(text, error=false) { $('message').textContent=text; $('message').classList.toggle('error',error); $('message').hidden=false; clearTimeout(toastTimer); toastTimer=setTimeout(()=>$('message').hidden=true,6000); }
async function api(path, method='GET', data) {
 const response=await fetch(`/api/${path}`, {method,headers:{'Content-Type':'application/json','X-CSRF-Token':csrf},body:data===undefined?undefined:JSON.stringify(data)});
 const result=await response.json(); if(!response.ok) throw new Error(result.error || 'Something went wrong. Please try again.'); return result;
}
async function sessionInfo() {
 const result=await api('session'); csrf=result.csrf; user=result.user;
 $('login-view').hidden=!!user; $('app-view').hidden=!user; $('logout').hidden=!user;
 $('identity').textContent=user?`${user.name} · ${roles[user.role]}`:'';
 document.body.classList.toggle('deliverer-view',user?.role==='driver');
 $('merchant-view').hidden=!user||user.role!=='restaurant';
 if(!user) return;
 const customer=['student','staff'].includes(user.role);
 $('verification').hidden=!customer||!!user.verified;
 $('customer-nav').hidden=!customer;
 $('shop').hidden=!customer;
 $('order-view').hidden=customer;
 $('page-title').textContent=customer?'What sounds good today?':user.role==='restaurant'?'Good food starts here.':'Your next delivery awaits.';
 $('page-subtitle').textContent=customer?'Your campus favourites, a few clicks away.':user.role==='restaurant'?'Accept orders, prepare food and mark it ready for pickup.':'Claim ready orders and deliver them on campus.';
 $('order-heading').textContent=customer?'My orders':user.role==='restaurant'?'Restaurant orders':'Available orders and my deliveries';
 $('contact-phone').value=user.phone||'';
 $('driver-capacity').hidden=user.role!=='driver';
 $('point').innerHTML='<option value="">Choose a drop-off</option>'+Object.entries(result.points).map(([id,name])=>`<option value="${id}">${escapeHTML(name)}</option>`).join('');
 menu=(await api('menu')).items; renderMenu(); renderCart(); await loadOrders();
 if(user.role==='restaurant') await loadMerchant();
}
function renderMenu() {
 const filter=$('restaurant-filter'), previous=filter.value;
 const restaurants=[...new Map(menu.map(m=>[m.restaurant_id,m.restaurant])).entries()];
 filter.innerHTML='<option value="all">All restaurants</option>'+restaurants.map(([id,name])=>`<option value="${id}">${escapeHTML(name)}</option>`).join('');
 if([...filter.options].some(o=>o.value===previous))filter.value=previous;
 const restaurant=$('restaurant-filter').value, query=$('search').value.trim().toLowerCase();
 const items=menu.filter(m=>(restaurant==='all'||String(m.restaurant_id)===restaurant)&&`${m.name} ${m.description}`.toLowerCase().includes(query));
 $('menu-grid').innerHTML=items.length?items.map(m=>`<article class="meal"><div class="meal-art" aria-hidden="true">${escapeHTML(m.emoji)}</div><div class="meal-body"><small>${escapeHTML(m.restaurant)}</small><h3>${escapeHTML(m.name)}</h3><p>${escapeHTML(m.description)}</p><p>${m.opens_at===m.closes_at?'Open 24 hours':`${m.opens_at}–${m.closes_at} HKT`} · ${m.stock} left</p><div class="meal-bottom"><b>${money(m.price_cents)}</b><button data-add="${m.id}" ${m.available&&m.is_open?'':'disabled'} aria-label="Add ${escapeHTML(m.name)}">${!m.available?'Unavailable':!m.is_open?'Closed':'＋'}</button></div></div></article>`).join(''):'<div class="empty">No matching food found.</div>';
}
function renderCart() {
 const entries=Object.entries(cart), subtotal=entries.reduce((sum,[id,q])=>sum+menu.find(m=>m.id===Number(id)).price_cents*q,0);
 $('cart-items').innerHTML=entries.length?entries.map(([id,q])=>{const m=menu.find(m=>m.id===Number(id)); return `<div class="cart-row"><b>${escapeHTML(m.name)}</b><div><div class="quantity"><button type="button" data-quantity="${id}" data-delta="-1" aria-label="Decrease ${escapeHTML(m.name)}">−</button><span>${q}</span><button type="button" data-quantity="${id}" data-delta="1" aria-label="Increase ${escapeHTML(m.name)}">＋</button></div><span>${money(m.price_cents*q)}</span></div></div>`;}).join(''):'<div class="empty"><span aria-hidden="true">🥢</span>Your basket is empty<br><small>Add something you like from the menu.</small></div>';
 $('subtotal').textContent=money(subtotal); $('total').textContent=money(entries.length?subtotal+500:0); $('place-order').disabled=!entries.length||!user?.verified||busy;
}
function showTab(orders) { $('shop').hidden=orders; $('order-view').hidden=!orders; $('menu-tab').classList.toggle('active',!orders); $('orders-tab').classList.toggle('active',orders); }
async function loadOrders() {
 if(!user||polling) return; polling=true;
 try {
  const result=await api('orders');
  $('driver-capacity').textContent=`Active deliveries: ${result.active_deliveries}/3. Claim an order, then confirm pickup before the deadline. Delivery area: HKMU campus only.`;
  const markup=result.orders.map(o=>{
   const states=Object.keys(labels), index=states.indexOf(o.status);
   let next=user.role==='restaurant'?{placed:'accepted',accepted:'preparing',preparing:'ready'}[o.status]:user.role==='driver'?{ready:'claimed',claimed:'delivering',delivering:'delivered'}[o.status]:null;
   const action={accepted:'Accept order',preparing:'Start preparing',ready:'Mark ready for pickup',claimed:'Claim order',delivering:'Confirm pickup',delivered:'Confirm delivery'};
   const cancelled=o.status==='cancelled';
   const customer=['student','staff'].includes(user.role);
   const cancellable=customer?o.status==='placed':user.role==='restaurant'&&['placed','accepted','preparing','ready','claimed'].includes(o.status);
   return `<article class="order" data-order-card="${o.id}"><div class="order-top"><div><h3>#${String(o.id).padStart(4,'0')} · ${escapeHTML(o.restaurant)}</h3><div class="order-meta">${escapeHTML(new Date(o.created_at).toLocaleString('en-HK'))} · ${escapeHTML(o.point_name)}</div></div><span class="status">${cancelled?'Cancelled':labels[o.status]}</span></div><div class="order-lines">${o.items.map(i=>`${escapeHTML(i.name)} × ${i.quantity} <span class="muted">${money(i.price_cents*i.quantity)}</span>`).join('<br>')}</div>${o.customer_name?`<p>Customer: ${escapeHTML(o.customer_name)} · Phone: ${escapeHTML(o.contact_phone||'Not provided')}</p>`:''}<div class="order-total">${money(o.total_cents)} <small class="muted">Cash on delivery · Includes HK$5 delivery fee</small></div>${!cancelled&&o.status!=='delivered'&&o.eta_at?`<p class="small muted">Estimated arrival: ${escapeHTML(new Date(o.eta_at*1000).toLocaleTimeString('en-HK',{hour:'2-digit',minute:'2-digit'}))} (demo estimate, not live tracking)</p>`:''}${o.status==='claimed'?`<p class="pickup-notice">Pickup deadline: ${escapeHTML(new Date(o.claim_deadline*1000).toLocaleTimeString('en-HK'))}. Without pickup, this order returns to the available list.</p>`:''}${o.events.some(e=>e.status==='pickup_timeout')?'<p class="small muted">A previous pickup timed out. The order was reopened for drivers.</p>':''}${cancelled?`<p class="cancel-notice">Cancellation reason: ${escapeHTML(o.cancel_reason)}</p>`:`<div class="timeline" aria-label="Order progress">${states.map((s,i)=>{const ev=[...o.events].reverse().find(e=>e.status===s);return `<div class="step ${i<=index?'done':''}">${i<index?'✓ ':''}${labels[s]}${ev?`<time>${escapeHTML(new Date(ev.created_at).toLocaleTimeString('en-HK'))}</time>`:''}</div>`;}).join('')}</div>`}${next?`<div class="order-action"><button class="primary" data-order="${o.id}" data-status="${next}" ${next==='claimed'&&result.active_deliveries>=3?'disabled':''}>${action[next]} →</button></div>`:''}${cancellable?`<form class="cancel-form" data-cancel="${o.id}"><label class="sr-only" for="cancel-${o.id}">Cancellation reason</label><input id="cancel-${o.id}" name="reason" placeholder="${customer?'Cancellation reason':'Cancellation reason (call customer if out of stock)'}" required maxlength="200"><button type="submit" class="outline">Cancel order</button></form>`:''}</article>`;
  }).join('')||'<div class="empty"><span aria-hidden="true">📦</span>No orders yet.<br><small>Orders become available to drivers once the restaurant marks them ready.</small></div>';
  // Preserve an in-progress cancellation reason while polling updates other orders.
  if(!$('orders-list').contains(document.activeElement)&&$('orders-list').innerHTML!==markup) $('orders-list').innerHTML=markup;
  $('sync-label').textContent=`Synced ${new Date().toLocaleTimeString('en-HK')} · every 4 seconds`; $('sync-label').classList.remove('poll-error');
 } catch(e) { $('sync-label').textContent='Update failed. Retrying in 4 seconds.'; $('sync-label').classList.add('poll-error'); }
 finally {polling=false;}
}
$('login-form').addEventListener('submit',async e=>{e.preventDefault();const button=e.submitter;button.disabled=true;try{await api('login','POST',{email:$('email').value,password:$('password').value});cart={};requestKey=null;await sessionInfo();}catch(err){toast(err.message,true);}finally{button.disabled=false;}});
$('logout').addEventListener('click',async()=>{try{await api('logout','POST',{});cart={};requestKey=null;await sessionInfo();}catch(e){toast(e.message,true);}});
$('verify').addEventListener('click',async()=>{try{await api('mock-verify','POST',{acknowledge_mock:true});await sessionInfo();toast('Mock verification complete. No email was sent.');}catch(e){toast(e.message,true);}});
$('restaurant-filter').addEventListener('change',renderMenu);$('search').addEventListener('input',renderMenu);
$('menu-grid').addEventListener('click',e=>{const b=e.target.closest('[data-add]');if(!b||busy)return;const id=Number(b.dataset.add),m=menu.find(m=>m.id===id),first=Object.keys(cart)[0];if(!m.available||!m.is_open)return;if(first&&menu.find(m=>m.id===Number(first)).restaurant_id!==m.restaurant_id){toast('One restaurant per order. Remove your current items first.',true);return;}if((cart[id]||0)>=Math.min(20,m.stock)){toast('Stock limit reached (maximum 20 per item).',true);return;}cart[id]=(cart[id]||0)+1;requestKey=null;renderCart();});
$('cart-items').addEventListener('click',e=>{const b=e.target.closest('[data-quantity]');if(!b||busy)return;const id=b.dataset.quantity;cart[id]=Math.min(20,cart[id]+Number(b.dataset.delta));if(cart[id]<=0)delete cart[id];requestKey=null;renderCart();});
$('point').addEventListener('change',()=>{requestKey=null;});
$('contact-phone').addEventListener('input',()=>{requestKey=null;});
$('checkout').addEventListener('submit',async e=>{e.preventDefault();if(busy||!Object.keys(cart).length)return;busy=true;renderCart();$('point').disabled=true;$('contact-phone').disabled=true;requestKey=requestKey||crypto.randomUUID();try{const result=await api('orders','POST',{point:$('point').value,phone:$('contact-phone').value,items:Object.entries(cart).map(([id,quantity])=>({id:Number(id),quantity})),request_key:requestKey});cart={};requestKey=null;showTab(true);await loadOrders();await refreshMenu();toast(`Order #${result.id} placed. Pay cash on delivery.`);}catch(err){toast(err.message,true);await refreshMenu();}finally{busy=false;$('point').disabled=false;$('contact-phone').disabled=false;renderCart();}});
$('orders-list').addEventListener('click',async e=>{const b=e.target.closest('[data-order]');if(!b)return;b.disabled=true;b.blur();try{await api(`orders/${b.dataset.order}/status`,'POST',{status:b.dataset.status});await loadOrders();toast('Order status updated.');}catch(err){toast(err.message,true);await loadOrders();}finally{b.disabled=false;}});
$('orders-list').addEventListener('submit',async e=>{const form=e.target.closest('[data-cancel]');if(!form)return;e.preventDefault();const button=e.submitter;button.disabled=true;try{await api(`orders/${form.dataset.cancel}/status`,'POST',{status:'cancelled',reason:form.elements.reason.value});document.activeElement.blur();await loadOrders();await refreshMenu();toast('Order cancelled. Reserved stock has been returned.');}catch(err){toast(err.message,true);}finally{button.disabled=false;}});
$('menu-tab').addEventListener('click',()=>showTab(false));$('orders-tab').addEventListener('click',()=>{showTab(true);loadOrders();});$('refresh').addEventListener('click',loadOrders);
function registrationDomain() {
 const role=$('register-role').value, domain=domains[role];
 const merchant=role==='restaurant';
 $('register-shop').hidden=!merchant;
 $('register-shop-name').disabled=!merchant;
 $('register-shop-name').required=merchant;
 $('register-note').textContent=['student','staff'].includes(role)?'Domain check only. Email verification is simulated; no email is sent.':'Classroom demo accounts only. No real merchant or deliverer approval.';
 $('register-email').pattern=`[a-zA-Z0-9]+(?:[._+\\-][a-zA-Z0-9]+)*@${domain.replaceAll('.','\\.')}`;
 $('email-help').textContent=`Use your @${domain} email.`;
 $('register-email').setCustomValidity('');
}
$('auth-toggle').addEventListener('click',()=>{
 const registering=$('register-form').hidden;
 $('register-form').hidden=!registering;$('login-form').hidden=registering;
 $('auth-title').textContent=registering?'Create an account':'Sign in';
 $('auth-toggle').textContent=registering?'Already registered? Sign in':'New user? Create an account';
 registrationDomain();
});
$('register-role').addEventListener('change',registrationDomain);
$('register-email').addEventListener('input',()=>{$('register-email').setCustomValidity('');});
$('register-form').addEventListener('submit',async e=>{
 e.preventDefault();const button=e.submitter;
 const role=$('register-role').value,email=$('register-email').value.trim().toLowerCase();
 const domain=domains[role];
 if(!new RegExp('^[a-z0-9]+(?:[._+\\-][a-z0-9]+)*@'+domain.replaceAll('.','\\.')+'$').test(email)){
  $('register-email').setCustomValidity(`Use an @${domain} email.`);$('register-email').reportValidity();return;
 }
 button.disabled=true;
 try{await api('register','POST',{role,email,name:$('register-name').value,phone:$('register-phone').value,password:$('register-password').value,restaurant_name:$('register-shop-name').value});$('register-form').reset();registrationDomain();cart={};await sessionInfo();toast(['student','staff'].includes(role)?'Account created. Complete mock email verification to order.':'Account created. You can now use your demo account.');}
 catch(err){toast(err.message,true);}finally{button.disabled=false;}
});
async function refreshMenu(){
 if(!user)return;const latest=(await api('menu')).items;
 if(JSON.stringify(latest)!==JSON.stringify(menu)){menu=latest;renderMenu();renderCart();}
}
async function loadMerchant(){
 const result=await api('merchant');
 $('merchant-name').textContent=`${result.restaurant.name} · ${result.restaurant.is_open?'Open now':'Closed now'} · HKMU campus merchant`;
 $('opens-at').value=result.restaurant.opens_at;$('closes-at').value=result.restaurant.closes_at;
 $('merchant-items').innerHTML=result.items.map(m=>`<form class="menu-editor" data-menu-id="${m.id}" data-version="${m.version}"><label>Item name<input name="name" value="${escapeHTML(m.name)}" maxlength="80" required></label><label>Description<input name="description" value="${escapeHTML(m.description)}" maxlength="200" required></label><label>Price (HK$)<input name="price" type="number" min="0.01" max="1000" step="0.01" value="${(m.price_cents/100).toFixed(2)}" required></label><label>Stock<input name="stock" type="number" min="0" max="10000" step="1" value="${m.stock}" required></label><button class="primary" type="submit">Save item</button><small>${m.stock>0?'Available':'Unavailable'}</small></form>`).join('');
}
async function saveItem(form,button){
 button.disabled=true;const fields=form.elements;
 try{
  await api(`merchant/menu${form.dataset.menuId?'/'+form.dataset.menuId:''}`,'POST',{name:fields.name.value,description:fields.description.value,price_cents:Math.round(Number(fields.price.value)*100),stock:Number(fields.stock.value),version:Number(form.dataset.version)});
  if(!form.dataset.menuId)form.reset();await loadMerchant();await refreshMenu();toast('Menu saved.');
 }catch(err){toast(err.message,true);}finally{button.disabled=false;}
}
$('merchant-items').addEventListener('submit',e=>{e.preventDefault();saveItem(e.target,e.submitter);});
$('add-menu-form').addEventListener('submit',e=>{e.preventDefault();saveItem(e.target,e.submitter);});
$('reload-merchant').addEventListener('click',()=>loadMerchant().catch(e=>toast(e.message,true)));
$('hours-form').addEventListener('submit',async e=>{
 e.preventDefault();const button=e.submitter;button.disabled=true;
 try{await api('merchant/hours','POST',{opens_at:$('opens-at').value,closes_at:$('closes-at').value});await refreshMenu();toast('Opening hours saved.');}
 catch(err){toast(err.message,true);}finally{button.disabled=false;}
});
registrationDomain();
sessionInfo().catch(e=>toast(`Unable to load the app: ${e.message}`,true));
setInterval(()=>{loadOrders();refreshMenu().catch(()=>{});},4000);
