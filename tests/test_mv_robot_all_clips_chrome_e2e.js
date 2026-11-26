const { spawn } = require('child_process');
const http = require('http');
const fs = require('fs');
const path = require('path');
const os = require('os');

const CHROME_PATH = "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe";
const CHROME_PORT = 9228;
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
        if (!node || !node.nodeId) throw new Error(`Selector not found: ${selector}`);
        await this.send("DOM.setFileInputFiles", {
            nodeId: node.nodeId,
            files: [filePath],
        });
    }

    async screenshot(filename) {
        fs.mkdirSync(SHOTS_DIR, { recursive: true });
        const out = await this.send("Page.captureScreenshot", { format: "png" });
        const outPath = path.join(SHOTS_DIR, filename);
        fs.writeFileSync(outPath, Buffer.from(out.data, "base64"));
        return outPath;
    }

    close() {
        if (this.ws) this.ws.close();
    }
}

function assert(cond, msg) {
    if (!cond) throw new Error(msg);
}

async function main() {
    const frontFile = path.join(REPO_ROOT, "tmp", "media_1795685371955_bdcd01af.png");
    const backFile = path.join(REPO_ROOT, "tmp", "media_1795685371954_9b745580.png");
    const leftFile = path.join(REPO_ROOT, "tmp", "media_1795685371955_2ac6bc5f.png");
    [frontFile, backFile, leftFile].forEach((f) => assert(fs.existsSync(f), `Missing image ${f}`));

    const profile = path.join(os.tmpdir(), "falco3d_mv_robot_" + Date.now());
    const chromeProc = spawn(
        CHROME_PATH,
        [
            `--remote-debugging-port=${CHROME_PORT}`,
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
                targets = await fetchJson(`http://127.0.0.1:${CHROME_PORT}/json`);
                if (Array.isArray(targets) && targets.some((t) => t.type === "page")) break;
            } catch (e) {}
            await delay(400);
        }
        const page = (targets || []).find((t) => t.type === "page" && t.url.includes("localhost:7860"))
            || (targets || []).find((t) => t.type === "page");
        assert(page && page.webSocketDebuggerUrl, "No Chrome CDP page");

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

        console.log("[1/6] Waiting for AI Pronto | Blender Pronto...");
        let azCheck = null;
        for (let i = 0; i < 120; i++) {
            azCheck = await client.eval(`(() => ({
                pill: document.getElementById('server-status-pill')?.textContent?.trim() || '',
                leftAz: document.getElementById('slot-left')?.dataset?.azimuth,
                rightAz: document.getElementById('slot-right')?.dataset?.azimuth
            }))()`);
            if (azCheck.pill.includes("AI Pronto | Blender Pronto")) break;
            await delay(500);
        }
        assert(azCheck.pill.includes("AI Pronto | Blender Pronto"), "Backend not ready");
        assert(azCheck.leftAz === "90" && azCheck.rightAz === "270", `Unexpected slot azimuths: ${JSON.stringify(azCheck)}`);

        console.log("[2/6] Uploading Front, Back, and Left Side turnaround images...");
        await client.uploadFile("#slot-input-front", frontFile);
        await client.uploadFile("#slot-input-back", backFile);
        await client.uploadFile("#slot-input-left", leftFile);

        let slotsReady = false;
        for (let i = 0; i < 120; i++) {
            const st = await client.eval(`(() => ({
                f: document.getElementById('slot-front')?.classList.contains('has-image'),
                b: document.getElementById('slot-back')?.classList.contains('has-image'),
                l: document.getElementById('slot-left')?.classList.contains('has-image'),
                radar: document.getElementById('radar-status-text')?.textContent?.trim() || '',
                genOk: !document.getElementById('generate-btn').disabled
            }))()`);
            if (st.f && st.b && st.l && st.radar.includes("3 / 4 ANGOLI") && st.genOk) {
                slotsReady = true;
                console.log("   Slots ready:", st);
                break;
            }
            await delay(500);
        }
        assert(slotsReady, "3 turnaround slots failed to populate");
        await client.screenshot("mv_robot_01_slots.png");

        console.log("[3/6] Generating Multi-View 3D (1536 Euler AAA)...");
        await client.eval(`document.getElementById('generate-btn').click()`);
        let step2Ok = false;
        for (let i = 0; i < 420; i++) {
            const st = await client.eval(`(() => ({
                p2: document.getElementById('panel-2')?.classList.contains('active'),
                frames: document.querySelectorAll('#frame-container .preview-frame').length,
                extVis: getComputedStyle(document.getElementById('extract-btn')).display !== 'none'
            }))()`);
            if (st.p2 && st.frames >= 8 && st.extVis) {
                step2Ok = true;
                break;
            }
            await delay(1000);
        }
        assert(step2Ok, "Multi-view 3D generation timed out");
        await client.screenshot("mv_robot_02_front_turntable.png");
        // Inspect back view frame (frame 4 of 8 = 180 deg)
        await client.eval(`(() => {
            const sl = document.getElementById('angle-slider');
            sl.value = 4;
            sl.dispatchEvent(new Event('input'));
        })()`);
        await delay(300);
        await client.screenshot("mv_robot_03_back_turntable.png");

        console.log("[4/6] Extracting 4K AAA GLB...");
        await client.eval(`document.getElementById('extract-btn').click()`);
        let step3Ok = false;
        for (let i = 0; i < 300; i++) {
            const st = await client.eval(`(() => ({
                p3: document.getElementById('panel-3')?.classList.contains('active'),
                rigVis: getComputedStyle(document.getElementById('rig-controls')).display !== 'none',
                rigBtnOk: !document.getElementById('rig-btn')?.disabled
            }))()`);
            if (st.p3 && st.rigVis && st.rigBtnOk) {
                step3Ok = true;
                break;
            }
            await delay(1000);
        }
        assert(step3Ok, "GLB extraction timed out");

        console.log("[5/6] Exporting Humanoid + all_standard (8 clips) + 30 fingers + face rig...");
        const exportName = "RobotTurnaround_MV_" + Date.now().toString().slice(-6);
        const expectedDir = path.join(REPO_ROOT, "exports", exportName);

        await client.eval(`(() => {
            const setCheck = (id, val) => {
                const el = document.getElementById(id);
                if (el && el.checked !== val) el.click();
            };
            setCheck('enable-skeleton-check', true);
            setCheck('enable-animation-check', true);
            setCheck('force-humanoid-check', true);
            setCheck('refine-hands-check', false);
            setCheck('include-fingers-check', true);
            setCheck('include-face-check', true);
            const rigSel = document.getElementById('rig-type');
            if (rigSel) { rigSel.value = 'humanoid'; rigSel.dispatchEvent(new Event('change')); }
            const animSel = document.getElementById('anim-preset');
            if (animSel) { animSel.value = 'all_standard'; animSel.dispatchEvent(new Event('change')); }
            const studioSel = document.getElementById('studio-anim-preset');
            if (studioSel) { studioSel.value = 'all_standard'; studioSel.dispatchEvent(new Event('change')); }
        })()`);

        await client.eval(`document.getElementById('rig-btn').click()`);
        await delay(300);
        await client.eval(`(() => {
            const inp = document.getElementById('export-model-name-input');
            inp.value = '${exportName}';
            inp.dispatchEvent(new Event('input'));
            document.getElementById('export-name-confirm-btn').click();
        })()`);

        const manifestPath = path.join(expectedDir, "unity", `${exportName}_manifest.json`);
        const fbxPath = path.join(expectedDir, "unity", `${exportName}_unity.fbx`);
        let riggedOk = false;
        for (let i = 0; i < 420; i++) {
            const rigDisabled = await client.eval(`document.getElementById('rig-btn')?.disabled`);
            if (fs.existsSync(manifestPath) && fs.existsSync(fbxPath) && !rigDisabled) {
                riggedOk = true;
                break;
            }
            await delay(1000);
        }
        assert(riggedOk, "Rigging/Export timed out");
        console.log("[6/6] Verifying Posa Base + 8 clips in UI switcher, manifest & zero console errors...");
        let switcherInfo = null;
        for (let i = 0; i < 60; i++) {
            switcherInfo = await client.eval(`(() => {
                const btns = [...document.querySelectorAll('#viewer-anim-buttons button[data-clip-name]')].map(b => b.textContent.trim());
                const hasRest = !!document.querySelector('#viewer-anim-buttons button[data-rest-pose="1"]');
                const sw = document.getElementById('viewer-anim-switcher');
                return {
                    visible: sw ? getComputedStyle(sw).display !== 'none' : false,
                    hasRest,
                    clips: btns
                };
            })()`);
            if (switcherInfo.visible && switcherInfo.hasRest && switcherInfo.clips.length === 8) break;
            await delay(500);
        }
        const manifest = JSON.parse(fs.readFileSync(manifestPath, "utf8"));
        assert(manifest.clips_baked && manifest.clips_baked.length === 8, `Expected 8 baked clips, got ${JSON.stringify(manifest.clips_baked)}`);
        assert(manifest.finger_bones && manifest.finger_bones.length === 30, `Expected 30 finger bones`);
        assert(manifest.face_bones && manifest.face_bones.length === 3, `Expected 3 face bones`);
        assert(manifest.blendshapes && manifest.blendshapes.length === 5, `Expected 5 blendshapes`);
        assert(switcherInfo.visible && switcherInfo.hasRest && switcherInfo.clips.length === 8, `Expected Posa Base + 8 UI clip switcher buttons, got ${JSON.stringify(switcherInfo)}`);
        assert(client.exceptions.length === 0, `JS exceptions: ${JSON.stringify(client.exceptions)}`);
        assert(client.consoleErrors.length === 0, `Console errors: ${JSON.stringify(client.consoleErrors)}`);
        await client.screenshot("mv_robot_04_rigged_8clips.png");

        console.log("MV_ROBOT_8CLIPS_CHROME_E2E_OK", {
            clips_baked: manifest.clips_baked,
            ui_switcher_clips: switcherInfo.clips,
            bones: manifest.bones.length,
            vertex_count: manifest.vertex_count,
            textures: manifest.textures_exported,
        });
    } finally {
        if (client) client.close();
        try { chromeProc.kill(); } catch (e) {}
    }
}

main().catch((err) => {
    console.error("MV_ROBOT_8CLIPS_CHROME_E2E_FAILED:", err);
    process.exit(1);
});
