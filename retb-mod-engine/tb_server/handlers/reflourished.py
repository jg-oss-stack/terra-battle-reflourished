#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Terra Battle Reflourished — Live Mod Manager Web UI & API.

Routes:
* ``GET  /reflourished``                 -> Mobile-friendly HTML Mod Manager
* ``GET  /reflourished/api/status``      -> JSON list of mods, paths & counts
* ``POST /reflourished/api/toggle/{id}`` -> Enable/disable a mod & hot-reload
* ``POST /reflourished/api/reload``      -> Rescan mods & reload GameData live
"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from tb_server.models.game_data import load_game_data
from tb_server.modules.ota_updater import check_and_apply_ota, get_ota_config, set_ota_config
from tb_server.modules.reflourished import (
    BUNDLED_MODS_DIR,
    get_external_mods_dir,
    mod_manager,
)
from tb_server.modules.sweep import list_sweepable_stages, run_sweep

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/reflourished", tags=["reflourished"])


class ToggleBody(BaseModel):
    enabled: bool


class OtaConfigBody(BaseModel):
    manifest_url: str | None = None
    enabled: bool | None = None


class SweepBody(BaseModel):
    chapter: int
    section: int
    count: int = 1


def _reload_all() -> dict[str, Any]:
    mod_manager.load()
    mod_manager.apply_server_settings()
    load_game_data()
    return _status_payload()


def _status_payload() -> dict[str, Any]:
    mods = mod_manager.all_mods()
    ext_dir = get_external_mods_dir()
    return {
        "edition": "Terra Battle Reflourished",
        "bundled_dir": str(BUNDLED_MODS_DIR),
        "external_dir": str(ext_dir) if ext_dir else None,
        "total_mods": len(mods),
        "active_mods": sum(1 for m in mods if m.enabled),
        "mods": [m.summary() for m in mods],
    }


@router.get("/api/status")
def reflourished_status() -> dict[str, Any]:
    """Return current Reflourished mod manager status."""
    return _status_payload()


@router.get("/api/news_text", response_class=HTMLResponse)
def reflourished_news_text() -> HTMLResponse:
    """Return live plain-text What's New feed built from all active OTA mods."""
    lines: list[str] = [
        "Terra Battle: Reflourished v1.1.7 (Offline)",
        "==========================================",
        "",
    ]
    entries = mod_manager.extra_news_entries()
    for item in entries:
        title = str(item.get("title") or "").strip()
        date = str(item.get("date") or "").strip()
        if title:
            lines.append(f"[{date}] {title}" if date else title)
        for bullet in item.get("lines") or []:
            lines.append(f"  • {bullet}")
        lines.append("")
    lines.extend([
        "Core QoL Active:",
        "  • Shared Job Levels (switching/unlocking jobs keeps highest level)",
        "  • Companions Unlocked From Start (all units floor at Lv. 25)",
        "  • 25% Battle-End Luck (+1.0/+2.0/+3.0) & 25% Battle-End Skill Boost (+1.0%)",
        "  • 1-Hour Trading Post Refresh + 75% Off (800 Core cap)",
        "  • 5x Character & Companion EXP + Free Stamina Refills + Daily +500 Energy",
        "  • Source & OTA: github.com/jg-oss-stack/terra-battle-reflourished",
    ])
    return HTMLResponse("\n".join(lines), media_type="text/plain; charset=utf-8")


@router.post("/api/reload")
def reflourished_reload() -> dict[str, Any]:
    """Rescan mod directories and hot-reload GameData + patchData.zip."""
    logger.info("Reflourished: hot-reload requested via API")
    return _reload_all()


@router.post("/api/toggle/{mod_id}")
def reflourished_toggle(mod_id: str, body: ToggleBody) -> dict[str, Any]:
    """Toggle a mod ON/OFF and hot-reload GameData + patchData.zip."""
    if not mod_manager.set_enabled(mod_id, body.enabled):
        raise HTTPException(status_code=404, detail=f"Unknown mod: {mod_id}")
    load_game_data()
    return _status_payload()


@router.get("/api/ota/config")
def reflourished_ota_get() -> dict[str, Any]:
    """Return current OTA manifest configuration."""
    ext_dir = mod_manager.ensure_external_dir()
    if ext_dir is None:
        raise HTTPException(status_code=500, detail="External mods dir unavailable")
    return get_ota_config(ext_dir)


@router.post("/api/ota/config")
def reflourished_ota_set(body: OtaConfigBody) -> dict[str, Any]:
    """Save OTA manifest URL or enabled toggle."""
    ext_dir = mod_manager.ensure_external_dir()
    if ext_dir is None:
        raise HTTPException(status_code=500, detail="External mods dir unavailable")
    return set_ota_config(ext_dir, manifest_url=body.manifest_url, enabled=body.enabled)


@router.post("/api/ota/check")
def reflourished_ota_check() -> dict[str, Any]:
    """Run an OTA check now and hot-reload mods if anything changed."""
    ext_dir = mod_manager.ensure_external_dir()
    if ext_dir is None:
        raise HTTPException(status_code=500, detail="External mods dir unavailable")
    res = check_and_apply_ota(ext_dir)
    if res.get("updated") or res.get("removed"):
        _reload_all()
    return {"ota": res, "status": _status_payload()}


@router.get("/api/sweep/stages")
def reflourished_sweep_stages() -> dict[str, Any]:
    """List cleared stages available for Auto-Clear / Sweep."""
    return list_sweepable_stages()


@router.post("/api/sweep/run")
def reflourished_sweep_run(body: SweepBody) -> dict[str, Any]:
    """Execute 1..10 instant Auto-Clear / Sweep runs on a cleared stage."""
    return run_sweep(body.chapter, body.section, body.count)


_HTML_PAGE = """<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Terra Battle Reflourished — Mod Manager</title>
<style>
  :root{--bg:#0d1117;--card:#161b22;--border:#30363d;--accent:#58a6ff;--ok:#3fb950;--muted:#8b949e;--text:#e6edf3}
  *{box-sizing:border-box}
  body{margin:0;padding:16px;font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;background:var(--bg);color:var(--text);max-width:760px;margin-inline:auto}
  header{display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap;margin-bottom:16px;border-bottom:1px solid var(--border);padding-bottom:12px}
  h1{margin:0;font-size:1.25rem;color:var(--accent)}
  .sub{font-size:.82rem;color:var(--muted);margin-top:4px}
  button{background:#21262d;color:var(--text);border:1px solid var(--border);border-radius:8px;padding:8px 14px;cursor:pointer;font-weight:600}
  button:hover{border-color:var(--accent)}
  button.primary{background:#1f6feb;border-color:#388bfd}
  .path-box{background:var(--card);border:1px solid var(--border);border-radius:10px;padding:10px 12px;font-size:.78rem;color:var(--muted);margin-bottom:14px;word-break:break-all}
  .card{background:var(--card);border:1px solid var(--border);border-radius:12px;padding:14px;margin-bottom:12px}
  .row{display:flex;justify-content:space-between;align-items:center;gap:10px}
  .title{font-weight:700;font-size:1rem}
  .badge{display:inline-block;font-size:.72rem;padding:2px 8px;border-radius:999px;border:1px solid var(--border);color:var(--muted);margin-left:6px}
  .badge.on{border-color:var(--ok);color:var(--ok)}
  .desc{font-size:.86rem;color:#c9d1d9;margin:8px 0}
  .chips{display:flex;flex-wrap:wrap;gap:6px;margin-top:8px}
  .chip{font-size:.74rem;background:#0d1117;border:1px solid var(--border);border-radius:6px;padding:3px 7px;color:var(--muted)}
  #toast{position:fixed;bottom:16px;right:16px;background:#1f6feb;color:#fff;padding:10px 14px;border-radius:8px;display:none;font-size:.85rem}
</style>
</head>
<body>
<header>
  <div>
    <h1>Terra Battle Reflourished</h1>
    <div class="sub">Mod Manager &amp; Live Content Loader (v1.0)</div>
  </div>
  <button class="primary" onclick="reloadMods()">Hot-Reload Mods</button>
</header>
<div class="path-box" id="paths">Cargando...</div>
<div class="card">
  <div class="row" style="margin-bottom:8px">
    <span class="title">Actualizaciones OTA (sin USB)</span>
    <button class="primary" onclick="checkOta()">Buscar OTA</button>
  </div>
  <div class="row">
    <input id="otaUrl" type="url" placeholder="https://raw.githubusercontent.com/.../manifest.json" style="flex:1;background:#0d1117;color:var(--text);border:1px solid var(--border);border-radius:8px;padding:8px 10px;font-size:.82rem">
    <button onclick="saveOta()">Guardar URL</button>
  </div>
  <div class="sub" id="otaMsg" style="margin-top:6px"></div>
</div>
<div id="list"></div>
<div id="toast"></div>
<script>
function toast(msg){const t=document.getElementById('toast');t.textContent=msg;t.style.display='block';setTimeout(()=>t.style.display='none',2200);}
function render(data){
  document.getElementById('paths').innerHTML =
    '<b>Mods activos:</b> '+data.active_mods+' / '+data.total_mods+
    '<br><b>Carpeta de mods externos:</b> <code>'+(data.external_dir||'N/A')+'</code>';
  const el=document.getElementById('list');
  if(!data.mods.length){el.innerHTML='<div class="card">No se encontraron mods.</div>';return;}
  el.innerHTML=data.mods.map(m=>{
    const chips=Object.entries(m.counts).filter(([,v])=>v>0).map(([k,v])=>'<span class="chip">'+k+': '+v+'</span>').join('');
    return '<div class="card">'+
      '<div class="row"><div><span class="title">'+m.name+'</span>'+
      '<span class="badge">v'+m.version+'</span>'+
      '<span class="badge">'+m.source+'</span>'+
      '<span class="badge '+(m.enabled?'on':'')+'">'+(m.enabled?'ACTIVO':'INACTIVO')+'</span></div>'+
      '<button onclick="toggleMod(\''+m.id+'\','+(!m.enabled)+')">'+(m.enabled?'Desactivar':'Activar')+'</button></div>'+
      '<div class="desc">'+m.description+'</div>'+
      '<div class="chips">'+(chips||'<span class="chip">Solo assets / config</span>')+'</div></div>';
  }).join('');
}
async function load(){
  const r=await fetch('/reflourished/api/status');render(await r.json());
  const o=await fetch('/reflourished/api/ota/config');const cfg=await o.json();
  document.getElementById('otaUrl').value=cfg.manifest_url||'';
}
async function saveOta(){
  const url=document.getElementById('otaUrl').value.trim();
  await fetch('/reflourished/api/ota/config',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({manifest_url:url,enabled:true})});
  toast('URL OTA guardada');
}
async function checkOta(){
  document.getElementById('otaMsg').textContent='Buscando actualizaciones OTA...';
  const r=await fetch('/reflourished/api/ota/check',{method:'POST'});
  const d=await r.json();
  if(d.status) render(d.status);
  const ota=d.ota||{};
  document.getElementById('otaMsg').textContent='Estado: '+(ota.status||'?')+' | Actualizados: '+(ota.updated||[]).length+' | Errores: '+(ota.errors||[]).length;
  toast('Chequeo OTA completado: '+(ota.status||'ok'));
}
async function toggleMod(id,enabled){
  const r=await fetch('/reflourished/api/toggle/'+encodeURIComponent(id),{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({enabled})});
  render(await r.json());toast(id+(enabled?' activado':' desactivado')+' (reinicia TB para aplicar patchData)');
}
async function reloadMods(){
  const r=await fetch('/reflourished/api/reload',{method:'POST'});
  render(await r.json());toast('Mods recargados en vivo');
}
load();
</script>
</body>
</html>
"""


@router.get("", response_class=HTMLResponse)
@router.get("/", response_class=HTMLResponse)
def reflourished_ui() -> HTMLResponse:
    """Serve the Reflourished Mod Manager web UI."""
    return HTMLResponse(content=_HTML_PAGE)
