const { spawn } = require('child_process');
const http = require('http');
const fs = require('fs');
const path = require('path');
const os = require('os');

const CHROME_PATH = "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe";
const PORT = 9226;
const TARGET_URL = "http://localhost:7860";
const REPO_ROOT = path.resolve(__dirname, "..");
const SHOTS_DIR = path.join(REPO_ROOT, "tmp", "e2e_shots");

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
                if (msg.error) {
                    reject(new Error(msg.error.message || JSON.stringify(msg.error)));
                } else {
                    resolve(msg.result);
                }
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

    async screenshot(filename) {
        fs.mkdirSync(SHOTS_DIR, { recursive: true });
        const out = await this.send("Page.captureScreenshot", { format: "png" });
        const outPath = path.join(SHOTS_DIR, filename);
        fs.writeFileSync(outPath, Buffer.from(out.data, "base64"));
        console.log(`   [Screenshot] Saved ${outPath}`);
        return outPath;
    }

    async uploadFile(selector, filePath) {
        const doc = await this.send("DOM.getDocument", { depth: -1 });
        const node = await this.send("DOM.querySelector", {
            nodeId: doc.root.nodeId,
            selector: selector,
        });
        if (!node || !node.nodeId) {
            throw new Error(`Selector not found for file upload: ${selector}`);
        }
        await this.send("DOM.setFileInputFiles", {
            nodeId: node.nodeId,
            files: [filePath],
        });
    }

    close() {
        if (this.ws) this.ws.close();
    }
}

function assert(cond, msg) {
    if (!cond) throw new Error(`ASSERTION FAILED: ${msg}`);
}

async function runChromeE2E() {
    fs.mkdirSync(SHOTS_DIR, { recursive: true });
    const profile = path.join(os.tmpdir(), "falco3d_chrome_e2e_" + Date.now());
    console.log(`[1/7] Launching Google Chrome on port ${PORT} -> ${TARGET_URL}`);

    const chromeProc = spawn(
        CHROME_PATH,
        [
            `--remote-debugging-port=${PORT}`,
            `--remote-allow-origins=*`,
            `--user-data-dir=${profile}`,
            `--no-first-run`,
            `--no-default-browser-check`,
            `--window-size=1600,980`,
            TARGET_URL,
        ],
        { stdio: "ignore" }
    );

    let client = null;
    try {
        let targets = null;
        for (let i = 0; i < 30; i++) {
            try {
                targets = await fetchJson(`http://127.0.0.1:${PORT}/json`);
                if (Array.isArray(targets) && targets.some((t) => t.type === "page")) break;
            } catch (e) {}
            await delay(400);
        }
        const page = (targets || []).find((t) => t.type === "page" && t.url.includes("localhost:7860")) || (targets || []).find((t) => t.type === "page");
        assert(page && page.webSocketDebuggerUrl, "Could not connect to Chrome CDP page");

        client = new CDPClient(page.webSocketDebuggerUrl);
        await client.connect();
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

        // Step 1: Engine status, Italian UI, cleanup buttons & clean zero-404 gallery
        console.log("[2/7] Checking #server-status-pill, branding, 2-mode tabs, cleanup buttons, and gallery...");
        let pillInfo = null;
        let uiCheck = null;
        for (let i = 0; i < 40; i++) {
            pillInfo = await client.eval(`(() => {
                const p = document.getElementById('server-status-pill');
                return p ? { text: p.textContent.trim(), color: getComputedStyle(p).color } : null;
            })()`);
            uiCheck = await client.eval(`(() => {
                const mvTop = document.getElementById('load-mv-example-btn-top');
                return {
                    title: document.title,
                    logo: !!document.getElementById('falcon-logo'),
                    tabGen: !!document.getElementById('mode-tab-generate'),
                    tabStudio: !!document.getElementById('mode-tab-skeleton-studio'),
                    rigModeSel: [...(document.getElementById('rig-mode-selector')?.options || [])].map(o => o.value),
                    hasCleanHeaderBtn: !!document.getElementById('btn-clear-cache'),
                    hasCleanGalleryBtn: !!document.getElementById('btn-clean-gallery'),
                    galleryLoaded: (document.getElementById('examples-grid')?.innerHTML || '').trim().length > 0,
                    galleryCount: document.querySelectorAll('#examples-grid .example-item').length,
                    mvTopVisible: mvTop ? getComputedStyle(mvTop).display !== 'none' : false,
                    skelDefaultOff: document.getElementById('enable-skeleton-check')?.checked === false,
                    animDefaultOff: document.getElementById('enable-animation-check')?.checked === false,
                };
            })()`);
            if (pillInfo && pillInfo.text.includes("AI Pronto | Blender Pronto") && uiCheck.galleryLoaded) break;
            if (client.exceptions.length > 0) {
                throw new Error(`Early JS exception during page init: ${JSON.stringify(client.exceptions)}`);
            }
            await delay(500);
        }
        const samplesStatus = await client.eval(`(async () => (await fetch('/api/samples')).json())()`);
        assert(pillInfo && pillInfo.text.includes("AI Pronto | Blender Pronto"), `Unexpected status pill: ${JSON.stringify(pillInfo)}`);
        assert(uiCheck.logo && uiCheck.tabGen && uiCheck.tabStudio, `Missing header UI elements: ${JSON.stringify(uiCheck)}`);
        assert(uiCheck.hasCleanHeaderBtn && uiCheck.hasCleanGalleryBtn, `Missing cleanup buttons: ${JSON.stringify(uiCheck)}`);
        assert(uiCheck.skelDefaultOff && uiCheck.animDefaultOff, `Skeleton and animation must be OFF by default: ${JSON.stringify(uiCheck)}`);
        assert(uiCheck.rigModeSel.includes("humanoid") && uiCheck.rigModeSel.includes("manual") && uiCheck.rigModeSel.includes("prop"), `Missing rig modes: ${uiCheck.rigModeSel}`);
        if (!samplesStatus.has_mv_example) {
            assert(!uiCheck.mvTopVisible, "#load-mv-example-btn-top should be hidden when no demo PNGs exist");
        }
        console.log(`   PASS: ${pillInfo.text} | Clean gallery items: ${uiCheck.galleryCount} | has_mv_example=${samplesStatus.has_mv_example}`);

        const fastStudio = process.argv.includes("--fast-studio");

        // Step 2: 4-View Studio generation & extraction flow (skipped in clean repo --fast-studio if demo PNGs omitted)
        if (samplesStatus.has_mv_example) {
            console.log("[3/7] Testing 4-View Studio (Load 4-View -> Generate -> Extract GLB)...");
            await client.eval(`document.getElementById('load-mv-example-btn-top').click()`);
            let radar = null;
            for (let i = 0; i < 60; i++) {
                radar = await client.eval(`(() => {
                    const slots = ['front', 'right', 'back', 'left'];
                    const ok = slots.every(s => document.getElementById('slot-' + s)?.classList.contains('has-image'));
                    const txt = document.getElementById('radar-status-text')?.textContent.trim() || '';
                    const genOk = !document.getElementById('generate-btn').disabled;
                    return { ok, txt, genOk };
                })()`);
                if (radar.ok && radar.txt.includes("4 / 4 ANGOLI") && radar.genOk) break;
                await delay(1000);
            }
            assert(radar && radar.ok && radar.genOk, `4-View load timeout: ${JSON.stringify(radar)}`);
            await client.screenshot("01_4view_studio_ready.png");
        } else {
            console.log("[3/7] Skipping 4-View demo button (clean repository without bundled demo PNGs)...");
        }

        if (fastStudio) {
            if (uiCheck.galleryCount > 0) {
                console.log("   [--fast-studio] Loading existing 3D model from gallery...");
                await client.eval(`(() => {
                    const cards = [...document.querySelectorAll('#examples-grid .example-item')];
                    const glbCard = cards.find(c => (c.title || '').includes('result_') && (c.title || '').includes('.glb')) || cards[0];
                    if (glbCard) glbCard.click();
                })()`);
                await delay(1500);
                await client.screenshot("02_extracted_3d_model.png");
            }
        } else {
            await client.eval(`document.getElementById('generate-btn').click()`);
            let step2Ok = false;
            for (let i = 0; i < 360; i++) {
                const st = await client.eval(`(() => ({
                    p2: document.getElementById('panel-2')?.classList.contains('active'),
                    frames: document.querySelectorAll('#frame-container .preview-frame').length,
                    extVis: getComputedStyle(document.getElementById('extract-btn')).display !== 'none'
                }))()`);
                if (st.p2 && st.frames >= 8 && st.extVis) {
                    step2Ok = true;
                    break;
                }
                if (i % 15 === 0) console.log(`   ... generating 3D latent (${i}s)...`);
                await delay(1000);
            }
            assert(step2Ok, "Step 2 turntable generation failed/timed out");

            await client.eval(`document.getElementById('extract-btn').click()`);
            let step3Info = null;
            for (let i = 0; i < 240; i++) {
                const st = await client.eval(`(() => ({
                    p3: document.getElementById('panel-3')?.classList.contains('active'),
                    src: document.getElementById('main-3d-viewer')?.src || '',
                    rigVis: getComputedStyle(document.getElementById('rig-controls')).display !== 'none'
                }))()`);
                if (st.p3 && st.src && st.rigVis) {
                    step3Info = st;
                    break;
                }
                if (i % 15 === 0) console.log(`   ... extracting GLB (${i}s)...`);
                await delay(1000);
            }
            assert(step3Info && step3Info.src, "Step 3 GLB extraction failed");
            await delay(1200);
            await client.screenshot("02_extracted_3d_model.png");
            console.log(`   PASS: Generated & extracted ${step3Info.src}`);
        }

        // Step 3: Skeleton & Animation Studio -> Upload Humanoid GLB -> +Chain/Undo/Redo -> Crouch Mocap
        console.log("[4/7] Testing Skeleton & Animation Studio (Humanoid overlay, +Chain/Undo/Redo, Crouch Mocap)...");
        await client.eval(`document.getElementById('mode-tab-skeleton-studio').click()`);
        await client.eval(`document.getElementById('ui-advanced-btn')?.click()`);
        await delay(600);

        const humanPath = path.join(REPO_ROOT, "tests", "fixtures", "fixture_canonical_apose.glb");
        assert(fs.existsSync(humanPath), `Missing humanoid fixture: ${humanPath}`);
        await client.eval(`document.getElementById('skeleton-template-select').value = 'auto';`);
        await client.uploadFile("#studio-upload-glb-input", humanPath);

        let skelReady = null;
        for (let i = 0; i < 40; i++) {
            skelReady = await client.eval(`(() => {
                const hud = getComputedStyle(document.getElementById('skeleton-editor-hud')).display !== 'none';
                const bar = getComputedStyle(document.getElementById('skeleton-structural-toolbar')).display !== 'none';
                const badge = document.getElementById('skel-validation-badge')?.textContent || '';
                const lines = document.querySelectorAll('#skeleton-canvas-overlay line').length;
                const dots = document.querySelectorAll('#skeleton-canvas-overlay circle').length;
                const mv = document.getElementById('main-3d-viewer');
                const src = mv?.src || '';
                const hasAutoRotateAttr = mv ? mv.hasAttribute('auto-rotate') : true;
                const autoRotateProp = mv ? Boolean(mv.autoRotate) : true;
                const theta = mv?.getCameraOrbit ? mv.getCameraOrbit().theta : null;
                return { hud, bar, badge, lines, dots, src, hasAutoRotateAttr, autoRotateProp, theta };
            })()`);
            if (skelReady.hud && skelReady.bar && /^\d+ ossa/.test(skelReady.badge) && skelReady.badge.includes("UMANOIDE") && !skelReady.badge.includes("ERRORE") && skelReady.lines >= 15 && skelReady.dots >= 15) break;
            await delay(500);
        }
        const baseBoneCount = Number.parseInt(skelReady?.badge || "", 10);
        assert(skelReady && Number.isFinite(baseBoneCount) && !skelReady.badge.includes("ERRORE") && skelReady.lines >= 15, `Humanoid skeleton overlay not ready: ${JSON.stringify(skelReady)}`);
        assert(!skelReady.hasAutoRotateAttr && !skelReady.autoRotateProp, `Auto-rotate must be OFF in Skeleton Studio: ${JSON.stringify(skelReady)}`);
        await delay(2000);
        const thetaAfter = await client.eval(`document.getElementById('main-3d-viewer')?.getCameraOrbit?.().theta ?? null`);
        assert(skelReady.theta !== null && Math.abs(thetaAfter - skelReady.theta) < 1e-4, `Model rotated unexpectedly in Skeleton Studio: before=${skelReady.theta}, after=${thetaAfter}`);
        await client.screenshot("03_studio_humanoid_skeleton_overlay.png");
        console.log(`   PASS: Skeleton overlay drawn & camera steady (${skelReady.lines} bones, badge: "${skelReady.badge}")`);

        // Structural edit test: +Catena -> Undo -> Redo -> Undo
        const beforeBadge = skelReady.badge;
        await client.eval(`document.getElementById('skel-add-chain-btn').click()`);
        await delay(900);
        const afterAdd = await client.eval(`document.getElementById('skel-validation-badge')?.textContent`);
        assert(afterAdd !== beforeBadge && afterAdd.includes(`${baseBoneCount + 3} ossa`), `Expected ${baseBoneCount + 3} ossa after +Catena, got '${afterAdd}' (before '${beforeBadge}')`);

        await client.eval(`document.getElementById('skel-undo-btn').click()`);
        await delay(700);
        const afterUndo = await client.eval(`document.getElementById('skel-validation-badge')?.textContent`);
        assert(afterUndo.includes(`${baseBoneCount} ossa`), `Expected ${baseBoneCount} ossa after Undo, got '${afterUndo}'`);

        await client.eval(`document.getElementById('skel-redo-btn').click()`);
        await delay(700);
        const afterRedo = await client.eval(`document.getElementById('skel-validation-badge')?.textContent`);
        assert(afterRedo.includes(`${baseBoneCount + 3} ossa`), `Expected ${baseBoneCount + 3} ossa after Redo, got '${afterRedo}'`);

        await client.eval(`document.getElementById('skel-undo-btn').click()`);
        await delay(700);
        console.log(`   PASS: +Catena / Undo / Redo verified (${beforeBadge} -> ${afterAdd} -> ${afterUndo} -> ${afterRedo})`);

        // Run Humanoid Mocap Retargeting with Crouch animation
        console.log("[5/7] Checking opt-in defaults & triggering Humanoid Mocap 'crouch' via Web UI...");
        await client.eval(`(() => {
            const animChk = document.getElementById('enable-animation-check');
            animChk.checked = true;
            animChk.onchange();
            if (document.getElementById('anim-preset').value !== 'all_standard') {
                throw new Error('Enabling animation did not default to all_standard');
            }
            if (document.getElementById('refine-hands-check')) {
                throw new Error('Legacy destructive Mani HD toggle (#refine-hands-check) must be removed');
            }
            for (const optId of ['include-fingers-check', 'include-face-check']) {
                const optChk = document.getElementById(optId);
                if (!optChk) {
                    throw new Error('Phase E toggle (#' + optId + ') missing');
                }
                if (optChk.checked) {
                    throw new Error('Phase E toggle (#' + optId + ') must be OFF by default');
                }
            }
            window.syncRigModeUI('humanoid');
            const sel = document.getElementById('anim-preset');
            sel.value = 'crouch';
            sel.dispatchEvent(new Event('change'));
            document.getElementById('rig-btn').click();
            const inp = document.getElementById('export-model-name-input');
            if (inp) {
                inp.value = 'ChromeStudioHero';
                inp.dispatchEvent(new Event('input'));
                document.getElementById('export-name-confirm-btn')?.click();
            }
        })()`);
        let humRigOk = null;
        for (let i = 0; i < 120; i++) {
            const st = await client.eval(`(() => ({
                actionsVis: getComputedStyle(document.getElementById('rig-export-actions')).display !== 'none',
                mvSrc: document.getElementById('main-3d-viewer')?.src || '',
                toast: document.getElementById('toast')?.textContent || '',
                fbxVis: !!document.getElementById('download-fbx-btn'),
                blendVis: !!document.getElementById('download-blend-btn'),
                glbVis: !!document.getElementById('download-anim-glb-btn'),
            }))()`);
            if (st.actionsVis && st.mvSrc.includes('_animated.glb')) {
                humRigOk = st;
                break;
            }
            await delay(1000);
        }
        assert(humRigOk && humRigOk.fbxVis && humRigOk.blendVis && humRigOk.glbVis, `Humanoid crouch rig timeout/failure: ${JSON.stringify(humRigOk)}`);
        await delay(600);
        await client.eval(`(() => { const mv = document.getElementById('main-3d-viewer'); if (mv) { mv.pause(); mv.currentTime = 1.0; } })()`);
        await delay(300);
        await client.screenshot("04_humanoid_crouch_animated.png");
        await client.eval(`(() => { const mv = document.getElementById('main-3d-viewer'); if (mv) mv.play(); })()`);
        console.log(`   PASS: Humanoid crouch exported (${humRigOk.mvSrc})`);

        // Step 4: Upload Non-Humanoid Quadruped .GLB directly into Standalone Studio
        console.log("[6/7] Uploading standalone quadruped GLB -> Auto-template -> +Chain -> Generic Walk...");
        await client.eval(`document.getElementById('skeleton-template-select').value = 'auto';`);
        const dogPath = path.join(REPO_ROOT, "tests", "fixtures", "fixture_quadruped_dog.glb");
        assert(fs.existsSync(dogPath), `Missing quadruped fixture: ${dogPath}`);
        await client.uploadFile("#studio-upload-glb-input", dogPath);

        let quadState = null;
        for (let i = 0; i < 40; i++) {
            quadState = await client.eval(`(() => ({
                tpl: document.getElementById('skeleton-template-select')?.value,
                badge: document.getElementById('skel-validation-badge')?.textContent || '',
                lines: document.querySelectorAll('#skeleton-canvas-overlay line').length,
                crouchDisabled: [...document.getElementById('anim-preset').options].find(o => o.value === 'crouch')?.disabled,
                walkDisabled: [...document.getElementById('anim-preset').options].find(o => o.value === 'walk')?.disabled,
            }))()`);
            if (quadState.badge.includes("GENERICO") && quadState.lines >= 18) break;
            await delay(500);
        }
        assert(quadState && quadState.badge.includes("GENERICO") && quadState.lines >= 18, `Quadruped proposal failed: ${JSON.stringify(quadState)}`);
        assert(quadState.crouchDisabled === true && quadState.walkDisabled === false, `Generic animation options wrong: ${JSON.stringify(quadState)}`);
        await delay(1000);
        await client.screenshot("05_quadruped_template_overlay.png");
        console.log(`   PASS: Quadruped loaded (${quadState.badge}, template=${quadState.tpl}, bones rendered=${quadState.lines})`);

        // Add chain on Quadruped -> verify bone count increment -> Run generic walk
        await client.eval(`document.getElementById('skel-add-chain-btn').click()`);
        await delay(1000);
        const quadEditedBadge = await client.eval(`document.getElementById('skel-validation-badge')?.textContent`);
        assert(quadEditedBadge.includes("24 ossa"), `Expected 24 ossa on quadruped after +Catena, got '${quadEditedBadge}'`);

        await client.eval(`(() => {
            const skelChk = document.getElementById('enable-skeleton-check');
            const animChk = document.getElementById('enable-animation-check');
            if (skelChk && !skelChk.checked) { skelChk.checked = true; skelChk.onchange(); }
            if (animChk && !animChk.checked) { animChk.checked = true; animChk.onchange(); }
            const sel = document.getElementById('anim-preset');
            sel.value = 'walk';
            sel.dispatchEvent(new Event('change'));
            document.getElementById('rig-btn').click();
            const inp = document.getElementById('export-model-name-input');
            if (inp) {
                inp.value = 'ChromeStudioQuad';
                inp.dispatchEvent(new Event('input'));
                document.getElementById('export-name-confirm-btn')?.click();
            }
        })()`);

        let quadRigOk = null;
        for (let i = 0; i < 120; i++) {
            const st = await client.eval(`(() => ({
                actionsVis: getComputedStyle(document.getElementById('rig-export-actions')).display !== 'none',
                mvSrc: document.getElementById('main-3d-viewer')?.src || '',
                toast: document.getElementById('toast')?.textContent || '',
            }))()`);
            if (st.actionsVis && st.mvSrc.includes('_animated.glb') && st.mvSrc !== humRigOk.mvSrc) {
                quadRigOk = st;
                break;
            }
            await delay(1000);
        }
        assert(quadRigOk && quadRigOk.mvSrc.includes('_animated.glb'), `Quadruped walk rig failed: ${JSON.stringify(quadRigOk)}`);
        await delay(2000);
        await client.screenshot("06_quadruped_walk_animated.png");
        console.log(`   PASS: Edited Quadruped Generic 'walk' exported (${quadRigOk.mvSrc})`);

        const skipCleanup = process.argv.includes("--skip-cleanup");
        if (!skipCleanup) {
            // Full workspace cleanup verification via Web UI button (#btn-clear-cache)
            console.log("[6.5/7] Verifying Pulisci File button purges tmp, exports, mocap clips, and refreshes gallery...");
            const preCleanStatus = await client.eval(`(async () => (await fetch('/api/cache_status')).json())()`);
            assert(preCleanStatus && preCleanStatus.total_disk_mb > 0, `Expected non-zero disk usage before cleanup, got ${JSON.stringify(preCleanStatus)}`);
            await client.eval(`document.getElementById('btn-clear-cache').click()`);

            let cleanDone = null;
            for (let i = 0; i < 40; i++) {
                cleanDone = await client.eval(`(() => ({
                    toast: document.getElementById('toast')?.textContent || '',
                    cacheText: document.getElementById('cache-size-text')?.textContent || '',
                    galleryCards: document.querySelectorAll('#examples-grid .example-item').length,
                    btnDisabled: Boolean(document.getElementById('btn-clear-cache')?.disabled),
                }))()`);
                if (!cleanDone.btnDisabled && cleanDone.toast.includes("Pulizia completata") && cleanDone.cacheText.includes("(0 MB)") && cleanDone.galleryCards === 0) {
                    break;
                }
                await delay(500);
            }
            const postModels = await client.eval(`(async () => (await fetch('/api/models')).json())()`);
            assert(cleanDone && cleanDone.toast.includes("Pulizia completata") && cleanDone.cacheText.includes("(0 MB)"), `Cleanup UI state check failed: ${JSON.stringify(cleanDone)}`);
            assert(postModels.count === 0 && cleanDone.galleryCards === 0, `Expected 0 models/cards after cleanup: models=${JSON.stringify(postModels)}, ui=${JSON.stringify(cleanDone)}`);
            console.log(`   PASS: Full cleanup verified (${cleanDone.toast} | ${cleanDone.cacheText} | models=0)`);
        } else {
            console.log("[6.5/7] Skipping cleanup button (--skip-cleanup flag set to preserve generated export assets)...");
        }

        // Console error & 404 verification
        console.log("[7/7] Checking browser console for uncaught JS exceptions and HTTP/console errors...");
        const fatalEx = client.exceptions.filter((e) => !JSON.stringify(e).toLowerCase().includes("favicon"));
        const fatalConsole = client.consoleErrors.filter((e) => !JSON.stringify(e).toLowerCase().includes("favicon"));
        assert(fatalEx.length === 0, `Uncaught JS exceptions detected: ${JSON.stringify(fatalEx)}`);
        assert(fatalConsole.length === 0, `Browser console errors / 404s detected: ${JSON.stringify(fatalConsole)}`);
        console.log(`   PASS: 0 uncaught JS exceptions, 0 console/404 errors`);
        console.log("\n=== ALL REAL GOOGLE CHROME UI E2E CHECKS PASSED! ===");
    } finally {
        if (client) client.close();
        try {
            chromeProc.kill();
        } catch (e) {}
    }
}

runChromeE2E()
    .then(() => process.exit(0))
    .catch((err) => {
        console.error(err);
        process.exit(1);
    });
