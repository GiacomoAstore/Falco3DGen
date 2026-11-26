const { spawn } = require('child_process');
const http = require('http');
const fs = require('fs');
const path = require('path');
const os = require('os');

const CHROME_PATH = "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe";
const CHROME_PORT = 9227;
const TARGET_URL = "http://localhost:7860";
const REPO_ROOT = path.resolve(__dirname, "..");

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

    close() {
        if (this.ws) this.ws.close();
    }
}

function assert(cond, msg) {
    if (!cond) throw new Error(msg);
}

async function main() {
    const exportName = "PhaseE_Humanoid_Rig";
    const expectedDir = path.join(REPO_ROOT, "exports", exportName);
    if (fs.existsSync(expectedDir)) {
        fs.rmSync(expectedDir, { recursive: true, force: true });
    }

    const profile = path.join(os.tmpdir(), "falco3d_phase_e_chrome_" + Date.now());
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

    let targets = null;
    for (let i = 0; i < 30; i++) {
        try {
            targets = await fetchJson(`http://127.0.0.1:${CHROME_PORT}/json`);
            if (Array.isArray(targets) && targets.some((t) => t.type === "page")) break;
        } catch (e) {}
        await delay(400);
    }
    let page = (targets || []).find((t) => t.type === "page" && t.url.includes("localhost:7860"))
        || (targets || []).find((t) => t.type === "page");
    assert(page && page.webSocketDebuggerUrl, "No Chrome CDP page found on port " + CHROME_PORT);

    const client = new CDPClient(page.webSocketDebuggerUrl);
    await client.connect();
    try {
        await client.send("Page.enable");
        await client.send("Runtime.enable");
        await client.send("Log.enable");
        await client.send("Page.navigate", { url: TARGET_URL });

        console.log("[1/5] Waiting for AI Pronto | Blender Pronto...");
        let ready = false;
        for (let i = 0; i < 60; i++) {
            const state = await client.eval(`(() => ({
                pill: document.getElementById('server-status-pill')?.textContent?.trim() || '',
                cards: document.querySelectorAll('#examples-grid .example-item').length,
                hasFingersCheck: !!document.getElementById('include-fingers-check'),
                hasFaceCheck: !!document.getElementById('include-face-check')
            }))()`);
            if (state.pill.includes("AI Pronto | Blender Pronto") && state.cards > 0 && state.hasFingersCheck && state.hasFaceCheck) {
                ready = true;
                console.log("   Ready:", state);
                break;
            }
            await delay(500);
        }
        assert(ready, "UI failed to reach ready state with Phase E controls");

        console.log("[2/5] Loading humanoid GLB from gallery...");
        const clickInfo = await client.eval(`(() => {
            const cards = [...document.querySelectorAll('#examples-grid .example-item')];
            const card = cards.find(c => (c.title || '').includes('RobotTurnaround'))
                || cards.find(c => (c.title || '').includes('falco3dgen_humanoid'))
                || cards.find(c => (c.title || '').includes('.glb') && !(c.title || '').includes('${exportName}'))
                || cards.find(c => !(c.title || '').includes('${exportName}'))
                || cards[0];
            if (!card) return null;
            const info = {
                title: card.title || card.textContent.trim(),
                hasOnclick: typeof card.onclick,
                hasResetMV: typeof resetModelViewer,
            };
            card.click();
            info.glbAfterClick = typeof extractedGlbPath !== 'undefined' ? extractedGlbPath : null;
            return info;
        })()`);
        console.log("   Clicked gallery card:", clickInfo);

        let glbLoaded = false;
        for (let i = 0; i < 30; i++) {
            const st = await client.eval(`(() => {
                const mv = document.querySelector('model-viewer');
                const stTab = document.getElementById('mode-tab-skeleton-studio');
                return {
                    mvSrc: mv ? (mv.src || mv.getAttribute('src') || null) : null,
                    studioActive: stTab ? stTab.classList.contains('active') : false,
                    rigDisabled: document.getElementById('rig-btn')?.disabled ?? null
                };
            })()`);
            if (st.mvSrc || st.studioActive) {
                glbLoaded = true;
                console.log("   Loaded GLB state:", st);
                break;
            }
            await delay(400);
        }
        assert(glbLoaded, "Failed to load humanoid GLB from gallery (clickInfo=" + JSON.stringify(clickInfo) + ", ex=" + JSON.stringify(client.exceptions) + ")");

        console.log("[3/5] Enabling Humanoid + Walk + 30-bone Fingers + Face Rig & Blendshapes...");
        await client.eval(`(() => {
            const setCheck = (id, val) => {
                const el = document.getElementById(id);
                if (el && el.checked !== val) el.click();
            };
            setCheck('enable-skeleton-check', true);
            setCheck('enable-animation-check', true);
            setCheck('force-humanoid-check', true);
            setCheck('include-fingers-check', true);
            setCheck('include-face-check', true);
            const rigSel = document.getElementById('rig-type');
            if (rigSel) { rigSel.value = 'humanoid'; rigSel.dispatchEvent(new Event('change')); }
            const animSel = document.getElementById('anim-preset');
            if (animSel) { animSel.value = 'walk'; animSel.dispatchEvent(new Event('change')); }
            const studioAnim = document.getElementById('studio-anim-preset');
            if (studioAnim) { studioAnim.value = 'walk'; studioAnim.dispatchEvent(new Event('change')); }
        })()`);

        console.log("[4/5] Clicking #rig-btn and confirming #export-name-modal...");
        await client.eval(`document.getElementById('rig-btn').click()`);
        await delay(300);

        const modalVisible = await client.eval(`getComputedStyle(document.getElementById('export-name-modal')).display !== 'none'`);
        assert(modalVisible, "#export-name-modal did not open");

        await client.eval(`(() => {
            const inp = document.getElementById('export-model-name-input');
            inp.value = '${exportName}';
            inp.dispatchEvent(new Event('input'));
            document.getElementById('export-name-confirm-btn').click();
        })()`);

        const manifestPath = path.join(expectedDir, "unity", `${exportName}_manifest.json`);
        const fbxPath = path.join(expectedDir, "unity", `${exportName}_unity.fbx`);
        const glbOutPath = path.join(expectedDir, "blender", `${exportName}_animated.glb`);
        const blendPath = path.join(expectedDir, "blender", `${exportName}_blender.blend`);

        let completed = false;
        for (let i = 0; i < 180; i++) {
            const rigBtnDisabled = await client.eval(`document.getElementById('rig-btn')?.disabled`);
            if (fs.existsSync(manifestPath) && fs.existsSync(fbxPath) && !rigBtnDisabled) {
                completed = true;
                break;
            }
            await delay(1000);
        }
        assert(completed, "Timed out waiting for Phase E Chrome export");

        console.log("[5/5] Verifying Phase E outputs & zero console errors...");
        assert(fs.existsSync(glbOutPath), `Missing ${glbOutPath}`);
        assert(fs.existsSync(blendPath), `Missing ${blendPath}`);
        const manifest = JSON.parse(fs.readFileSync(manifestPath, "utf8"));
        assert(manifest.finger_bones && manifest.finger_bones.length === 30, `Expected 30 finger bones, got ${manifest.finger_bones?.length}`);
        assert(manifest.face_bones && manifest.face_bones.length === 3, `Expected 3 face bones, got ${manifest.face_bones?.length}`);
        assert(manifest.blendshapes && manifest.blendshapes.length === 5, `Expected 5 blendshapes, got ${manifest.blendshapes?.length}`);
        assert(manifest.bones && manifest.bones.length >= 52, `Expected >=52 bones, got ${manifest.bones?.length}`);
        assert(client.exceptions.length === 0, `JS exceptions detected: ${JSON.stringify(client.exceptions)}`);
        assert(client.consoleErrors.length === 0, `Console errors detected: ${JSON.stringify(client.consoleErrors)}`);

        console.log("PHASE_E_CHROME_E2E_OK", {
            model: exportName,
            bones: manifest.bones.length,
            finger_bones: manifest.finger_bones.length,
            face_bones: manifest.face_bones,
            blendshapes: manifest.blendshapes,
            vertex_count: manifest.vertex_count,
        });
    } finally {
        client.close();
        try { chromeProc.kill(); } catch (e) {}
    }
}

main().catch((err) => {
    console.error("PHASE_E_CHROME_E2E_FAILED:", err);
    process.exit(1);
});
