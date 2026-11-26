const { spawn } = require('child_process');
const http = require('http');
const fs = require('fs');
const path = require('path');
const os = require('os');

const CHROME_PATH = "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe";
const TARGET_URL = "http://localhost:7860";
const REPO_ROOT = path.resolve(__dirname, "..");

function parseArgs(argv) {
    const out = { scenario: "tier1", port: 9228, expectIntegrityFail: false };
    for (let i = 0; i < argv.length; i++) {
        const a = argv[i];
        if (a === "--scenario" && argv[i + 1]) out.scenario = argv[++i];
        else if (a === "--state-path" && argv[i + 1]) out.statePath = argv[++i];
        else if (a === "--glb-path" && argv[i + 1]) out.glbPath = argv[++i];
        else if (a === "--glb-url" && argv[i + 1]) out.glbUrl = argv[++i];
        else if (a === "--sample" && argv[i + 1]) out.sample = argv[++i];
        else if (a === "--export-name" && argv[i + 1]) out.exportName = argv[++i];
        else if (a === "--out-json" && argv[i + 1]) out.outJson = argv[++i];
        else if (a === "--port" && argv[i + 1]) out.port = parseInt(argv[++i], 10);
        else if (a === "--expect-integrity-fail") out.expectIntegrityFail = true;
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

    close() {
        if (this.ws) this.ws.close();
    }
}

function assert(cond, msg) {
    if (!cond) throw new Error(msg);
}

const SCENARIO_EXPORT_NAMES = {
    tier1: "PhaseF_Tier1",
    tier1_humanoid: "PhaseF_F1_Unity_Humanoid",
    oom_4096: "PhaseF_OOM_2048",
    remesh_error: "PhaseF_RemeshFallback",
    tier3_ovoxel: "PhaseF_Tier3_OVoxel",
    missing_sidecar: "PhaseF_MissingSidecar",
    rebake_integrity_pass: "PhaseG0b_RobotMV_Pass",
    g1_all_clips_rebake: "PhaseG1_AllClips_Check",
};

async function installToastObserver(client) {
    await client.eval(`(() => {
        window.__fLiteToasts = [];
        const toastEl = document.getElementById('toast');
        if (!toastEl) return false;
        const push = () => {
            const txt = (toastEl.textContent || '').trim();
            if (txt && window.__fLiteToasts[window.__fLiteToasts.length - 1] !== txt) {
                window.__fLiteToasts.push(txt);
            }
        };
        if (window.__fLiteToastObs) window.__fLiteToastObs.disconnect();
        const obs = new MutationObserver(push);
        obs.observe(toastEl, { childList: true, characterData: true, subtree: true, attributes: true });
        window.__fLiteToastObs = obs;
        return true;
    })()`);
}

async function waitForRigAndExport(client, exportName) {
    console.log(`   Triggering #rig-btn and confirming #export-name-modal for ${exportName}...`);
    await client.eval(`document.getElementById('rig-btn').click()`);
    await delay(400);

    const modalVisible = await client.eval(`getComputedStyle(document.getElementById('export-name-modal')).display !== 'none'`);
    assert(modalVisible, "#export-name-modal did not open");

    await client.eval(`(() => {
        const inp = document.getElementById('export-model-name-input');
        inp.value = ${JSON.stringify(exportName)};
        inp.dispatchEvent(new Event('input'));
        document.getElementById('export-name-confirm-btn').click();
    })()`);

    const expectedDir = path.join(REPO_ROOT, "exports", exportName);
    const unityManifest = path.join(expectedDir, "unity", `${exportName}_manifest.json`);
    const blenderManifest = path.join(expectedDir, "blender", `${exportName}_manifest.json`);
    const fbxPath = path.join(expectedDir, "unity", `${exportName}_unity.fbx`);
    const blendPath = path.join(expectedDir, "blender", `${exportName}_blender.blend`);
    const glbOutPath = path.join(expectedDir, "blender", `${exportName}_animated.glb`);

    let completed = false;
    for (let i = 0; i < 240; i++) {
        const rigBtnDisabled = await client.eval(`document.getElementById('rig-btn')?.disabled`);
        if (fs.existsSync(unityManifest) && fs.existsSync(blenderManifest) && fs.existsSync(fbxPath) && !rigBtnDisabled) {
            completed = true;
            break;
        }
        await delay(1000);
    }
    assert(completed, `Timed out waiting for export files in exports/${exportName}`);
    assert(fs.existsSync(blendPath), `Missing ${blendPath}`);
    assert(fs.existsSync(glbOutPath), `Missing ${glbOutPath}`);

    return {
        unityManifest: JSON.parse(fs.readFileSync(unityManifest, "utf8")),
        blenderManifest: JSON.parse(fs.readFileSync(blenderManifest, "utf8")),
    };
}

async function waitForExtractionResult(client, timeoutSec = 300) {
    let extracted = null;
    for (let i = 0; i < timeoutSec; i++) {
        const st = await client.eval(`(() => {
            const badge = document.getElementById('baker-status-badge');
            const badgeStyle = badge ? getComputedStyle(badge) : null;
            const p3 = document.getElementById('panel-3');
            return {
                glbPath: typeof window.getExtractedGlbPath === 'function' ? window.getExtractedGlbPath() : null,
                step3Active: p3 ? p3.classList.contains('active') : false,
                badgeVisible: badgeStyle ? badgeStyle.display !== 'none' : false,
                badgeText: badge ? badge.textContent.trim() : '',
                badgeTitle: badge ? (badge.title || '') : '',
                toasts: window.__fLiteToasts || [],
                viewerSrc: document.querySelector('model-viewer')?.src || ''
            };
        })()`);
        if (st.glbPath && st.step3Active && st.badgeVisible && st.badgeText) {
            extracted = st;
            break;
        }
        await delay(1000);
    }
    assert(extracted, "Timed out waiting for Step 3 extraction result and #baker-status-badge");
    return extracted;
}

async function main() {
    const args = parseArgs(process.argv.slice(2));
    const scenario = args.scenario;
    const exportName = args.exportName || SCENARIO_EXPORT_NAMES[scenario];
    assert(exportName, `Unknown scenario: ${scenario}`);

    const expectedDir = path.join(REPO_ROOT, "exports", exportName);
    if (fs.existsSync(expectedDir)) {
        fs.rmSync(expectedDir, { recursive: true, force: true });
    }

    const profile = path.join(os.tmpdir(), `falco3d_phase_f_${scenario}_${Date.now()}`);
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
    assert(page && page.webSocketDebuggerUrl, `No Chrome CDP page found on port ${args.port}`);

    const client = new CDPClient(page.webSocketDebuggerUrl);
    await client.connect();
    try {
        await client.send("Page.enable");
        await client.send("Runtime.enable");
        await client.send("Log.enable");
        await client.send("DOM.enable");
        await client.send("Page.navigate", { url: TARGET_URL });

        console.log(`[${scenario}] Waiting for AI Pronto | Blender Pronto...`);
        let readyState = null;
        for (let i = 0; i < 60; i++) {
            const st = await client.eval(`(() => {
                const banner = document.getElementById('fault-inject-banner');
                const pill = document.getElementById('server-status-pill');
                return {
                    pill: pill ? pill.textContent.trim() : '',
                    hasBadge: !!document.getElementById('baker-status-badge'),
                    hasHelpers: typeof window.prepareExtractFromStatePath === 'function',
                    bannerDisplay: banner ? getComputedStyle(banner).display : 'missing',
                    bannerText: banner ? banner.textContent.trim() : '',
                };
            })()`);
            if (st.pill.includes("AI Pronto | Blender Pronto") && st.hasBadge && st.hasHelpers) {
                readyState = st;
                break;
            }
            await delay(500);
        }
        assert(readyState, "UI did not reach AI Pronto | Blender Pronto");
        await delay(800);

        const bannerCheck = await client.eval(`(() => {
            const b = document.getElementById('fault-inject-banner');
            return { display: b ? getComputedStyle(b).display : 'missing', text: b ? b.textContent.trim() : '' };
        })()`);

        if (scenario === "tier1" || scenario === "tier1_humanoid" || scenario === "missing_sidecar" || scenario === "rebake_integrity_pass" || scenario === "g1_all_clips_rebake") {
            assert(bannerCheck.display === "none", `Expected #fault-inject-banner hidden in ${scenario}, got ${JSON.stringify(bannerCheck)}`);
        } else {
            assert(bannerCheck.display !== "none", `Expected #fault-inject-banner visible in ${scenario}, got ${JSON.stringify(bannerCheck)}`);
            assert(bannerCheck.text.includes("Modalità test fault-injection attiva") && bannerCheck.text.includes(scenario),
                `Unexpected banner text in ${scenario}: ${bannerCheck.text}`);
        }

        await installToastObserver(client);

        let statePath = args.statePath || null;
        let extracted = null;

        if (scenario === "tier1") {
            const samplePath = args.sample
                ? path.resolve(args.sample)
                : path.join(REPO_ROOT, "assets", "internet_samples", "01_homer_simpson.png");
            assert(fs.existsSync(samplePath), `Missing sample image: ${samplePath}`);
            const doc = await client.send("DOM.getDocument", { depth: -1 });
            const q = await client.send("DOM.querySelector", { nodeId: doc.root.nodeId, selector: "#slot-input-front" });
            assert(q && q.nodeId, "Missing #slot-input-front element");
            await client.send("DOM.setFileInputFiles", { files: [samplePath], nodeId: q.nodeId });

            let canGenerate = false;
            for (let i = 0; i < 45; i++) {
                const genSt = await client.eval(`(() => ({
                    disabled: document.getElementById('generate-btn')?.disabled ?? true,
                    previewSrc: document.getElementById('preview-front')?.src || '',
                }))()`);
                if (!genSt.disabled && genSt.previewSrc) {
                    canGenerate = true;
                    break;
                }
                await delay(400);
            }
            assert(canGenerate, "#generate-btn stayed disabled after uploading sample image");
            await delay(2000);

            console.log("[tier1] Clicking #generate-btn...");
            await client.eval(`document.getElementById('generate-btn').click()`);

            for (let i = 0; i < 240; i++) {
                const sp = await client.eval(`(() => ({
                    statePath: window.getGenerationStatePath(),
                    extractVisible: getComputedStyle(document.getElementById('extract-btn')).display !== 'none',
                }))()`);
                if (sp.statePath && sp.extractVisible) {
                    statePath = sp.statePath;
                    break;
                }
                await delay(1000);
            }
            assert(statePath, "Timed out waiting for #generate-btn completion / state_path");
            console.log(`[tier1] state_path=${statePath}; clicking #extract-btn...`);
            await client.eval(`window.__fLiteToasts = []; document.getElementById('extract-btn').click()`);
            extracted = await waitForExtractionResult(client, 300);

            assert(extracted.badgeText.includes("Baker AAA 4096px") && extracted.badgeText.includes("Tier 1"),
                `Expected Tier 1 badge, got: ${extracted.badgeText}`);

            const { unityManifest, blenderManifest } = await waitForRigAndExport(client, exportName);
            for (const m of [unityManifest, blenderManifest]) {
                assert(m.extraction_report && typeof m.extraction_report === "object", `Expected extraction_report object, got ${m.extraction_report}`);
                assert(m.baker_tier === "tier1_aaa_full", `Expected tier1_aaa_full, got ${m.baker_tier}`);
                assert(m.degraded === false, `Expected degraded=false, got ${m.degraded}`);
                assert(m.texture_size_requested === 4096 && m.texture_size_used === 4096, `Unexpected texture sizes: ${JSON.stringify(m)}`);
                assert(m.normal_source === "aaa_high_to_low_rnm", `Unexpected normal_source: ${m.normal_source}`);
                assert(m.ao_source === "aaa_geometric_cavity_dog", `Unexpected ao_source: ${m.ao_source}`);
                assert(m.fallback_reason === null, `Expected fallback_reason=null, got ${m.fallback_reason}`);
            }

            if (args.outJson) {
                fs.writeFileSync(args.outJson, JSON.stringify({
                    statePath,
                    glbPath: extracted.glbPath,
                    glbUrl: extracted.viewerSrc,
                }, null, 2));
            }
            console.log("SCENARIO_OK", { scenario, badge: extracted.badgeText, toasts: extracted.toasts, statePath, glbPath: extracted.glbPath });
        } else if (scenario === "tier1_humanoid") {
            assert(statePath, `--state-path required for ${scenario}`);
            const prepped = await client.eval(`window.prepareExtractFromStatePath(${JSON.stringify(statePath)})`);
            assert(prepped, "prepareExtractFromStatePath returned false");
            await client.eval(`window.__fLiteToasts = []; document.getElementById('extract-btn').click()`);
            extracted = await waitForExtractionResult(client, 300);

            assert(extracted.badgeText === "Baker AAA 4096px · Tier 1",
                `Expected strictly clean Tier 1 badge without warnings, got: ${extracted.badgeText}`);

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

            const { unityManifest, blenderManifest } = await waitForRigAndExport(client, exportName);
            const postRigToasts = await client.eval(`window.__fLiteToasts || []`);
            for (const m of [unityManifest, blenderManifest]) {
                assert(m.extraction_report && typeof m.extraction_report === "object", `Expected extraction_report object`);
                assert(m.baker_tier === "tier1_aaa_full", `Expected tier1_aaa_full, got ${m.baker_tier}`);
                assert(m.degraded === false, `Expected degraded=false`);
                assert(m.texture_size_requested === 4096 && m.texture_size_used === 4096);
                assert(m.quality_gate?.status === "ok", `Expected quality_gate.status='ok', got ${JSON.stringify(m.quality_gate)}`);
                assert(m.quality_gate?.zero_area_faces === 0, `Expected zero_area_faces=0, got ${m.quality_gate?.zero_area_faces}`);
                assert(Array.isArray(m.quality_gate?.warnings) && m.quality_gate.warnings.length === 0, `Expected 0 warnings`);
                assert(m.bones && m.bones.length >= 52, `Expected >=52 bones, got ${m.bones?.length}`);
                assert(m.blendshapes && m.blendshapes.length === 5, `Expected 5 blendshapes, got ${m.blendshapes?.length}`);
                assert(m.rig_integrity && typeof m.rig_integrity === "object", `Expected rig_integrity object in manifest`);
                if (m.rig_integrity.passed === false) {
                    assert(m.quality_gate_passed === false, `Expected quality_gate_passed=false when rig_integrity fails`);
                    assert(m.morphology_detection?.forced_override === true, `Expected forced_override=true`);
                    assert(postRigToasts.some((t) => t.includes("Integrità rig non superata")), `Expected visible rig integrity warning toast, got ${JSON.stringify(postRigToasts)}`);
                }
            }
            if (args.expectIntegrityFail) {
                assert(unityManifest.rig_integrity.passed === false,
                    `Expected rig_integrity.passed=false with --expect-integrity-fail, got ${JSON.stringify(unityManifest.rig_integrity)}`);
                assert(unityManifest.quality_gate_passed === false,
                    `Expected quality_gate_passed=false, got ${unityManifest.quality_gate_passed}`);
            } else {
                assert(unityManifest.rig_integrity.passed === true,
                    `Rig integrity FAILED on ${exportName} (truthful UI warning verified): ${JSON.stringify(unityManifest.rig_integrity)}`);
            }
            console.log("SCENARIO_OK", {
                scenario,
                badge: extracted.badgeText,
                quality_gate: unityManifest.quality_gate,
                rig_integrity: unityManifest.rig_integrity,
                bones: unityManifest.bones.length,
                blendshapes: unityManifest.blendshapes.length,
                vertex_count: unityManifest.vertex_count,
            });
        } else if (scenario === "oom_4096" || scenario === "remesh_error" || scenario === "tier3_ovoxel") {
            assert(statePath, `--state-path required for ${scenario}`);
            const prepped = await client.eval(`window.prepareExtractFromStatePath(${JSON.stringify(statePath)})`);
            assert(prepped, "prepareExtractFromStatePath returned false");
            await client.eval(`window.__fLiteToasts = []; document.getElementById('extract-btn').click()`);
            extracted = await waitForExtractionResult(client, 300);

            if (scenario === "oom_4096") {
                assert(extracted.badgeText.includes("Tier 2") && extracted.badgeText.includes("2048px") && extracted.badgeText.includes("OOM"),
                    `Expected Tier 2 OOM 2048px badge, got: ${extracted.badgeText}`);
                assert(extracted.toasts.some((t) => t.includes("Tier 2") && t.includes("2048px") && t.includes("OOM")),
                    `Missing degradation toast in ${JSON.stringify(extracted.toasts)}`);
            } else if (scenario === "remesh_error") {
                assert(extracted.badgeText.includes("Tier 2") && extracted.badgeText.includes("no-remesh") && extracted.badgeText.includes("4096px"),
                    `Expected Tier 2 no-remesh badge, got: ${extracted.badgeText}`);
                assert(extracted.toasts.some((t) => t.includes("Tier 2") && t.includes("no-remesh")),
                    `Missing remesh fallback toast in ${JSON.stringify(extracted.toasts)}`);
            } else if (scenario === "tier3_ovoxel") {
                assert(extracted.badgeText.includes("Fallback Tier 3: normal/AO approssimate"),
                    `Expected Tier 3 explicit normal/AO badge, got: ${extracted.badgeText}`);
                assert(extracted.toasts.some((t) => t.includes("Fallback Tier 3: normal/AO approssimate")),
                    `Missing Tier 3 explicit toast in ${JSON.stringify(extracted.toasts)}`);
            }

            const { unityManifest, blenderManifest } = await waitForRigAndExport(client, exportName);
            for (const m of [unityManifest, blenderManifest]) {
                assert(m.extraction_report && typeof m.extraction_report === "object", `Expected extraction_report object, got ${m.extraction_report}`);
                assert(m.degraded === true, `Expected degraded=true in ${scenario}`);
                assert(typeof m.fallback_reason === "string" && m.fallback_reason.length > 0, `Expected non-empty fallback_reason`);
                if (scenario === "oom_4096") {
                    assert(m.baker_tier === "tier2_aaa_oom_2048", `Got ${m.baker_tier}`);
                    assert(m.texture_size_requested === 4096 && m.texture_size_used === 2048);
                    assert(m.extraction_report.oom_retried === true, `Expected oom_retried=true, got ${m.extraction_report.oom_retried}`);
                    assert(m.normal_source === "aaa_high_to_low_rnm");
                    assert(m.ao_source === "aaa_geometric_cavity_dog");
                } else if (scenario === "remesh_error") {
                    assert(m.baker_tier === "tier2_aaa_no_remesh", `Got ${m.baker_tier}`);
                    assert(m.texture_size_used === 4096);
                    assert(m.normal_source === "aaa_high_to_low_rnm");
                } else if (scenario === "tier3_ovoxel") {
                    assert(m.baker_tier === "tier3_ovoxel_fallback", `Got ${m.baker_tier}`);
                    assert(m.normal_source === "fallback_albedo_approx", `Got ${m.normal_source}`);
                    assert(m.ao_source === "fallback_albedo_approx", `Got ${m.ao_source}`);
                }
            }
            console.log("SCENARIO_OK", { scenario, badge: extracted.badgeText, toasts: extracted.toasts, banner: bannerCheck.text });
        } else if (scenario === "missing_sidecar") {
            assert(args.glbPath, "--glb-path required for missing_sidecar");
            const meta = await client.eval(`window.prepareMissingSidecarStudio(${JSON.stringify(args.glbPath)}, ${JSON.stringify(args.glbUrl || "")})`);
            assert(meta && meta.available === false && meta.status === "unavailable" && meta.degraded === null, `Expected unavailable meta with degraded=null, got ${JSON.stringify(meta)}`);

            let badgeText = "";
            for (let i = 0; i < 30; i++) {
                const st = await client.eval(`(() => {
                    const b = document.getElementById('baker-status-badge');
                    return { visible: b && getComputedStyle(b).display !== 'none', text: b ? b.textContent.trim() : '', rigDisabled: document.getElementById('rig-btn')?.disabled ?? true };
                })()`);
                if (st.visible && st.text && !st.rigDisabled) {
                    badgeText = st.text;
                    break;
                }
                await delay(500);
            }
            assert(badgeText === "Stato baker non disponibile", `Expected unavailable badge, got: ${badgeText}`);

            const { unityManifest, blenderManifest } = await waitForRigAndExport(client, exportName);
            for (const m of [unityManifest, blenderManifest]) {
                assert(m.extraction_report === "unavailable", `Expected extraction_report=unavailable, got ${m.extraction_report}`);
                assert(m.baker_tier === "unavailable", `Expected baker_tier=unavailable, got ${m.baker_tier}`);
                assert(m.degraded === null, `Expected degraded=null when sidecar unavailable, got ${m.degraded}`);
                assert(typeof m.extraction_report_reason === "string" && m.extraction_report_reason.length > 0, `Missing extraction_report_reason`);
            }
            console.log("SCENARIO_OK", { scenario, badge: badgeText, extraction_report: unityManifest.extraction_report, reason: unityManifest.extraction_report_reason });
        } else if (scenario === "rebake_integrity_pass") {
            const glbPathArg = args.glbPath || "/app/exports/RobotTurnaround_MV_290096/blender/RobotTurnaround_MV_290096_animated.glb";
            const glbUrlArg = args.glbUrl || "/exports/RobotTurnaround_MV_290096/blender/RobotTurnaround_MV_290096_animated.glb";
            const meta = await client.eval(`window.prepareMissingSidecarStudio(${JSON.stringify(glbPathArg)}, ${JSON.stringify(glbUrlArg)})`);
            assert(meta, "prepareMissingSidecarStudio returned falsy");

            await client.eval(`(() => {
                window.__fLiteToasts = [];
                const animSel = document.getElementById('anim-preset');
                if (animSel) { animSel.value = 'walk'; animSel.dispatchEvent(new Event('change')); }
                const studioAnim = document.getElementById('studio-anim-preset');
                if (studioAnim) { studioAnim.value = 'walk'; studioAnim.dispatchEvent(new Event('change')); }
                const rb = document.getElementById('rebake-anim-btn');
                if (rb) rb.click();
            })()`);
            await delay(400);

            const modalVisible = await client.eval(`getComputedStyle(document.getElementById('export-name-modal')).display !== 'none'`);
            assert(modalVisible, "#export-name-modal did not open for #rebake-anim-btn");
            await client.eval(`(() => {
                const inp = document.getElementById('export-model-name-input');
                inp.value = ${JSON.stringify(exportName)};
                inp.dispatchEvent(new Event('input'));
                document.getElementById('export-name-confirm-btn').click();
            })()`);

            const uManPath = path.join(expectedDir, "unity", `${exportName}_manifest.json`);
            const bManPath = path.join(expectedDir, "blender", `${exportName}_manifest.json`);
            let done = false;
            for (let i = 0; i < 180; i++) {
                const rbDisabled = await client.eval(`document.getElementById('rebake-anim-btn')?.disabled`);
                if (fs.existsSync(uManPath) && fs.existsSync(bManPath) && !rbDisabled) {
                    done = true;
                    break;
                }
                await delay(1000);
            }
            assert(done, `Timed out waiting for rebake manifests in exports/${exportName}`);
            const unityManifest = JSON.parse(fs.readFileSync(uManPath, "utf8"));
            const blenderManifest = JSON.parse(fs.readFileSync(bManPath, "utf8"));
            const postToasts = await client.eval(`window.__fLiteToasts || []`);

            for (const m of [unityManifest, blenderManifest]) {
                assert(m.rig_integrity && m.rig_integrity.passed === true, `Expected rig_integrity.passed=true, got ${JSON.stringify(m.rig_integrity)}`);
                assert(Array.isArray(m.rig_integrity.errors) && m.rig_integrity.errors.length === 0, `Expected 0 errors`);
                assert(m.rig_integrity.metrics?.head_arm_bleed_pct === 0, `Expected head_arm_bleed_pct=0, got ${m.rig_integrity.metrics?.head_arm_bleed_pct}`);
            }
            assert(!postToasts.some((t) => t.includes("Integrità rig non superata")), `Unexpected failure toast: ${JSON.stringify(postToasts)}`);
            console.log("SCENARIO_OK", { scenario, exportName, rig_integrity: unityManifest.rig_integrity, toasts: postToasts });
        } else if (scenario === "g1_all_clips_rebake") {
            const glbPathArg = args.glbPath || "/app/exports/RobotTurnaround_MV_290096/blender/RobotTurnaround_MV_290096_animated.glb";
            const glbUrlArg = args.glbUrl || "/exports/RobotTurnaround_MV_290096/blender/RobotTurnaround_MV_290096_animated.glb";
            const meta = await client.eval(`window.prepareMissingSidecarStudio(${JSON.stringify(glbPathArg)}, ${JSON.stringify(glbUrlArg)})`);
            assert(meta, "prepareMissingSidecarStudio returned falsy");

            // Verify defaults are `all_standard` without touching preset dropdowns; enable fingers & face checkboxes
            const defaultState = await client.eval(`(() => {
                window.__fLiteToasts = [];
                const animSel = document.getElementById('anim-preset');
                const studioSel = document.getElementById('studio-anim-preset');
                const setCheck = (id, val) => {
                    const el = document.getElementById(id);
                    if (el && el.checked !== val) el.click();
                };
                setCheck('include-fingers-check', true);
                setCheck('include-face-check', true);
                return {
                    animDefault: animSel ? animSel.value : null,
                    studioDefault: studioSel ? studioSel.value : null,
                };
            })()`);
            assert(defaultState.animDefault === "all_standard", `Expected #anim-preset default 'all_standard', got ${defaultState.animDefault}`);
            assert(defaultState.studioDefault === "all_standard", `Expected #studio-anim-preset default 'all_standard', got ${defaultState.studioDefault}`);

            await client.eval(`document.getElementById('rebake-anim-btn').click()`);
            await delay(400);
            const modalVisible = await client.eval(`getComputedStyle(document.getElementById('export-name-modal')).display !== 'none'`);
            assert(modalVisible, "#export-name-modal did not open for #rebake-anim-btn");
            await client.eval(`(() => {
                const inp = document.getElementById('export-model-name-input');
                inp.value = ${JSON.stringify(exportName)};
                inp.dispatchEvent(new Event('input'));
                document.getElementById('export-name-confirm-btn').click();
            })()`);

            const uManPath = path.join(expectedDir, "unity", `${exportName}_manifest.json`);
            const bManPath = path.join(expectedDir, "blender", `${exportName}_manifest.json`);
            let done = false;
            for (let i = 0; i < 180; i++) {
                const rbDisabled = await client.eval(`document.getElementById('rebake-anim-btn')?.disabled`);
                if (fs.existsSync(uManPath) && fs.existsSync(bManPath) && !rbDisabled) {
                    done = true;
                    break;
                }
                await delay(1000);
            }
            assert(done, `Timed out waiting for G1 rebake manifests in exports/${exportName}`);

            // Wait for <model-viewer> GLB load & #viewer-anim-switcher buttons (T-Pose + 8 clips = 9 buttons)
            let viewerUi = null;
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
                    viewerUi = st;
                    break;
                }
                await delay(500);
            }
            assert(viewerUi, "Timed out waiting for <model-viewer> 8 animations & 9 switcher buttons");

            const unityManifest = JSON.parse(fs.readFileSync(uManPath, "utf8"));
            const blenderManifest = JSON.parse(fs.readFileSync(bManPath, "utf8"));
            const postToasts = await client.eval(`window.__fLiteToasts || []`);

            for (const m of [unityManifest, blenderManifest]) {
                assert(m.animation === "all_standard", `Expected animation='all_standard', got ${m.animation}`);
                assert(Array.isArray(m.clips_baked) && m.clips_baked.length === 8, `Expected 8 clips_baked, got ${JSON.stringify(m.clips_baked)}`);
                assert(Array.isArray(m.bones) && m.bones.length === 52, `Expected 52 bones, got ${m.bones?.length}`);
                assert(Array.isArray(m.finger_bones) && m.finger_bones.length === 30, `Expected 30 finger_bones, got ${m.finger_bones?.length}`);
                assert(Array.isArray(m.face_bones) && m.face_bones.length === 3, `Expected 3 face_bones, got ${m.face_bones?.length}`);
                assert(Array.isArray(m.blendshapes) && m.blendshapes.length === 5, `Expected 5 blendshapes, got ${m.blendshapes?.length}`);
                assert(m.rig_integrity && m.rig_integrity.passed === true, `Expected rig_integrity.passed=true, got ${JSON.stringify(m.rig_integrity)}`);
            }
            assert(!postToasts.some((t) => t.includes("Integrità rig non superata")), `Unexpected failure toast: ${JSON.stringify(postToasts)}`);
            console.log("SCENARIO_OK", {
                scenario,
                exportName,
                clips_baked: unityManifest.clips_baked,
                viewerAnimsCount: viewerUi.anims.length,
                switcherButtonsCount: viewerUi.buttons.length,
                bones: unityManifest.bones.length,
                finger_bones: unityManifest.finger_bones.length,
                face_bones: unityManifest.face_bones.length,
                blendshapes: unityManifest.blendshapes.length,
                rig_integrity: unityManifest.rig_integrity,
                toasts: postToasts,
            });
        }

        assert(client.exceptions.length === 0, `JS exceptions detected: ${JSON.stringify(client.exceptions)}`);
        assert(client.consoleErrors.length === 0, `Console errors detected: ${JSON.stringify(client.consoleErrors)}`);
    } finally {
        client.close();
        try { chromeProc.kill(); } catch (e) {}
        try { fs.rmSync(profile, { recursive: true, force: true }); } catch (e) {}
    }
}

main().catch((err) => {
    console.error("PHASE_F_LITE_CHROME_E2E_FAILED:", err);
    process.exit(1);
});
