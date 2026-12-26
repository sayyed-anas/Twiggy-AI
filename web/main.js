const $ = (s) => document.querySelector(s),
  dialog = $("dialog"),
  content = $("#content"),
  feed = $("#feed");
let token = localStorage.twiggyVerified || "",
  state,
  busy = false,
  audio = false,
  invite = location.hash.slice(1),
  timer;
window.addEventListener("storage", (event) => {
  if (event.key === "twiggyVerified") {
    location.reload();
  }
});
const esc = (s) =>
  String(s)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
function notice(t) {
  clearTimeout(timer);
  let el = dialog.open ? $("#alert") : $("#notice");
  el.textContent = t;
  timer = setTimeout(() => (el.textContent = ""), 4500);
}
function modal(title, html) {
  $("#title").textContent = title;
  content.innerHTML = html + '<p id="alert" class="warn"></p>';
  dialog.showModal();
}
$("#close").onclick = () => dialog.close();
async function api(path, data, method = data ? "POST" : "GET") {
  const headers = {
    "Content-Type": "application/json",
  };

  const isAuthRoute = ["login", "signup", "verify"].includes(path);

  if (token && !isAuthRoute) {
    headers.Authorization = "Bearer " + token;
  }

  const res = await fetch("/api/" + path, {
    method,
    headers,
    body: data ? JSON.stringify(data) : undefined,
  });

  if (!res.ok) {
    const error = await res.json().catch(() => ({}));

    if (res.status === 401 && !isAuthRoute) {
      if (localStorage.getItem("twiggyVerified") === token) {
        localStorage.removeItem("twiggyVerified");
      }

      location.reload();
    }

    throw new Error(error.error || error.detail || "Request failed");
  }

  if (["events", "chat"].includes(path)) return res;

  if (res.status === 204) return null;

  return res.json();
}
const tool = (name, args = {}) => api("tools/" + name, args);
window.onunhandledrejection = (e) => notice(e.reason.message);
function bubble(t, mine = false) {
  let el = document.createElement("div");
  el.className = "bubble" + (mine ? " mine" : "");
  el.textContent = t;
  feed.append(el);
  bottom();
  return el;
}
function bottom() {
  feed.scrollTop = feed.scrollHeight;
}
function draw(next) {
  let { profile: p, cart: c, orders, period } = next;
  if (state)
    for (let o of orders) {
      let old = state.orders.find((x) => x.order_id === o.order_id);
      if (old && old.status !== o.status)
        bubble(o.order_id + " · " + o.status.replaceAll("_", " "));
    }
  state = next;
  $("#where").textContent = "⌖ " + p.city + " ▾";
  $("#prefs").textContent =
    p.diet +
    " · ₹" +
    p.budget +
    " budget · " +
    (p.allergens.length
      ? "Avoid " + p.allergens.join(", ")
      : "Edit preferences →");
  $("#timely").textContent =
    "✳ " + period[0].toUpperCase() + period.slice(1) + " picks";
  $("#timely").dataset.prompt = "Suggest something for " + period;
  $("#count").textContent = c.items.reduce((s, i) => s + i.quantity, 0);
  $("#items").innerHTML =
    c.items
      .map(
        (i) =>
          `<div class="item"><b>${esc(i.name)}</b><div class="muted">${esc(i.restaurant)} · ${i.eta} min</div><div class="row"><div><button data-id="${i.id}" data-n="${i.quantity - 1}">−</button> ${i.quantity} <button data-id="${i.id}" data-n="${i.quantity + 1}">+</button></div>₹${i.quantity * i.price}</div></div>`,
      )
      .join("") ||
    `<div class="empty"><svg width="90" height="80" viewBox="0 0 90 80" fill="none" stroke="#20523a" stroke-width="3" stroke-linejoin="round"><circle cx="45" cy="40" r="39" fill="#eef4e8" stroke="none"/><path d="M24 30h42l4 35H20z" fill="#f7cb93"/><path d="M35 35V23a10 10 0 0 1 20 0v12M37 46q8 15 16 0"/><path d="M65 11l6 9m7-11-2 9" stroke="#c14621"/></svg><b>Your cart is empty</b>Ask Genie or <button id="explore">browse the menu →</button></div>`;
  if (c.over_budget || c.high_value)
    $("#items").innerHTML += '<p class="warn">Extra confirmation required</p>';
  $("#total").textContent = "₹" + c.total;
  $("#preview").disabled = !c.items.length;

  renderOrders(orders);
}

// The server owns the current stage. Only the estimated times use the ETA ratios.
const phases = [
  ["PLACED", "Order placed", "Waiting for the restaurant", 0],
  ["ACCEPTED", "Order accepted", "The restaurant confirmed your order", 4],
  ["PREPARING", "Preparing your food", "The kitchen is cooking your meal", 10],
  ["OUT_FOR_DELIVERY", "Out for delivery", "Your order is on its way", 40],
  ["DELIVERED", "Delivered", "Your order has arrived", 60],
];
const clock = new Intl.DateTimeFormat("en-IN", {
  hour: "numeric",
  minute: "2-digit",
  hour12: true,
  timeZone: "Asia/Kolkata",
});
const calendar = new Intl.DateTimeFormat("en-IN", {
  day: "numeric",
  month: "short",
  timeZone: "Asia/Kolkata",
});
const activeOrder = (o) => !["DELIVERED", "CANCELLED"].includes(o.status);
const labelFor = (o) =>
  phases.find((p) => p[0] === o.status)?.[1] || "Cancelled";
const timeAt = (o, offset) =>
  clock.format((o.placed_at + o.eta * offset) * 1000);
const orderArt = `<svg class="order-art" aria-hidden="true" viewBox="0 0 100 82" fill="none" stroke="#173f32" stroke-width="3" stroke-linecap="round" stroke-linejoin="round">
<circle cx="54" cy="41" r="37" fill="#ffce93" stroke="none"/>
<path d="M9 67h83M5 47h9M1 54h9M80 20v10m-5-5h10M13 23v6m-3-3h6"/>
<path d="M21 58q0-26 28-26t29 26z" fill="#fff9e8"/>
<path d="M30 49q3-7 11-10" stroke="#e67546" stroke-width="4"/>
<path d="M45 31v-4q4-6 9 0v4" fill="#fff9e8"/>
<path d="M14 58h71l-6 8H20z" fill="#eb7548"/>
<path d="M34 23q-4-3 0-7t0-7M59 21q-4-3 0-7t0-7" stroke-width="2.5"/>
</svg>`;

function renderOrders(orders) {
  const list = $("#orders");
  const live = orders.filter(activeOrder);
  const previous = orders.filter((o) => !activeOrder(o));
  const card = (
    o,
  ) => `<button class="order-card ${activeOrder(o) ? "ongoing" : "past"}" data-track="${esc(o.order_id)}">
    <span class="order-line"><b>${labelFor(o)}</b><span>₹${o.total}</span></span>
    <span class="order-food">${esc(o.items.map((i) => i.name).join(", "))}</span>
    <span class="order-line"><span>${activeOrder(o) ? "ETA " + timeAt(o, 60) + " IST" : calendar.format(o.placed_at * 1000)}</span><b>Track order →</b></span></button>`;
  list.innerHTML =
    (live.length ? "<h3>Active orders</h3>" + live.map(card).join("") : "") +
    (previous.length
      ? "<h3>Order history</h3>" + previous.map(card).join("")
      : "");
  if (live.length && !state.cart.items.length) list.parentNode.prepend(list);
  else list.parentNode.append(list);
  const panel = $("#order-timeline");
  if (dialog.open && panel) {
    const latest = orders.find((o) => o.order_id === panel.dataset.order);
    if (latest && panel.dataset.status !== latest.status)
      renderTimeline(latest);
  }
}
function openTracker(id) {
  const o = state.orders.find((x) => x.order_id === id);
  if (!o) return notice("This order is outside the recent order history.");
  modal("Order status", '<div id="order-timeline" aria-live="polite"></div>');
  renderTimeline(o);
  dialog.scrollTop = 0;
}
function renderTimeline(o) {
  const panel = $("#order-timeline");
  panel.dataset.order = o.order_id;
  panel.dataset.status = o.status;
  const cancelled = o.status === "CANCELLED";
  const index = phases.findIndex((p) => p[0] === o.status);
  const steps = cancelled
    ? [
        phases[0],
        [
          "CANCELLED",
          "Order cancelled",
          "This order will not be delivered.",
          null,
        ],
      ]
    : phases;
  const current = cancelled ? 1 : index;
  const rows = steps
    .map(([key, name, desc, offset], i) => {
      const mode =
        i < current || (i === current && key === "DELIVERED")
          ? "done"
          : i === current
            ? "now"
            : "later";
      const date = offset === null ? "" : timeAt(o, offset);
      return `<li class="${mode}" ${i === current ? 'aria-current="step"' : ""}>
      <span class="marker" aria-hidden="true">${mode === "done" ? "✓" : key === "CANCELLED" ? "×" : ""}</span>
      <div><b>${name}</b>${i === current ? `<p>${desc}</p>` : ""}</div>
      <span class="phase-time">${i > current ? "Est. " : ""}${date}</span>
    </li>`;
    })
    .join("");
  panel.innerHTML = `
    <div class="eta-banner ${cancelled ? "halt" : ""}"><div>
    <span>${activeOrder(o) ? "Estimated arrival" : cancelled ? "Order cancelled" : "Delivered"}</span>
    <strong>${cancelled ? "₹" + o.total : timeAt(o, 60)}</strong>
    <small>${cancelled ? "Delivery stopped" : calendar.format((o.placed_at + o.eta * 60) * 1000) + " · IST · " + o.eta + " min ETA"}</small>
    </div>${cancelled ? "" : orderArt}</div>
    <div class="receipt-ref"><span>${esc(o.order_id)}</span><span>${calendar.format(o.placed_at * 1000)} · IST</span></div>
    <ol class="order-steps ${cancelled ? "stopped" : ""}" aria-label="Delivery progress">${rows}</ol>
    <div class="receipt">${o.items.map((i) => `<div class="order-line"><div><b>${i.quantity} × ${esc(i.name)}</b><small>${esc(i.restaurant)}</small></div><b>₹${i.quantity * i.price}</b></div>`).join("")}<div class="order-line"><b>Order total</b><b>₹${o.total}</b></div></div>
    ${["PLACED", "ACCEPTED"].includes(o.status) ? '<button id="cancel-current">Cancel order</button>' : ""}
    <small class="sim-note">Simulated delivery · Times follow your order ETA</small>`;
  const cancel = $("#cancel-current");
  if (cancel)
    cancel.onclick = async () => {
      if (!confirm("Cancel order " + o.order_id + "?")) return;
      cancel.disabled = true;
      try {
        await tool("cancel_order", { order_id: o.order_id });
        await refresh();
      } catch (e) {
        cancel.disabled = false;
        notice(e.message);
        await refresh();
      }
    };
}

async function refresh() {
  draw(await api("me"));
}
async function stream(res, onLine) {
  let buf = "";
  for await (let chunk of res.body.pipeThrough(new TextDecoderStream())) {
    buf += chunk;
    let lines = buf.split("\n");
    buf = lines.pop();
    for (let l of lines) if (l) onLine(l);
  }
}
async function events() {
  while (true) {
    try {
      await stream(await api("events"), (line) => {
        if (line.startsWith("data: ")) draw(JSON.parse(line.slice(6)));
      });
    } catch {}
    await new Promise((r) => setTimeout(r, 1800));
  }
}
async function send(text) {
  if (!text.trim() || busy) return;
  document.querySelectorAll("[data-approval]").forEach((el) => el.remove());
  busy = true;
  $("#send").disabled = true;
  $("#msg").value = "";
  bubble(text, true);
  let trace = document.createElement("div");
  trace.className = "trace";
  feed.append(trace);
  let showTracking = false;
  let reply = bubble("…"),
    words = "",
    calls = [];
  try {
    await stream(await api("chat", { text }), (line) => {
      let x = JSON.parse(line);
      if (x.tool) {
        calls.push(x.tool.replaceAll("_", " "));
        trace.textContent = calls.join(" → ");
      }
      if (x.delta) {
        words += x.delta;
        reply.textContent = words;
      }
      if (x.done === "placed" || x.done === "status") showTracking = true;
      if (x.done === "preview") {
        let controls = document.createElement("div");
        controls.className = "chips";
        controls.innerHTML = "<button>Yes</button><button>No</button>";
        controls.onclick = (e) => {
          if (e.target.tagName === "BUTTON" && !busy) {
            controls.remove();
            send(e.target.textContent);
          }
        };
        feed.append(controls);
        controls.dataset.approval = "true";
      }
      bottom();
    });
    if (audio) speechSynthesis.speak(new SpeechSynthesisUtterance(words));
    await refresh();
    if (showTracking) {
      const match = state.orders.find((o) => words.includes(o.order_id));
      if (match) {
        const view = document.createElement("button");
        view.className = "outline";
        view.dataset.track = match.order_id;
        view.textContent = "View order status →";
        reply.after(view);
        if (!dialog.open) openTracker(match.order_id);
      }
    }
  } catch (e) {
    reply.textContent = e.message;
  } finally {
    busy = false;
    $("#send").disabled = false;
    bottom();
  }
}
$("#chat").onsubmit = (e) => {
  e.preventDefault();
  send($("#msg").value);
};
$("#preview").onclick = () => send("preview");
$("#speaker").onclick = () => {
  if (!window.speechSynthesis) return notice("Speech unavailable");
  audio = !audio;
  if (!audio) speechSynthesis.cancel();
  $("#speaker").textContent = audio ? "Audio on" : "Audio off";
};
$("#mic").onclick = () => {
  let Speech = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (!Speech) return notice("Speech recognition unavailable. Try Chrome.");
  let r = new Speech();
  r.lang = "en-IN";
  r.onresult = (e) => {
    $("#msg").value = e.results[0][0].transcript;
    $("#msg").focus();
  };
  r.onerror = (e) => notice(e.error);
  r.onstart = () => ($("#msg").placeholder = "Listening…");
  r.onend = () => ($("#msg").placeholder = "Ask Genie…");
  r.start();
};
document.addEventListener("click", async (e) => {
  let d = e.target.dataset;
  if (d.prompt) send(d.prompt);
  if (d.id) {
    await tool("update_cart", { dish_id: d.id, quantity: +d.n });
    await refresh();
  }
  const track = e.target.closest("[data-track]");
  if (track) openTracker(track.dataset.track);
  if (e.target.id === "explore") browse();
});
async function browse() {
  modal(
    invite ? "Add to group cart" : "Explore " + state.profile.city,
    '<input id="filter" placeholder="Search by dish or restaurant"><div id="list">Finding dishes…</div>',
  );
  let rows = (await tool("search_restaurants")).restaurants.flatMap(
    (r) => r.matches,
  );
  function populate() {
    let q = $("#filter").value.toLowerCase();
    $("#list").innerHTML =
      rows
        .filter((d) => (d.name + " " + d.restaurant).toLowerCase().includes(q))
        .map(
          (d) =>
            `<div class="item"><div class="row"><b>${esc(d.name)} · ₹${d.price}</b><button data-add="${d.id}">+ Add</button></div>${esc(d.restaurant)} · ${d.eta} min<div class="muted">${d.veg_type} · Spice ${d.spice_level}/5 · ${d.allergens.join(", ") || "No allergens listed"}</div></div>`,
        )
        .join("") || "No matches";
  }
  $("#filter").oninput = populate;
  populate();
  $("#list").onclick = async (e) => {
    let dish_id = e.target.dataset.add;
    if (!dish_id) return;
    if (invite) {
      await api("contribute", { dish_id, quantity: 1, invite });
      notice("Added to the host’s cart");
    } else {
      await tool("add_to_cart", { dish_id });
      await refresh();
      dialog.close();
      notice("Added to cart");
    }
  };
}
$("#browse").onclick = browse;
$("#group").onclick = async () => {
  if (invite) {
    modal(
      "Group order",
      'Menu additions go to the host. Chat uses your personal cart.<button id="leave" class="primary">Leave group</button>',
    );
    $("#leave").onclick = () => {
      location.hash = "";
      location.reload();
    };
    return;
  }
  modal(
    "Group order",
    'Anyone with this link can add eligible dishes for one hour. Only you can check out. Creating a link revokes your previous one.<button class="primary" id="share">Create link</button><input id="link" readonly hidden><button id="revoke">Revoke link</button>',
  );
  $("#share").onclick = async () => {
    let link = location.origin + "/#" + (await api("share", {})).invite;
    $("#link").hidden = false;
    $("#link").value = link;
    $("#link").select();
    try {
      await navigator.clipboard.writeText(link);
      notice("Link copied");
    } catch {
      notice("Copy the selected link");
    }
  };
  $("#revoke").onclick = async () => {
    await api("share", null, "DELETE");
    dialog.close();
    notice("Link revoked");
  };
};
$("#where").onclick = () => {
  let p = state.profile;
  modal(
    "Your preferences",
    `<form id="profile">City<select name="city">${["Bengaluru", "Mumbai", "Hyderabad", "Delhi", "Pune", "Chennai"].map((c) => "<option>" + c + "</option>").join("")}</select>Delivery address<input required name="address">Diet<select name="diet"><option>veg</option><option>jain</option><option>nonveg</option><option>eggetarian</option></select>Budget in ₹<input name="budget" type="number" min="1" required>Allergens, comma separated<input name="allergens" placeholder="peanut, soy"><div class="muted">peanut, tree_nut, shellfish, dairy, gluten, soy, egg</div><p>Optional delivery coordinates for ETA</p><div class="row"><input name="lat" placeholder="Latitude" type="number" step="any"><input name="lng" placeholder="Longitude" type="number" step="any"></div><button class="primary">Save preferences</button></form>`,
  );
  let form = $("#profile");
  for (let k in p) form.elements[k].value = p[k] ?? "";
  form.onsubmit = async (e) => {
    e.preventDefault();
    let data = Object.fromEntries(new FormData(form));
    data.allergens = data.allergens
      .split(",")
      .map((a) => a.trim())
      .filter(Boolean);
    for (let k of ["lat", "lng"]) if (!data[k]) data[k] = null;
    await api("profile", data, "PUT");
    dialog.close();
    await refresh();
  };
};
$("#prefs").onclick = $("#where").onclick;
function showAuth(signup = false) {
  modal(
    signup ? "Create your account" : "Sign in to Twiggy",
    `<form id="auth"><p>Verify your email to access your cart and orders.</p>
    <label>Email<input type="email" autocomplete="email" name="email" required></label>
    <label>Password<input type="password" autocomplete="${signup ? "new-password" : "current-password"}" name="password" minlength="8" placeholder="At least 8 characters" required></label>
    ${
      signup
        ? `<label>Delivery address<input name="address" minlength="6" required autocomplete="street-address"></label>
    <div class="row"><label>City<select name="city">${["Bengaluru", "Mumbai", "Hyderabad", "Delhi", "Pune", "Chennai"].map((c) => "<option>" + c + "</option>").join("")}</select></label>
    <label>Diet<select name="diet"><option>veg</option><option>jain</option><option>nonveg</option><option>eggetarian</option></select></label></div>
    <label>Budget in ₹<input type="number" min="1" name="budget" value="500" required></label>
    <label>Allergens, comma separated<input name="allergens" placeholder="peanut, dairy, soy"></label>`
        : ""
    }
    <button class="primary" id="requestCode">Send verification code</button></form>
    <button id="switch">${signup ? "Already registered? Sign in" : "Create account"}</button>`,
  );
  $("#switch").onclick = () => showAuth(!signup);
  $("#auth").onsubmit = async (e) => {
    e.preventDefault();
    const { email, password, ...profile } = Object.fromEntries(
      new FormData(e.target),
    );
    if (signup)
      profile.allergens = profile.allergens
        .split(",")
        .map((x) => x.trim())
        .filter(Boolean);
    let btn = $("#requestCode");
    btn.disabled = true;
    btn.textContent = "Sending…";
    try {
      let r = await api(signup ? "signup" : "login", {
        email,
        password,
        ...(signup ? { profile } : {}),
      });
      modal(
        "Verify your email",
        `<form id="verify"><p>${r.channel === "terminal" ? "Local demo only. Read the code in your server terminal." : "Enter the six-digit code sent to " + esc(email) + "."}</p><label>Code · expires in 5 minutes<input name="code" inputmode="numeric" pattern="[0-9]{6}" autocomplete="one-time-code" maxlength="6" required></label><button class="primary">Verify and continue</button></form><button id="back">Back to sign in</button>`,
      );
      $("#back").onclick = () => showAuth(signup);
      $("#verify").onsubmit = async (event) => {
        event.preventDefault();

        const form = event.target;
        const code = new FormData(form).get("code").trim();
        const btn = form.querySelector("button");

        if (!/^\d{6}$/.test(code)) {
          notice("Enter a valid six-digit OTP");
          return;
        }

        btn.disabled = true;
        btn.textContent = "Verifying...";

        try {
          const result = await api("verify", {
            challenge: r.challenge,
            code,
          });

          if (typeof result?.token !== "string" || !result.token.trim()) {
            throw new Error("Authentication token missing");
          }

          token = result.token;

          localStorage.setItem("twiggyVerified", token);

          location.reload();
        } catch (error) {
          notice(error.message);
        } finally {
          btn.disabled = false;
          btn.textContent = "Verify and continue";
        }
      };
    } finally {
      btn.disabled = false;
      btn.textContent = "Send verification code";
    }
  };
}
$("#account").onclick = () => {
  if (!state) return showAuth();
  modal("Account", '<button id="out" class="primary">Sign out</button>');
  $("#out").onclick = async () => {
    await api("logout", {});
    localStorage.removeItem("twiggyVerified");
    location.reload();
  };
};
dialog.addEventListener("cancel", (e) => {
  if (!state) e.preventDefault();
});
async function init() {
  localStorage.removeItem("twiggy");
  localStorage.removeItem("member");
  $("main").inert = true;
  $("#close").hidden = true;
  if (!token) {
    showAuth();
    return;
  }
  await refresh();
  $("main").inert = false;
  $("#close").hidden = false;
  $("#account").textContent = "Account";
  events();
  if (invite) {
    bubble(
      "Group invite active. Set your city and dietary preferences first, then use Menu to add to your friend’s cart.",
    );
    $("#browse").textContent = "Group menu";
  }
}
init().catch((error) => {
  console.error("Initialization failed:", error.message);

  modal(
    "Connection error",
    `<p>Unable to load your account.</p>
     <button id="retry">Try Again</button>`,
  );

  $("#retry").onclick = () => location.reload();
});
// Original vector illustration of a thali.
function thali() {
  let seed = 7;
  function rnd() {
    seed = (seed * 16807) % 2147483647;
    return seed / 2147483647;
  }
  let art =
    '<svg viewBox="-205 -205 410 410"><circle r="198" fill="#fff8e9"/><circle r="182" fill="none" stroke="#27604c" stroke-width="3"/><circle r="173" fill="#174838"/>';
  for (let i = 0; i < 94; i++)
    art +=
      '<path transform="rotate(' +
      (i * 360) / 94 +
      ')" d="M-2 -166l2 7 2-7" stroke="#78a787" fill="none"/>';
  art +=
    '<circle r="151" fill="#a43419"/><path d="M-10 -151A151 151 0 0 0 -12 151Q-72 98 -28 49T-10 -151" fill="#fff1cc"/>';
  for (let i = 0; i < 680; i++) {
    let x = rnd() * 135 - 149,
      y = rnd() * 300 - 150;
    if (x * x + y * y > 21400) continue;
    art += `<ellipse transform="translate(${x} ${y}) rotate(${rnd() * 180})" rx="6" ry="2" fill="${["#efcd91", "#fffdf3", "#ffe9bc", "#eabc70"][i % 4]}"/>`;
  }
  for (let [x, y] of [
    [12, -113],
    [66, -93],
    [107, -44],
    [44, -41],
    [-7, -55],
    [90, 12],
    [23, 18],
    [113, 58],
    [55, 73],
    [0, 80],
    [42, 116],
  ]) {
    art += `<g transform="translate(${x} ${y}) rotate(${rnd() * 75})"><rect x="-23" y="-21" width="47" height="48" rx="9" fill="#711e0c"/><rect x="-23" y="-26" width="46" height="44" rx="7" fill="#f47d27" stroke="#d94e1b" stroke-width="4"/><path d="M-15 8V-17H12" stroke="#ffc265" stroke-width="5" fill="none" stroke-linecap="round"/></g>`;
  }
  for (let i = 0; i < 35; i++) {
    let x = rnd() * 207 - 89,
      y = rnd() * 270 - 135;
    if (x * x + y * y > 20000) continue;
    art += `<path transform="translate(${x} ${y}) rotate(${rnd() * 360})" fill="${i % 2 ? "#6ba33b" : "#338046"}" d="M0 0Q-25 -8 -12 -15Q-10 -27 0 -14Q16 -20 10 -9Z"/>`;
  }
  art +=
    '<g transform="translate(-94 69)"><circle r="48" fill="#faf4e1"/><circle r="41" fill="#8bb539"/><circle r="36" fill="#ffed83"/><path d="M0 -37V37M-37 0H37M-26 -26L26 26M-26 26L26 -26" stroke="#fffbe2" stroke-width="4"/></g>';
  for (let i = 0; i < 3; i++)
    art += `<circle cx="${-66 + i * 19}" cy="${-84 - i * 11}" r="33" fill="none" stroke="#d97aa0" stroke-width="8"/><circle cx="${-66 + i * 19}" cy="${-84 - i * 11}" r="31" fill="none" stroke="#ffdbeb" stroke-width="4"/>`;
  $("#plate").innerHTML = art + "</svg>";
}
thali();
