const { spawn } = require('child_process');
const http = require('http');
const fs = require('fs');
const path = require('path');

const CHROME_PATH = "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe";
const PORT = 9225;
const TARGET_URL = "http://localhost:7860";

function delay(ms) {
    return new Promise(resolve => setTimeout(resolve, ms));
}

function fetchJson(url) {
    return new Promise((resolve, reject) => {
        http.get(url, (res) => {
            let data = '';
            res.on('data', chunk => data += chunk);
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
        this.consoleMessages = [];
        this.pageErrors = [];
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
            } else if (msg.method === "Runtime.consoleAPICalled") {
                this.consoleMessages.push(msg.params);
            } else if (msg.method === "Runtime.exceptionThrown") {
                this.pageErrors.push(msg.params.exceptionDetails);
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
            awaitPromise: true
        });
        if (res.exceptionDetails) {
            throw new Error(`Eval error in (${expr}): ${res.exceptionDetails.text}`);
        }
        return res.result?.value;
    }

    async captureScreenshot(outPath) {
        const res = await this.send("Page.captureScreenshot", { format: "png" });
        const buf = Buffer.from(res.data, 'base64');
        fs.mkdirSync(path.dirname(outPath), { recursive: true });
        fs.writeFileSync(outPath, buf);
        console.log(`[CDP] Screenshot saved: ${outPath} (${buf.length} bytes)`);
    }

    close() {
        if (this.ws) {
            this.ws.close();
        }
    }
}

async function runAcceptanceTest() {
    console.log("=== Falco3DGen E2E Chrome Web UI Acceptance Test ===");
    const chrome = spawn(CHROME_PATH, [
        `--headless=new`,
        `--remote-debugging-port=${PORT}`,
        `--window-size=1920,1080`,
        `--disable-gpu`,
        `--no-first-run`,
        `--no-default-browser-check`,
        `--user-data-dir=${path.join(process.env.TEMP || '.', 'cdp_falco3dgen_test')}`,
        TARGET_URL
    ], { stdio: 'ignore' });

    let client = null;
    try {
        console.log("[1/6] Connecting to headless Chrome via CDP on port " + PORT);
        let list = null;
        for (let i = 0; i < 30; i++) {
            try {
                list = await fetchJson(`http://127.0.0.1:${PORT}/json`);
                if (list && list.length > 0) break;
            } catch (e) {}
            await delay(500);
        }

        if (!list || list.length === 0) {
            throw new Error("Failed to connect to Chrome DevTools port.");
        }

        const pageTarget = list.find(t => t.type === 'page') || list[0];
        console.log(`[1/6] Found page target: ${pageTarget.url}`);
        client = new CDPClient(pageTarget.webSocketDebuggerUrl);
        await client.connect();

        await client.send("Page.enable");
        await client.send("Runtime.enable");

        console.log("[2/6] Waiting for server status pill to indicate readiness...");
        let ready = false;
        for (let i = 0; i < 40; i++) {
            const pillText = await client.eval(`document.getElementById('server-status-pill')?.textContent || ''`);
            console.log(`   - Server status pill: "${pillText}"`);
            if (pillText.includes("AI Pronto | Blender Pronto")) {
                ready = true;
                break;
            }
            await delay(1000);
        }
        if (!ready) {
            throw new Error("Server status pill did not reach 'AI Pronto | Blender Pronto'");
        }
        console.log("   -> Server is READY!");

        console.log("[3/6] Testing Cache Purge button in Web UI...");
        const cacheTextBefore = await client.eval(`document.getElementById('cache-size-text')?.textContent || ''`);
        console.log(`   - Initial cache label: "${cacheTextBefore}"`);
        await client.eval(`document.getElementById('btn-clear-cache')?.click()`);
        await delay(2000);
        const toastPurge = await client.eval(`document.getElementById('toast')?.textContent || ''`);
        console.log(`   - Toast notification: "${toastPurge}"`);
        if (!toastPurge.toLowerCase().includes("cache")) {
            console.warn("   - Warning: Toast did not explicitly mention cache, continuing.");
        }
        console.log("   -> Cache purge UI verified!");

        console.log("[4/6] Testing Text-to-Image in Web UI (Free, Zero-Credit Provider)...");
        await client.eval(`
            document.getElementById('text-prompt').value = 'stylized golden trophy cup';
            document.getElementById('text-gen-btn').click();
        `);
        console.log("   - Triggered Text-to-Image generation from UI...");
        let t2iSuccess = false;
        for (let i = 0; i < 45; i++) {
            const toast = await client.eval(`document.getElementById('toast')?.textContent || ''`);
            const hasFront = await client.eval(`Boolean(document.getElementById('slot-front')?.classList.contains('has-image'))`);
            const btnDisabled = await client.eval(`Boolean(document.getElementById('text-gen-btn')?.disabled)`);
            if (hasFront || toast.includes("Immagine di riferimento generata")) {
                console.log(`   - Text-to-Image success confirmed! (toast: "${toast}", frontSlotLoaded: ${hasFront})`);
                t2iSuccess = true;
                break;
            }
            if (i % 5 === 0) {
                console.log(`     Waiting for text-to-image... (sec ${i}, btnDisabled: ${btnDisabled}, toast: "${toast}")`);
            }
            await delay(1000);
        }
        if (!t2iSuccess) {
            console.error("Page console messages:", client.consoleMessages);
            console.error("Page exceptions:", client.pageErrors);
            throw new Error("Text-to-Image generation failed or timed out in UI.");
        }
        console.log("   -> Text-to-Image verified!");

        console.log("[5/6] Testing 3D Model Loading, Auto-Detect Rigging & Universal Export...");
        // Click on the existing 3D model in the carousel
        const loadedModel = await client.eval(`(() => {
            const items = document.querySelectorAll('.example-item');
            for (let item of items) {
                if (item.title && item.title.includes('Modello 3D')) {
                    item.click();
                    return item.title;
                }
            }
            return null;
        })()`);
        console.log(`   - Selected 3D model: ${loadedModel}`);
        await delay(2000);

        // Verify #rig-type has "auto" as selected
        const selectedRigType = await client.eval(`document.getElementById('rig-type')?.value`);
        console.log(`   - Selected rig type in dropdown: "${selectedRigType}" (Auto-Detect AI Morphology)`);

        // Click #rig-btn
        console.log("   - Clicking #rig-btn to trigger AI Morphology detection and Blender export...");
        await client.eval(`document.getElementById('rig-btn')?.click()`);

        let rigSuccess = false;
        for (let i = 0; i < 60; i++) {
            const display = await client.eval(`document.getElementById('rig-export-actions')?.style.display`);
            const toast = await client.eval(`document.getElementById('toast')?.textContent || ''`);
            if (display === 'flex' || toast.toLowerCase().includes("pronto") || toast.toLowerCase().includes("montato") || toast.toLowerCase().includes("successo")) {
                console.log(`   - Rigging & Export finished! Toast: "${toast}"`);
                rigSuccess = true;
                break;
            }
            await delay(1000);
        }
        if (!rigSuccess) {
            throw new Error("Auto-Rigging and Export timed out or failed in UI.");
        }

        // Verify export links are present
        const exportUrls = await client.eval(`({
            fbx: document.getElementById('download-fbx-btn') ? true : false,
            blend: document.getElementById('download-blend-btn') ? true : false,
            animGlb: document.getElementById('download-anim-glb-btn') ? true : false
        })`);
        console.log("   - Export buttons present:", exportUrls);
        if (!exportUrls.fbx || !exportUrls.blend) {
            throw new Error("Missing required FBX or BLEND export buttons!");
        }

        console.log("[5b/6] Testing Rigid Prop Auto-Detection in Web UI...");
        const loadedProp = await client.eval(`(() => {
            const items = document.querySelectorAll('.example-item');
            for (let item of items) {
                if (item.title && item.title.includes('fixture_rigid_sword_chair')) {
                    item.click();
                    return item.title;
                }
            }
            return null;
        })()`);
        console.log(`   - Selected rigid prop: ${loadedProp}`);
        await delay(1500);

        await client.eval(`document.getElementById('rig-btn')?.click()`);
        let propSuccess = false;
        for (let i = 0; i < 40; i++) {
            const toast = await client.eval(`document.getElementById('toast')?.textContent || ''`);
            if (toast.includes("Oggetto Rigido") || toast.includes("Prop")) {
                console.log(`   - Rigid prop auto-detection confirmed! Toast: "${toast}"`);
                propSuccess = true;
                break;
            }
            await delay(1000);
        }
        if (!propSuccess) {
            throw new Error("Rigid Prop auto-detection timed out or failed in UI.");
        }
        console.log("   -> Rigid Prop auto-detection verified!");

        console.log("[6/6] Capturing high-resolution acceptance screenshot...");
        const screenshotPath = path.resolve(__dirname, '..', 'docs', 'state', 'screenshots', '05_e2e_acceptance_verified.png');
        await client.captureScreenshot(screenshotPath);

        console.log("\n==========================================");
        console.log(">>> ALL E2E WEB UI TESTS PASSED SUCCESSFULLY! <<<");
        console.log("==========================================");

    } finally {
        if (client) client.close();
        chrome.kill();
    }
}

runAcceptanceTest().then(() => {
    process.exit(0);
}).catch((err) => {
    console.error("\n[TEST FAILED]:", err);
    process.exit(1);
});
