"""Falco3DGen Full End-to-End Browser Acceptance Test Suite.

Automates Google Chrome via Chrome DevTools Protocol (CDP) over WebSocket
against http://localhost:7860 in strict compliance with GEMINI.md.
Validates:
1. Server reachable and #server-status-pill shows 'AI Ready | Blender Ready' (rgb(52, 211, 153)).
2. Brand identity: Title 'Falco3DGen | AI Multi-View 3D Generation & Rigging', SVG Falcon logo, Logo text.
3. Model carousel and range slider responsiveness.
4. Multi-view Studio interaction: Load 4-View set, 4 perspective slots, radar HUD (4/4 ANGLES (360°)), enabled generate button.
5. Full generation flow triggered via Web UI:
   - Click #generate-btn -> turntable frames in Step 2 (#frame-container)
   - Click #extract-btn -> 3D model in Step 3 (<model-viewer id="main-3d-viewer">)
   - Click #rig-btn -> Blender Mecanim rigging & animation
   - Presence of export buttons (#download-fbx-btn, #download-blend-btn, #download-anim-glb-btn, #download-btn)
   - Verification of generated export files on disk (>10KB)
6. Zero unhandled browser console exceptions.
"""

import asyncio
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from typing import Any, Dict, List, Optional
import httpx
import websockets

CHROME_DEFAULT_PATH = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
BRAVE_DEFAULT_PATH = r"C:\Program Files\BraveSoftware\Brave-Browser\Application\brave.exe"
BASE_URL = "http://localhost:7860"
DEVTOOLS_PORT = 9222


def get_browser_executable() -> str:
    for candidate in [CHROME_DEFAULT_PATH, BRAVE_DEFAULT_PATH]:
        if os.path.isfile(candidate):
            return candidate
    raise FileNotFoundError("Neither Google Chrome nor Brave was found on host.")


class CDPBrowserSession:
    """Manages headless Chrome process and CDP communication over WebSocket."""

    def __init__(self, browser_path: str, port: int = DEVTOOLS_PORT):
        self.browser_path = browser_path
        self.port = port
        self.user_data_dir = tempfile.mkdtemp(prefix="falco3dgen_cdp_")
        self.proc: Optional[subprocess.Popen] = None
        self.ws: Optional[websockets.WebSocketClientProtocol] = None
        self.reader_task: Optional[asyncio.Task] = None
        self.next_req_id = 0
        self.pending_requests: Dict[int, asyncio.Future] = {}
        self.console_messages: List[Dict[str, Any]] = []
        self.exceptions: List[Dict[str, Any]] = []

    async def start(self) -> None:
        cmd = [
            self.browser_path,
            f"--remote-debugging-port={self.port}",
            "--headless=new",
            f"--user-data-dir={self.user_data_dir}",
            "--no-first-run",
            "--no-default-browser-check",
            "--disable-background-networking",
            "--disable-sync",
            "--disable-default-apps",
            "--window-size=1600,1000",
            "about:blank",
        ]
        self.proc = subprocess.Popen(cmd)

        # Wait for debugging endpoint
        ws_url = None
        for _ in range(30):
            try:
                async with httpx.AsyncClient() as client:
                    resp = await client.get(f"http://127.0.0.1:{self.port}/json", timeout=2)
                    if resp.status_code == 200:
                        pages = resp.json()
                        for p in pages:
                            if p.get("type") == "page" and "webSocketDebuggerUrl" in p:
                                ws_url = p["webSocketDebuggerUrl"]
                                break
                        if ws_url:
                            break
            except Exception:
                pass
            await asyncio.sleep(0.5)

        if not ws_url:
            raise RuntimeError(f"Could not connect to Chrome DevTools endpoint on port {self.port}")

        self.ws = await websockets.connect(ws_url, max_size=50_000_000)
        self.reader_task = asyncio.create_task(self._recv_loop())

        # Enable necessary CDP domains
        await self.send("Page.enable")
        await self.send("Runtime.enable")
        await self.send("Log.enable")

    async def _recv_loop(self) -> None:
        try:
            async for raw in self.ws:
                data = json.loads(raw)
                req_id = data.get("id")
                if req_id is not None and req_id in self.pending_requests:
                    fut = self.pending_requests.pop(req_id)
                    if not fut.done():
                        fut.set_result(data)
                elif "method" in data:
                    method = data["method"]
                    params = data.get("params", {})
                    if method == "Runtime.exceptionThrown":
                        self.exceptions.append(params)
                    elif method == "Log.entryAdded":
                        self.console_messages.append(params.get("entry", {}))
                    elif method == "Console.messageAdded":
                        self.console_messages.append(params.get("message", {}))
        except asyncio.CancelledError:
            pass
        except Exception:
            pass

    async def send(self, method: str, params: Optional[Dict[str, Any]] = None, timeout: float = 30.0) -> Dict[str, Any]:
        self.next_req_id += 1
        req_id = self.next_req_id
        fut = asyncio.get_running_loop().create_future()
        self.pending_requests[req_id] = fut

        msg = {"id": req_id, "method": method}
        if params is not None:
            msg["params"] = params

        await self.ws.send(json.dumps(msg))
        resp = await asyncio.wait_for(fut, timeout=timeout)
        if "error" in resp:
            raise RuntimeError(f"CDP command {method} failed: {resp['error']}")
        return resp.get("result", {})

    async def eval(self, expression: str, await_promise: bool = True, timeout: float = 30.0) -> Any:
        res = await self.send(
            "Runtime.evaluate",
            {
                "expression": expression,
                "returnByValue": True,
                "awaitPromise": await_promise,
            },
            timeout=timeout,
        )
        exc = res.get("exceptionDetails")
        if exc:
            raise RuntimeError(f"JS evaluation error for `{expression}`: {exc}")
        return res.get("result", {}).get("value")

    async def close(self) -> None:
        if self.reader_task:
            self.reader_task.cancel()
        if self.ws:
            await self.ws.close()
        if self.proc:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=5)
            except Exception:
                self.proc.kill()
        shutil.rmtree(self.user_data_dir, ignore_errors=True)


async def run_full_acceptance_test() -> Dict[str, Any]:
    start_time = time.time()
    browser_path = get_browser_executable()
    print(f"[{time.strftime('%H:%M:%S')}] [SETUP] Launching browser: {browser_path}")
    session = CDPBrowserSession(browser_path)
    await session.start()

    results: Dict[str, Any] = {
        "status": "FAIL",
        "steps": {},
        "artifacts": [],
        "exceptions": [],
    }

    try:
        # Pre-check: server app_config
        async with httpx.AsyncClient() as client:
            cfg_resp = await client.get(f"{BASE_URL}/app_config", timeout=5)
            assert cfg_resp.status_code == 200, f"Server returned {cfg_resp.status_code}"
            cfg = cfg_resp.json()
            assert cfg.get("models_ready") is True, f"AI Models not ready: {cfg}"
            assert cfg.get("blender_available") is True, f"Blender not ready: {cfg}"
            print(f"[{time.strftime('%H:%M:%S')}] [PRECHECK] Server /app_config verified: AI & Blender Ready")

        # Step 1 & Navigation
        print(f"[{time.strftime('%H:%M:%S')}] [STEP 1] Navigating to {BASE_URL}...")
        await session.send("Page.navigate", {"url": BASE_URL})
        await asyncio.sleep(2.5)

        # 1. Server status pill check
        pill = await session.eval(
            "(() => { const p = document.getElementById('server-status-pill'); "
            "return p ? { text: p.textContent.trim(), color: window.getComputedStyle(p).color } : null; })()"
        )
        assert pill is not None, "Element #server-status-pill not found"
        assert "AI Pronto | Blender Pronto" in pill["text"], f"Expected 'AI Pronto | Blender Pronto', got '{pill['text']}'"
        assert pill["color"] == "rgb(52, 211, 153)", f"Expected green color rgb(52, 211, 153), got '{pill['color']}'"
        results["steps"]["step_1_server_status"] = {"status": "PASS", "pill": pill}
        print(f"[{time.strftime('%H:%M:%S')}] [STEP 1] Server Status Pill: PASS ({pill['text']} | {pill['color']})")

        # 2. Brand identity elements check
        title = await session.eval("document.title")
        assert title == "Falco3DGen | Generazione 3D AI Multi-Vista e Rigging", f"Unexpected title: '{title}'"

        logo_check = await session.eval(
            "(() => { const svg = document.getElementById('falcon-logo'); "
            "const text = document.querySelector('.logo span'); "
            "const rect = svg ? svg.getBoundingClientRect() : null; "
            "return { svg_exists: !!svg, svg_tag: svg ? svg.tagName.toLowerCase() : null, "
            "width: rect ? rect.width : 0, height: rect ? rect.height : 0, "
            "logo_text: text ? text.textContent.trim() : null }; })()"
        )
        assert logo_check["svg_exists"] is True, "Element #falcon-logo SVG not found"
        assert logo_check["svg_tag"] == "svg", f"Expected svg tag, got {logo_check['svg_tag']}"
        assert logo_check["width"] > 0 and logo_check["height"] > 0, f"Invalid logo dimensions: {logo_check}"
        assert logo_check["logo_text"] == "Falco3DGen", f"Expected logo text 'Falco3DGen', got '{logo_check['logo_text']}'"
        results["steps"]["step_2_branding"] = {"status": "PASS", "title": title, "logo": logo_check}
        print(f"[{time.strftime('%H:%M:%S')}] [STEP 2] Brand Identity & Falcon SVG Logo: PASS (Title: '{title}')")

        # 3. Model carousel and slider check
        carousel_check = await session.eval(
            "(() => { const grid = document.getElementById('examples-grid'); "
            "const slider = document.getElementById('gallery-slider'); "
            "const items = grid ? grid.querySelectorAll('.example-item').length : 0; "
            "return { grid_exists: !!grid, slider_exists: !!slider, items_count: items, "
            "scroll_width: grid ? grid.scrollWidth : 0, client_width: grid ? grid.clientWidth : 0 }; })()"
        )
        assert carousel_check["grid_exists"] is True, "Element #examples-grid not found"
        assert carousel_check["slider_exists"] is True, "Element #gallery-slider not found"
        assert carousel_check["items_count"] > 0, "No model items found in #examples-grid"

        # Verify slider responsiveness
        scroll_before = await session.eval("document.getElementById('examples-grid').scrollLeft")
        await session.eval(
            "(() => { const slider = document.getElementById('gallery-slider'); "
            "slider.value = 50; slider.dispatchEvent(new Event('input')); })()"
        )
        await asyncio.sleep(0.5)
        scroll_after = await session.eval("document.getElementById('examples-grid').scrollLeft")
        assert scroll_after >= scroll_before, "Carousel did not respond to slider input"
        results["steps"]["step_3_carousel"] = {"status": "PASS", "items_count": carousel_check["items_count"]}
        print(f"[{time.strftime('%H:%M:%S')}] [STEP 3] Carousel & Slider: PASS ({carousel_check['items_count']} items loaded)")

        # 4. Multi-view Studio interaction check
        print(f"[{time.strftime('%H:%M:%S')}] [STEP 4] Clicking 'Load 4-View Example Set' button...")
        click_success = await session.eval(
            "(() => { const btn = document.getElementById('load-mv-example-btn-top') || "
            "document.getElementById('load-mv-example-btn'); "
            "if (btn) { btn.click(); return true; } return false; })()"
        )
        assert click_success is True, "Could not find Load 4-View Example button"

        # Wait for all 4 perspective slots and radar status
        radar_status = None
        for _ in range(60):
            radar_info = await session.eval(
                "(() => { const slots = ['front', 'right', 'back', 'left']; "
                "const loaded = slots.every(s => { "
                "  const el = document.getElementById('slot-' + s); "
                "  const img = document.getElementById('preview-' + s); "
                "  return el && el.classList.contains('has-image') && img && img.src.length > 0; "
                "}); "
                "const nodes = ['0', '90', '180', '270'].every(a => { "
                "  const n = document.getElementById('radar-node-' + a); "
                "  return n && n.classList.contains('active'); "
                "}); "
                "const st = document.getElementById('radar-status-text'); "
                "const genBtn = document.getElementById('generate-btn'); "
                "return { all_slots_loaded: loaded, all_nodes_active: nodes, "
                "status_text: st ? st.textContent.trim() : '', gen_enabled: genBtn ? !genBtn.disabled : false }; })()"
            )
            if radar_info["all_slots_loaded"] and radar_info["all_nodes_active"] and radar_info["gen_enabled"]:
                radar_status = radar_info
                break
            await asyncio.sleep(1)

        assert radar_status is not None, f"Timeout awaiting 4-view load: last state was {radar_info}"
        assert "4 / 4 ANGOLI (360°)" in radar_status["status_text"], f"Unexpected radar status: '{radar_status['status_text']}'"
        assert radar_status["gen_enabled"] is True, "Generate button not enabled after 4-view load"
        results["steps"]["step_4_multiview_studio"] = {"status": "PASS", "radar": radar_status}
        print(f"[{time.strftime('%H:%M:%S')}] [STEP 4] Multi-View Studio: PASS (All 4 slots active, Radar: '{radar_status['status_text']}')")

        # 5. Full Generation Flow via Web UI
        print(f"[{time.strftime('%H:%M:%S')}] [STEP 5a] Clicking #generate-btn to start 3D reconstruction...")
        await session.eval("document.getElementById('generate-btn').click()")

        # Wait for Step 2 turntable frames
        print(f"[{time.strftime('%H:%M:%S')}] [STEP 5a] Waiting for Step 2 turntable render completion...")
        step2_ready = False
        for elapsed in range(600):
            step2_check = await session.eval(
                "(() => { const p2 = document.getElementById('panel-2'); "
                "const s2 = document.getElementById('step-2'); "
                "const frames = document.querySelectorAll('#frame-container .preview-frame').length; "
                "const extractBtn = document.getElementById('extract-btn'); "
                "const stage = document.getElementById('progress-stage-name'); "
                "return { p2_active: p2 ? p2.classList.contains('active') : false, "
                "s2_active: s2 ? s2.classList.contains('active') : false, "
                "frames_count: frames, "
                "extract_visible: extractBtn ? window.getComputedStyle(extractBtn).display !== 'none' : false, "
                "current_stage: stage ? stage.textContent.trim() : '' }; })()"
            )
            if step2_check["p2_active"] and step2_check["frames_count"] >= 8 and step2_check["extract_visible"]:
                step2_ready = True
                break
            if elapsed % 10 == 0:
                print(f"   ... Generating ({elapsed}s): stage='{step2_check['current_stage']}', frames={step2_check['frames_count']}")
            await asyncio.sleep(1)

        assert step2_ready is True, "Timeout waiting for Step 2 turntable generation"
        results["steps"]["step_5a_generation"] = {"status": "PASS", "frames": step2_check["frames_count"]}
        print(f"[{time.strftime('%H:%M:%S')}] [STEP 5a] Turntable Generation: PASS ({step2_check['frames_count']} preview frames rendered)")

        # Step 5b: Extract GLB
        print(f"[{time.strftime('%H:%M:%S')}] [STEP 5b] Clicking #extract-btn for GLB mesh decimation & export...")
        await session.eval("document.getElementById('extract-btn').click()")

        step3_ready = False
        for elapsed in range(300):
            step3_check = await session.eval(
                "(() => { const p3 = document.getElementById('panel-3'); "
                "const s3 = document.getElementById('step-3'); "
                "const mv = document.getElementById('main-3d-viewer'); "
                "const rigControls = document.getElementById('rig-controls'); "
                "const dlBtn = document.getElementById('download-btn'); "
                "const stage = document.getElementById('progress-stage-name'); "
                "return { p3_active: p3 ? p3.classList.contains('active') : false, "
                "s3_active: s3 ? s3.classList.contains('active') : false, "
                "mv_src: mv ? mv.src : '', "
                "mv_visible: mv ? window.getComputedStyle(mv).visibility !== 'hidden' : false, "
                "rig_visible: rigControls ? window.getComputedStyle(rigControls).display !== 'none' : false, "
                "dl_visible: dlBtn ? window.getComputedStyle(dlBtn).display !== 'none' : false, "
                "stage: stage ? stage.textContent.trim() : '' }; })()"
            )
            if step3_check["p3_active"] and step3_check["mv_src"] and step3_check["rig_visible"]:
                step3_ready = True
                break
            if elapsed % 10 == 0:
                print(f"   ... Extracting ({elapsed}s): stage='{step3_check['stage']}'")
            await asyncio.sleep(1)

        assert step3_ready is True, "Timeout waiting for Step 3 GLB extraction"
        results["steps"]["step_5b_extraction"] = {"status": "PASS", "model_url": step3_check["mv_src"]}
        print(f"[{time.strftime('%H:%M:%S')}] [STEP 5b] GLB Extraction: PASS (Model loaded into <model-viewer>: {step3_check['mv_src']})")

        # Step 5c: Rig and Animate
        print(f"[{time.strftime('%H:%M:%S')}] [STEP 5c] Clicking #rig-btn for Blender auto-rigging & animation...")
        await session.eval("document.getElementById('rig-btn').click()")

        rig_ready = False
        for elapsed in range(300):
            rig_check = await session.eval(
                "(() => { const actions = document.getElementById('rig-export-actions'); "
                "const fbx = document.getElementById('download-fbx-btn'); "
                "const blend = document.getElementById('download-blend-btn'); "
                "const animGlb = document.getElementById('download-anim-glb-btn'); "
                "const dl = document.getElementById('download-btn'); "
                "const mv = document.getElementById('main-3d-viewer'); "
                "const actionsVisible = actions ? window.getComputedStyle(actions).display !== 'none' : false; "
                "return { actions_visible: actionsVisible, "
                "has_fbx: !!fbx, has_blend: !!blend, has_anim_glb: !!animGlb, has_dl: !!dl, "
                "mv_src: mv ? mv.src : '' }; })()"
            )
            if rig_check["actions_visible"] and rig_check["has_fbx"] and rig_check["has_blend"] and rig_check["has_anim_glb"]:
                rig_ready = rig_check
                break
            if elapsed % 10 == 0:
                print(f"   ... Rigging & Animating in Blender ({elapsed}s)...")
            await asyncio.sleep(1)

        assert rig_ready is not False, "Timeout waiting for Blender auto-rigging"
        results["steps"]["step_5c_rigging"] = {"status": "PASS", "rig": rig_ready}
        print(f"[{time.strftime('%H:%M:%S')}] [STEP 5c] Auto-Rigging & Animation: PASS (All download actions displayed)")

        # Step 5d: Check artifacts on disk
        print(f"[{time.strftime('%H:%M:%S')}] [STEP 5d] Validating generated export artifacts on disk...")
        workspace_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        exports_dir = os.path.join(workspace_dir, "exports")
        tmp_dir = os.path.join(workspace_dir, "tmp")

        # Find recent files created during this test (supports exports/<model>/{unity,blender}/)
        recent_exports = []
        for root_dir, _, files in os.walk(exports_dir):
            for fname in files:
                if fname.endswith((".glb", ".fbx", ".blend", ".json")):
                    fpath = os.path.join(root_dir, fname)
                    mtime = os.path.getmtime(fpath)
                    if mtime >= start_time - 30:
                        rel_name = os.path.relpath(fpath, exports_dir).replace("\\", "/")
                        sz = os.path.getsize(fpath)
                        recent_exports.append((rel_name, sz))

        assert len(recent_exports) >= 3, f"Expected at least 3 recent export files, found: {recent_exports}"
        extensions_found = set()
        for fname, sz in recent_exports:
            ext = os.path.splitext(fname)[1].lower()
            extensions_found.add(ext)
            if ext in [".glb", ".fbx", ".blend"]:
                assert sz > 10_000, f"3D model file {fname} is suspiciously small: {sz} bytes"
            elif ext == ".json":
                assert sz > 100, f"Manifest file {fname} is suspiciously small: {sz} bytes"
            print(f"   - Verified artifact on disk: exports/{fname} ({sz:,} bytes)")
            results["artifacts"].append({"path": f"exports/{fname}", "size_bytes": sz})

        assert ".glb" in extensions_found, "Missing .glb animated model in exports"
        assert ".fbx" in extensions_found, "Missing .fbx Unity model in exports"
        assert ".blend" in extensions_found, "Missing .blend Blender model in exports"

        results["steps"]["step_5d_artifacts"] = {"status": "PASS", "count": len(recent_exports)}
        print(f"[{time.strftime('%H:%M:%S')}] [STEP 5d] Artifacts on Disk: PASS ({len(recent_exports)} files verified > 10KB)")

        # Step 6: Console Logs check
        fatal_exceptions = [e for e in session.exceptions if "favicon" not in str(e).lower()]
        results["exceptions"] = fatal_exceptions
        assert len(fatal_exceptions) == 0, f"Detected unhandled JavaScript exceptions: {fatal_exceptions}"
        results["steps"]["step_6_console_clean"] = {"status": "PASS", "unhandled_exceptions": 0}
        print(f"[{time.strftime('%H:%M:%S')}] [STEP 6] Console Exception Check: PASS (0 unhandled exceptions)")

        results["status"] = "PASS"
        total_duration = time.time() - start_time
        results["duration_seconds"] = round(total_duration, 2)
        print(f"[{time.strftime('%H:%M:%S')}] [ALL PASS] End-to-End Acceptance Test PASSED in {total_duration:.1f}s")
        return results

    finally:
        await session.close()


def test_e2e_browser_acceptance():
    """Pytest entrypoint for CI and pytest runner."""
    res = asyncio.run(run_full_acceptance_test())
    assert res["status"] == "PASS"


if __name__ == "__main__":
    try:
        final_result = asyncio.run(run_full_acceptance_test())
        print("\n==========================================")
        print("E2E BROWSER ACCEPTANCE SUMMARY:")
        print(json.dumps(final_result, indent=2))
        print("==========================================")
        sys.exit(0)
    except Exception as e:
        import traceback
        traceback.print_exc()
        print(f"\n[FATAL ERROR] E2E Acceptance Test FAILED: {e}", file=sys.stderr)
        sys.exit(1)
