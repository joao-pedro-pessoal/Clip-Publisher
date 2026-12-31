"use strict";

const states = {
  pendente: "Pendente", em_revisao: "Em revisão", aprovado: "Aprovado",
  agendado: "Agendado", publicado: "Publicado", erro: "Erro"
};
const platforms = { tiktok: "TikTok", instagram: "Instagram" };
const byId = id => document.getElementById(id);
const slotTime = new Intl.DateTimeFormat("pt-PT", {
  timeZone: "Europe/Lisbon", dateStyle: "medium", timeStyle: "short"
});
let clips = [];
let selected;
let busy = false;

function el(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function button(label, onClick, className) {
  const node = el("button", label, className);
  node.onclick = onClick;
  return node;
}

function destination(clip, item) {
  const row = el("section", undefined, "destination");
  const info = el("div");
  const name = platforms[item.platform] + " " + item.account;
  const time = item.slot ? slotTime.format(new Date(item.slot)) : "";
  info.append(el("strong", name), el("span", states[item.state], "state " + item.state));
  if (time) info.append(el("p", time + " · Lisboa"));
  if (item.error) info.append(el("p", item.error, "error"));
  if (item.public_url) info.append(el("p", item.public_url));
  if (item.approved_copy && JSON.stringify(item.approved_copy) !== JSON.stringify(clip.dot)) {
    info.append(el("p", "Texto aprovado · " + JSON.stringify(item.approved_copy)));
  }
  const actions = el("div", undefined, "actions");
  function add(label, action, secondary) {
    actions.append(button(label, () => {
      if (action === "approve" && !confirm(
        "Confirmas o vídeo e o texto para " + name + " em " + time + " (Lisboa)?"
      )) return;
      refresh({ sha256: clip.sha256, platform: item.platform, revision: item.revision, action });
    }, secondary ? "" : "primary"));
  }
  if (["em_revisao", "aprovado", "agendado"].includes(item.state)) add("Repor", "reset", true);
  if (item.state === "pendente" && clip.dot) add("Rever", "review");
  if (item.state === "em_revisao") add("Aprovar", "approve");
  if (item.state === "aprovado") add("Agendar localmente", "schedule");
  row.append(info, actions);
  return row;
}

function renderDetail(clip) {
  const detail = byId("detail");
  if (!clip) {
    detail.replaceChildren(el("h2", clips.length ? "Sem resultados" : "A fila está vazia"),
      el("p", clips.length ? "Escolhe outro estado." : "Coloca o MP4 e o JSON associado em clips/inbox/."));
    return;
  }
  const preview = el("section", undefined, "preview");
  if (clip.media && clip.available) {
    const video = detail.querySelector("video") || el("video");
    if (video.dataset.sha !== clip.sha256) {
      video.dataset.sha = clip.sha256;
      video.controls = true;
      video.playsInline = true;
      video.preload = "metadata";
      video.src = "/video/" + clip.sha256;
    }
    preview.append(video);
  }
  const copy = el("div");
  copy.append(el("h2", clip.name));
  if (clip.media) {
    const m = clip.media;
    copy.append(el("p", m.width + " × " + m.height + " · " + m.duration_seconds.toFixed(1)
      + " s · " + m.video_codec, "meta"));
  }
  if (clip.issue) copy.append(el("p", clip.issue, "error"));
  copy.append(el("h3", "Texto do Dot"));
  if (clip.dot) {
    copy.append(el("strong", clip.dot.title), el("p", clip.dot.caption, "caption"),
      el("p", clip.dot.hashtags.join(" "), "tags"));
  } else {
    copy.append(el("p", "À espera de título, legenda e hashtags."));
  }
  const meta = el("details");
  meta.append(el("summary", "Metadados e avisos"),
    el("pre", JSON.stringify({ sha256: clip.sha256,
      metadata: clip.metadata, media: clip.media, warnings: clip.warnings
    }, null, 2)));
  copy.append(meta);
  preview.append(copy);
  detail.replaceChildren(preview, ...clip.deliveries.map(item => destination(clip, item)));
}

function render() {
  const filter = byId("filter").value;
  const visible = clips.filter(c => !filter || c.deliveries.some(d => d.state === filter));
  byId("count").textContent = visible.length;
  if (!visible.some(c => c.sha256 === selected)) selected = visible[0]?.sha256;
  byId("list").replaceChildren(...visible.map(clip => {
    const node = button("", () => {
      selected = clip.sha256;
      render();
    }, "clip");
    node.setAttribute("aria-pressed", String(selected === clip.sha256));
    node.append(el("strong", clip.name));
    for (const d of clip.deliveries) {
      node.append(el("span", platforms[d.platform] + " · " + states[d.state], "state " + d.state));
    }
    return node;
  }));
  renderDetail(visible.find(c => c.sha256 === selected));
}

async function refresh(change) {
  if (busy) return;
  busy = true;
  byId("refresh").disabled = true;
  const error = byId("error");
  try {
    const response = change
      ? await fetch("/api/review", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(change)
      })
      : await fetch("/api/queue");
    if (!response.ok) {
      const problem = await response.json().catch(() => ({}));
      throw new Error(problem.error || "Acesso indisponível. Volta a autenticar-te.");
    }
    const data = await response.json();
    if (change || !byId("detail").childElementCount || JSON.stringify(data) !== JSON.stringify(clips)) {
      clips = data;
      render();
    }
    error.hidden = true;
  } catch (e) {
    error.textContent = e.message;
    error.hidden = false;
  } finally {
    byId("refresh").disabled = false;
    busy = false;
  }
}

for (const [value, label] of Object.entries(states)) byId("filter").add(new Option(label, value));
byId("filter").onchange = render;
byId("refresh").onclick = () => refresh();
refresh();
setInterval(() => { if (!document.hidden) refresh(); }, 30000);
