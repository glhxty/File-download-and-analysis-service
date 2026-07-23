// Общие вспомогательные функции для обеих страниц.

async function api(path, opts) {
  const res = await fetch(path, opts);
  const text = await res.text();
  let data = null;
  try { data = text ? JSON.parse(text) : null; } catch { data = text; }
  if (!res.ok) throw new Error((data && data.error) || res.statusText);
  return data;
}

// Форматирует метку времени UTC (ISO) как время Новосибирска (Asia/Novosibirsk).
function toNsk(isoUtc) {
  if (!isoUtc) return "нет";
  const d = new Date(isoUtc);
  return new Intl.DateTimeFormat("ru-RU", {
    timeZone: "Asia/Novosibirsk",
    year: "numeric", month: "2-digit", day: "2-digit",
    hour: "2-digit", minute: "2-digit", second: "2-digit",
  }).format(d) + " (НСК)";
}

function el(tag, attrs = {}, children = []) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") e.className = v;
    else if (k === "text") e.textContent = v;
    else if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else e.setAttribute(k, v);
  }
  for (const c of [].concat(children)) {
    if (c) e.appendChild(typeof c === "string" ? document.createTextNode(c) : c);
  }
  return e;
}

// Показывает текущий идентификатор кандидата в шапке.
async function loadCandidate() {
  try {
    const { candidate_id } = await api("/api/candidate");
    const span = document.getElementById("cid");
    if (span) span.textContent = "id: " + candidate_id;
  } catch { /* игнорируем */ }
}
document.addEventListener("DOMContentLoaded", loadCandidate);
