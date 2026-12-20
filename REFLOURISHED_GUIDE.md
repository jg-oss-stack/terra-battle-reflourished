# Terra Battle: Reflourished — Guía de Uso y Modding

Proyecto estilo **PVZ2 Reflourished** para **Terra Battle 1 (v5.5.7)** construido sobre `reTB` + `reTBHost`.

## 1. Arquitectura (Producto Funcional)

Terra Battle 1 descarga en tiempo real su balance de unidades/skills/enemigos (`patchData.zip`), eventos, gacha, Trading Post, noticias y assets (`/gdresources/*`) desde el servidor. Al incrustar `reTB` con el **Motor Reflourished** dentro de un APK Android (`TerraBattle-Reflourished-Host.apk`), obtienes una experiencia **100% offline y modular** en tu teléfono:

1. **Cliente del juego**: `terra-battle-5-5-7-reTB-64bit-webview-full.apk` (ya parcheado para conectarse a `127.0.0.1:8080`).
2. **Servidor + Motor de Mods (APK)**: `TerraBattle-Reflourished-Host.apk` (`com.terrabattle.reflourished.host`, nombre visible **TB Reflourished**).
3. **Recursos base**: `terra-battle-gl-client-resources/gdresources.zip` (se importa una sola vez en la app o se copia descomprimido a `Android/data/com.terrabattle.reflourished.host/files/gdresources/`).

## 2. Instalación en Android

1. Instala `terra-battle-5-5-7-reTB-64bit-webview-full.apk`.
2. Instala `TerraBattle-Reflourished-Host.apk`.
3. Abre **TB Reflourished**, concede la exención de optimización de batería e importa `gdresources` (o copia la carpeta `gdresources/` descomprimida por USB a `Android/data/com.terrabattle.reflourished.host/files/gdresources/`).
4. Toca **Start server** y luego abre **Terra Battle**.
5. Para abrir el **Mod Manager en vivo** desde el navegador del teléfono (con el servidor encendido):
   - Abre `http://127.0.0.1:8080/reflourished`

## 3. Qué incluye Reflourished Core v1.0 (integrado en el APK)

Ubicado en `reTB/tb_server/data/reflourished/01_reflourished_core/mod.json`:

- **Rebalance de unidades clásicas (`patchData.zip` dinámico)**: Bahl, Grace y Kuscah con estadísticas de endgame mejoradas al vuelo sin recompilar Unity.
- **Rates offline estilo Reflourished**: Pact of Truth con 8% Clase Z y 16% Clase SS; Pact of Luck con 18% Clase Z.
- **Trading Post ampliado**: Ofertas permanentes de Metal Ticket, Companion Ticket, Fellowship Ticket, EXP Boost y Coin Boost por Animata Cores.
- **Anuncios in-game**: Noticias de Reflourished visibles dentro del WebView de What's New del juego.
- **Plantilla de Evento Custom**: `02_example_custom_event` (desactivado por defecto; actívalo desde `/reflourished` para probar un evento custom del Trading Post + regalo de 10 Energy).

## 4. Cómo agregar tus propios Eventos, Unidades, Skills y Arte (sin recompilar el APK)

Crea una carpeta nueva dentro de la ruta externa de mods del teléfono:
`Android/data/com.terrabattle.reflourished.host/files/mods/<mi_mod>/`

Dentro, coloca un archivo `mod.json` con cualquiera de estas secciones:

- `units_patch`: `{ "chrInfos": [...], "chrdata": [...] }` — modifica unidades existentes por `chrID` o crea nuevas usando `"clone_from": <chrID_base>`.
- `skills_patch`: `[ { "id": 1, "power": 15.0, "emitRatio": 50 } ]` — rebalancea o crea skills.
- `enemies_patch`: `[ { "chrID": 1, "HP": 500, "EXP": 1000 } ]` — rebalancea enemigos y drops.
- `holiday_events`: `[ ... ]` — eventos fechados del Trading Post con regalos de Energy / Animata Cores.
- `pact_events`: `{ "groups": [ ... ] }` — banners destacados y rotaciones de gacha.
- `gacha_overrides`: `{ "banners": { "truth": { "rates": {...}, "add_to_pool": { "8": [999] } } } }` — tasas y pools de invocación.
- `exchange_overrides`: `{ "permanent": [ ... ] }` — ofertas permanentes en el Trading Post.
- `event_flags`: `{ "sp_ch_2000": true }` — banderas de desbloqueo de misiones/eventos.
- `news`: `[ { "title": "...", "date": "2026-12", "lines": ["..."] } ]` — anuncios in-game.
- `assets/gdresources/<ruta>` — sobreescribe cualquier asset del juego sin tocar los 4.5 GB base.
- `assets/banners/<nombre>.png` — sobreescribe banners del Pacto con tu propio arte PNG.

Luego toca **Hot-Reload Mods** en `http://127.0.0.1:8080/reflourished` y reinicia Terra Battle.

## 5. Recompilar el APK en Windows

```powershell
.\build_reflourished_apk.ps1 -Flavor Arm64
# Opciones: Arm64 (celulares modernos), X86_64 (emuladores PC)
```
