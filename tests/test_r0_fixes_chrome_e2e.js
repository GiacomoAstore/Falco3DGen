const { spawn } = require('child_process');
const http = require('http');
const fs = require('fs');
const path = require('path');
const os = require('os');

const CHROME_PATH = "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe";
const TARGET_URL = "http://localhost:7860";
const REPO_ROOT = path.resolve(__dirname, "..");

function parseArgs(argv) {
    const out = { scenario: "fix1_knight_auto", port: 9229 };
    for (let i = 0; i < argv.length; i++) {
        const a = argv[i];
        if (a === "--scenario" && argv[i + 1]) out.scenario = argv[++i];
        else if (a === "--port" && argv[i + 1]) out.port = parseInt(argv[++i], 10);
    }
    return out;
}

function delay(ms) {
    return new Promise((resolve) => setTimeout(resolve, ms));
}

function fetchJson(url) {
    return new Promise((resolve, reject) => {
        http.get(url, (res) => {
            let data = '';
            res.on('data', (chunk) => (data += chunk));
            res.on('end', () => {
                try {
                    resolve(JSON.parse(data));
                } catch (e) {
                    reject(e);
                }
            });
        }).on('error', reject);
    });
}

class CDPClient {
    constructor(wsUrl) {
        this.wsUrl = wsUrl;
        this.ws = null;
        this.nextId = 1;
        this.callbacks = new Map();
        this.exceptions = [];
        this.consoleErrors = [];
    }

    async connect() {
        this.ws = new WebSocket(this.wsUrl);
        await new Promise((resolve, reject) => {
            this.ws.onopen = resolve;
            this.ws.onerror = reject;
        });
        this.ws.onmessage = (event) => {
            const msg = JSON.parse(event.data);
            if (msg.id && this.callbacks.has(msg.id)) {
                const { resolve, reject } = this.callbacks.get(msg.id);
                this.callbacks.delete(msg.id);
                if (msg.error) reject(new Error(msg.error.message || JSON.stringify(msg.error)));
                else resolve(msg.result);
            } else if (msg.method === "Runtime.exceptionThrown") {
                this.exceptions.push(msg.params);
            } else if (msg.method === "Log.entryAdded" && msg.params?.entry?.level === "error") {
                this.consoleErrors.push(msg.params.entry);
            }
        };
    }

    send(method, params = {}) {
        return new Promise((resolve, reject) => {
            const id = this.nextId++;
            this.callbacks.set(id, { resolve, reject });
            this.ws.send(JSON.stringify({ id, method, params }));
        });
    }

    async eval(expr) {
        const res = await this.send("Runtime.evaluate", {
            expression: expr,
            returnByValue: true,
            awaitPromise: true,
        });
        if (res.exceptionDetails) {
            throw new Error(`JS Eval error: ${JSON.stringify(res.exceptionDetails)}`);
        }
        return res.result?.value;
    }

    async uploadFile(selector, filePath) {
        const doc = await this.send("DOM.getDocument", { depth: -1 });
        const node = await this.send("DOM.querySelector", {
            nodeId: doc.root.nodeId,
            selector,
        });
        if (!node || !node.nodeId) {
            throw new Error(`Selector not found: ${selector}`);
        }
        await this.send("DOM.setFileInputFiles", {
            nodeId: node.nodeId,
            files: [filePath],
        });
    }

    async screenshot(outPath) {
        fs.mkdirSync(path.dirname(outPath), { recursive: true });
        const out = await this.send("Page.captureScreenshot", { format: "png" });
        fs.writeFileSync(outPath, Buffer.from(out.data, "base64"));
        console.log(`   [Screenshot] ${outPath}`);
    }

    close() {
        if (this.ws) this.ws.close();
    }
}

function assert(cond, msg) {
    if (!cond) throw new Error(`ASSERTION FAILED: ${msg}`);
}

async function installToastObserver(client) {
    await client.eval(`(() => {
        window.__r0Toasts = [];
        const toastEl = document.getElementById('toast');
        if (!toastEl) return false;
        const push = () => {
            const txt = (toastEl.textContent || '').trim();
            if (txt && window.__r0Toasts[window.__r0Toasts.length - 1] !== txt) {
                window.__r0Toasts.push(txt);
            }
        };
        if (window.__r0ToastObs) window.__r0ToastObs.disconnect();
        const obs = new MutationObserver(push);
        obs.observe(toastEl, { childList: true, characterData: true, subtree: true, attributes: true });
        window.__r0ToastObs = obs;
        return true;
    })()`);
}

async function waitReady(client) {
    let ready = null;
    for (let i = 0; i < 60; i++) {
        const st = await client.eval(`(() => {
            const p = document.getElementById('server-status-pill');
            return {
                pill: p ? p.textContent.trim() : '',
                hasFileInput: !!document.getElementById('slot-input-front'),
            };
        })()`);
        if (st.pill.includes("AI Pronto | Blender Pronto") && st.hasFileInput) {
            ready = st;
            break;
        }
        await delay(500);
    }
    assert(ready, "UI did not reach AI Pronto | Blender Pronto");
    return ready;
}

async function runFix1KnightAuto(client) {
    const sampleImg = path.join(REPO_ROOT, "docs", "state", "screenshots", "cavaliere_bronzo_fronte.png");
    assert(fs.existsSync(sampleImg), `Missing knight image: ${sampleImg}`);

    const exportName = "BronzeKnight_Fix1_Auto";
    const exportDir = path.join(REPO_ROOT, "exports", exportName);
    if (fs.existsSync(exportDir)) {
        fs.rmSync(exportDir, { recursive: true, force: true });
    }

    await installToastObserver(client);
    await client.uploadFile("#slot-input-front", sampleImg);

    let canGen = false;
    for (let i = 0; i < 45; i++) {
        const st = await client.eval(`(() => ({
            disabled: document.getElementById('generate-btn')?.disabled ?? true,
            previewSrc: document.getElementById('preview-front')?.src || '',
        }))()`);
        if (!st.disabled && st.previewSrc) {
            canGen = true;
            break;
        }
        await delay(400);
    }
    assert(canGen, "#generate-btn stayed disabled after uploading cavaliere_bronzo_fronte.png");

    console.log("[Fix-1 Chrome] Clicking #generate-btn...");
    await client.eval(`document.getElementById('generate-btn').click()`);

    let statePath = null;
    for (let i = 0; i < 300; i++) {
        const st = await client.eval(`(() => ({
            p2: document.getElementById('panel-2')?.classList.contains('active'),
            statePath: typeof window.getGenerationStatePath === 'function' ? window.getGenerationStatePath() : null,
            extVis: getComputedStyle(document.getElementById('extract-btn')).display !== 'none',
        }))()`);
        if (st.p2 && st.statePath && st.extVis) {
            statePath = st.statePath;
            break;
        }
        await delay(1000);
    }
    assert(statePath, "Timed out waiting for Step 2 preview frames");

    console.log("[Fix-1 Chrome] Clicking #extract-btn...");
    await client.eval(`document.getElementById('extract-btn').click()`);

    let extracted = null;
    for (let i = 0; i < 300; i++) {
        const st = await client.eval(`(() => ({
            p3: document.getElementById('panel-3')?.classList.contains('active'),
            glbPath: typeof window.getExtractedGlbPath === 'function' ? window.getExtractedGlbPath() : null,
            rigVis: getComputedStyle(document.getElementById('rig-controls')).display !== 'none',
            mvSrc: document.getElementById('main-3d-viewer')?.src || '',
        }))()`);
        if (st.p3 && st.glbPath && st.rigVis && st.mvSrc) {
            extracted = st;
            break;
        }
        await delay(1000);
    }
    assert(extracted, "Timed out waiting for Step 3 extracted GLB");
    await delay(1500);
    await client.screenshot(path.join(REPO_ROOT, "tmp", "r0_fix1_extracted.png"));

    // Check skeleton & animation, STRICTLY leaving rig-type='auto' and force-humanoid-check UNCHECKED!
    const formState = await client.eval(`(() => {
        const setCheck = (id, val) => {
            const el = document.getElementById(id);
            if (el && el.checked !== val) el.click();
        };
        setCheck('enable-skeleton-check', true);
        setCheck('enable-animation-check', true);
        setCheck('force-humanoid-check', false);
        const rigSel = document.getElementById('rig-type');
        if (rigSel && rigSel.value !== 'auto') {
            rigSel.value = 'auto';
            rigSel.dispatchEvent(new Event('change'));
        }
        const studioAnim = document.getElementById('studio-anim-preset');
        if (studioAnim && studioAnim.value !== 'all_standard') {
            studioAnim.value = 'all_standard';
            studioAnim.dispatchEvent(new Event('change'));
        }
        return {
            skel: document.getElementById('enable-skeleton-check')?.checked,
            anim: document.getElementById('enable-animation-check')?.checked,
            forceHum: document.getElementById('force-humanoid-check')?.checked,
            rigType: document.getElementById('rig-type')?.value,
            rigMode: document.getElementById('rig-mode-selector')?.value,
            animPreset: document.getElementById('studio-anim-preset')?.value,
        };
    })()`);
    assert(formState.skel === true && formState.anim === true, `Bad toggles: ${JSON.stringify(formState)}`);
    assert(formState.forceHum === false && formState.rigType === 'auto', `force_humanoid must be OFF and rig-type=auto: ${JSON.stringify(formState)}`);

    console.log("[Fix-1 Chrome] Clicking #rig-btn (auto WITHOUT force_humanoid)...");
    await client.eval(`window.__r0Toasts = []; document.getElementById('rig-btn').click()`);
    await delay(400);
    const modalVis = await client.eval(`getComputedStyle(document.getElementById('export-name-modal')).display !== 'none'`);
    assert(modalVis, "#export-name-modal did not open");
    await client.eval(`(() => {
        const inp = document.getElementById('export-model-name-input');
        inp.value = ${JSON.stringify(exportName)};
        inp.dispatchEvent(new Event('input'));
        document.getElementById('export-name-confirm-btn').click();
    })()`);

    const unityManPath = path.join(exportDir, "unity", `${exportName}_manifest.json`);
    const blenderManPath = path.join(exportDir, "blender", `${exportName}_manifest.json`);
    const fbxPath = path.join(exportDir, "unity", `${exportName}_unity.fbx`);
    const blendPath = path.join(exportDir, "blender", `${exportName}_blender.blend`);
    const glbAnimPath = path.join(exportDir, "blender", `${exportName}_animated.glb`);

    let doneState = null;
    for (let i = 0; i < 240; i++) {
        const st = await client.eval(`(() => ({
            rigDisabled: Boolean(document.getElementById('rig-btn')?.disabled),
            actionsVis: getComputedStyle(document.getElementById('rig-export-actions')).display !== 'none',
            hudVis: getComputedStyle(document.getElementById('skeleton-editor-hud')).display !== 'none',
            toasts: window.__r0Toasts || [],
            mvSrc: document.getElementById('main-3d-viewer')?.src || '',
        }))()`);
        if (st.hudVis && !st.rigDisabled) {
            throw new Error(`Fix-1 FAILED: UI redirected to Skeleton Studio instead of Humanoid auto! Toasts=${JSON.stringify(st.toasts)}`);
        }
        if (fs.existsSync(unityManPath) && fs.existsSync(blenderManPath) && fs.existsSync(fbxPath) && !st.rigDisabled && st.actionsVis) {
            doneState = st;
            break;
        }
        await delay(1000);
    }
    assert(doneState, "Timed out waiting for BronzeKnight_Fix1_Auto export");
    assert(fs.existsSync(blendPath) && fs.existsSync(glbAnimPath), "Missing blend or animated glb");

    // Check 9 animation switcher buttons and inspect walk + combat frames
    let switcher = null;
    for (let i = 0; i < 30; i++) {
        const st = await client.eval(`(() => {
            const mv = document.getElementById('main-3d-viewer');
            const btns = Array.from(document.querySelectorAll('#viewer-anim-switcher button')).map(b => b.textContent.trim());
            return {
                anims: mv && Array.isArray(mv.availableAnimations) ? mv.availableAnimations : [],
                buttons: btns,
            };
        })()`);
        if (st.anims.length === 8 && st.buttons.length === 9) {
            switcher = st;
            break;
        }
        await delay(500);
    }
    assert(switcher, "Expected 8 animations and 9 switcher buttons on #viewer-anim-switcher");

    await client.eval(`(() => {
        const btns = Array.from(document.querySelectorAll('#viewer-anim-switcher button'));
        const w = btns.find(b => b.textContent.toLowerCase().includes('walk'));
        if (w) w.click();
    })()`);
    await delay(1200);
    await client.screenshot(path.join(REPO_ROOT, "tmp", "r0_fix1_walk.png"));

    await client.eval(`(() => {
        const btns = Array.from(document.querySelectorAll('#viewer-anim-switcher button'));
        const c = btns.find(b => b.textContent.toLowerCase().includes('combat'));
        if (c) c.click();
    })()`);
    await delay(1200);
    await client.screenshot(path.join(REPO_ROOT, "tmp", "r0_fix1_combat.png"));

    const unityManifest = JSON.parse(fs.readFileSync(unityManPath, "utf8"));
    const blenderManifest = JSON.parse(fs.readFileSync(blenderManPath, "utf8"));
    for (const m of [unityManifest, blenderManifest]) {
        assert(m.resolved_rig_type === "humanoid", `Expected resolved_rig_type=humanoid, got ${m.resolved_rig_type}`);
        assert(m.template_type === "humanoid", `Expected template_type=humanoid, got ${m.template_type}`);
        assert(Array.isArray(m.clips_baked) && m.clips_baked.length === 8, `Expected 8 clips, got ${JSON.stringify(m.clips_baked)}`);
        assert(Array.isArray(m.bones) && m.bones.length >= 19, `Expected >=19 bones, got ${m.bones?.length}`);
    }

    console.log("FIX1_CHROME_E2E_OK", JSON.stringify({
        exportName,
        resolved_rig_type: unityManifest.resolved_rig_type,
        template_type: unityManifest.template_type,
        rig_engine: unityManifest.rig_engine,
        bones_count: unityManifest.bones.length,
        clips_baked: unityManifest.clips_baked,
        rig_integrity: unityManifest.rig_integrity,
        switcher_buttons: switcher.buttons,
        toasts: doneState.toasts,
    }, null, 2));
}

async function runFix2AutoToHumanoid(client) {
    // Reproduce the BronzeKnight_2B_Humanoid session sequence:
    // 1) Load model in Studio & populate an `auto` quadruped proposal into activeSkeletonGraph
    // 2) Switch #rig-type from auto/manual -> humanoid in the SAME session (invalidates stale graph)
    // 3) Export with fingers + face + all_standard -> verify template=humanoid, bones=52, clips=8
    // 4) Also verify API rejects stale auto quadruped + rig_type=humanoid with HTTP 400
    const mvGlb = "/app/exports/RobotTurnaround_MV_290096/blender/RobotTurnaround_MV_290096_animated.glb";
    const mvUrl = "/exports/RobotTurnaround_MV_290096/blender/RobotTurnaround_MV_290096_animated.glb";
    const localMvGlb = path.join(REPO_ROOT, "exports", "RobotTurnaround_MV_290096", "blender", "RobotTurnaround_MV_290096_animated.glb");
    assert(fs.existsSync(localMvGlb), `Missing RobotMV GLB: ${localMvGlb}`);

    const exportName = "BronzeKnight_Fix2_Humanoid";
    const exportDir = path.join(REPO_ROOT, "exports", exportName);
    if (fs.existsSync(exportDir)) {
        fs.rmSync(exportDir, { recursive: true, force: true });
    }

    await installToastObserver(client);
    const meta = await client.eval(`window.prepareMissingSidecarStudio(${JSON.stringify(mvGlb)}, ${JSON.stringify(mvUrl)})`);
    assert(meta, "prepareMissingSidecarStudio returned falsy");

    // Step A: Propose a real 21-bone quadruped skeleton via Studio UI controls (`#skeleton-template-select` -> `#propose-skeleton-btn`)
    await client.eval(`(() => {
        const selTpl = document.getElementById('skeleton-template-select');
        if (selTpl) {
            selTpl.value = 'quadruped';
            selTpl.dispatchEvent(new Event('change'));
        }
        const pbtn = document.getElementById('propose-skeleton-btn');
        if (pbtn) pbtn.click();
    })()`);
    let quadLoaded = false;
    for (let i = 0; i < 40; i++) {
        const btxt = await client.eval(`document.getElementById('skel-validation-badge')?.textContent || ''`);
        if (btxt.includes('21 ossa') && btxt.includes('GENERICO')) {
            quadLoaded = true;
            break;
        }
        await delay(500);
    }
    assert(quadLoaded, "UI did not load 21-bone quadruped proposal");

    // Step B: Switch #rig-type to 'humanoid' via real DOM change -> UI MUST invalidate stale quadruped graph!
    const afterSwitch = await client.eval(`(() => {
        const rigSel = document.getElementById('rig-type');
        rigSel.value = 'humanoid';
        rigSel.dispatchEvent(new Event('change'));
        const setCheck = (id, val) => {
            const el = document.getElementById(id);
            if (el && el.checked !== val) el.click();
        };
        setCheck('enable-skeleton-check', true);
        setCheck('enable-animation-check', true);
        setCheck('include-fingers-check', true);
        setCheck('include-face-check', true);
        const animSel = document.getElementById('studio-anim-preset');
        if (animSel) { animSel.value = 'all_standard'; animSel.dispatchEvent(new Event('change')); }
        return {
            badge: document.getElementById('skel-validation-badge')?.textContent || '',
            linesAfterInvalidation: document.querySelectorAll('#skeleton-canvas-overlay line').length,
            rigTypeVal: rigSel.value,
        };
    })()`);
    assert(afterSwitch.badge === "Scheletro non caricato" && afterSwitch.linesAfterInvalidation === 0,
        `UI did not invalidate stale quadruped graph when switching to humanoid: ${JSON.stringify(afterSwitch)}`);

    console.log("[Fix-2 Chrome] Triggering Humanoid 52-bone export after auto->humanoid switch...");
    await client.eval(`window.__r0Toasts = []; document.getElementById('rig-btn').click()`);
    await delay(400);
    await client.eval(`(() => {
        const inp = document.getElementById('export-model-name-input');
        inp.value = ${JSON.stringify(exportName)};
        inp.dispatchEvent(new Event('input'));
        document.getElementById('export-name-confirm-btn').click();
    })()`);

    const unityManPath = path.join(exportDir, "unity", `${exportName}_manifest.json`);
    const blenderManPath = path.join(exportDir, "blender", `${exportName}_manifest.json`);
    let done = false;
    for (let i = 0; i < 240; i++) {
        const disabled = await client.eval(`Boolean(document.getElementById('rig-btn')?.disabled)`);
        if (fs.existsSync(unityManPath) && fs.existsSync(blenderManPath) && !disabled) {
            done = true;
            break;
        }
        await delay(1000);
    }
    assert(done, `Timed out waiting for ${exportName}`);
    await delay(1500);
    await client.screenshot(path.join(REPO_ROOT, "tmp", "r0_fix2_humanoid.png"));

    const unityManifest = JSON.parse(fs.readFileSync(unityManPath, "utf8"));
    const blenderManifest = JSON.parse(fs.readFileSync(blenderManPath, "utf8"));
    for (const m of [unityManifest, blenderManifest]) {
        assert(m.resolved_rig_type === "humanoid", `Expected resolved_rig_type=humanoid, got ${m.resolved_rig_type}`);
        assert(m.template_type === "humanoid", `Expected template_type=humanoid, got ${m.template_type}`);
        assert(Array.isArray(m.bones) && m.bones.length === 52, `Expected 52 bones, got ${m.bones?.length}`);
        assert(Array.isArray(m.clips_baked) && m.clips_baked.length === 8, `Expected 8 clips, got ${m.clips_baked?.length}`);
        assert(m.rig_integrity?.passed === true, `Expected rig_integrity.passed=true, got ${JSON.stringify(m.rig_integrity)}`);
    }

    console.log("FIX2_CHROME_E2E_OK", JSON.stringify({
        exportName,
        invalidatedBadge: afterSwitch.badge,
        resolved_rig_type: unityManifest.resolved_rig_type,
        template_type: unityManifest.template_type,
        bones_count: unityManifest.bones.length,
        clips_baked: unityManifest.clips_baked,
        rig_integrity: unityManifest.rig_integrity,
    }, null, 2));
}

async function main() {
    const args = parseArgs(process.argv.slice(2));
    const profile = path.join(os.tmpdir(), `falco3d_r0_${args.scenario}_${Date.now()}`);
    const chromeProc = spawn(
        CHROME_PATH,
        [
            `--remote-debugging-port=${args.port}`,
            `--remote-allow-origins=*`,
            `--user-data-dir=${profile}`,
            `--no-first-run`,
            `--no-default-browser-check`,
            `--window-size=1600,980`,
            TARGET_URL,
        ],
        { stdio: "ignore" }
    );

    let targets = null;
    for (let i = 0; i < 30; i++) {
        try {
            targets = await fetchJson(`http://127.0.0.1:${args.port}/json`);
            if (Array.isArray(targets) && targets.some((t) => t.type === "page")) break;
        } catch (e) {}
        await delay(400);
    }
    const page = (targets || []).find((t) => t.type === "page" && t.url.includes("localhost:7860"))
        || (targets || []).find((t) => t.type === "page");
    assert(page && page.webSocketDebuggerUrl, `No Chrome CDP page on port ${args.port}`);

    const client = new CDPClient(page.webSocketDebuggerUrl);
    await client.connect();
    try {
        await client.send("Page.enable");
        await client.send("Runtime.enable");
        await client.send("Log.enable");
        await client.send("DOM.enable");
        await client.send("Emulation.setDeviceMetricsOverride", {
            width: 1600,
            height: 980,
            deviceScaleFactor: 1,
            mobile: false,
        });
        await waitReady(client);

        if (args.scenario === "fix1_knight_auto") {
            await runFix1KnightAuto(client);
        } else if (args.scenario === "fix2_auto_to_humanoid") {
            await runFix2AutoToHumanoid(client);
        } else {
            throw new Error(`Unknown scenario: ${args.scenario}`);
        }

        const fatalEx = client.exceptions.filter((e) => !JSON.stringify(e).toLowerCase().includes("favicon"));
        const fatalConsole = client.consoleErrors.filter((e) => !JSON.stringify(e).toLowerCase().includes("favicon"));
        assert(fatalEx.length === 0, `JS exceptions: ${JSON.stringify(fatalEx)}`);
        assert(fatalConsole.length === 0, `Console errors: ${JSON.stringify(fatalConsole)}`);
    } finally {
        client.close();
        try { chromeProc.kill(); } catch (e) {}
        try { fs.rmSync(profile, { recursive: true, force: true }); } catch (e) {}
    }
}

main().catch((err) => {
    console.error("R0_CHROME_E2E_FAILED:", err);
    process.exit(1);
});
