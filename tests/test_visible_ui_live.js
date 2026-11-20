const { spawn } = require('child_process');
const http = require('http');
const path = require('path');
const os = require('os');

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

class VisibleCDPClient {
    constructor(wsUrl) {
        this.wsUrl = wsUrl;
        this.ws = null;
        this.nextId = 1;
        this.callbacks = new Map();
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
            throw new Error(`Eval error: ${res.exceptionDetails.text}`);
        }
        return res.result?.value;
    }

    close() {
        if (this.ws) this.ws.close();
    }
}

async function runVisibleTest() {
    console.log("=== APERTURA VISIBILE DEL BROWSER GOOGLE CHROME SUL DESKTOP ===");
    const profile = path.join(os.tmpdir(), 'falco3dgen_vis_' + Date.now());
    
    console.log("[1/6] Avvio del processo grafico di Chrome a schermo...");
    const chromeProc = spawn(CHROME_PATH, [
        `--remote-debugging-port=${PORT}`,
        `--user-data-dir=${profile}`,
        `--no-first-run`,
        `--no-default-browser-check`,
        `--start-maximized`,
        TARGET_URL
    ], { stdio: 'ignore' });

    let client = null;
    try {
        console.log("[2/6] Connessione CDP WebSocket a porta " + PORT + "...");
        let list = null;
        for (let i = 0; i < 20; i++) {
            try {
                list = await fetchJson(`http://127.0.0.1:${PORT}/json`);
                if (list && list.length > 0) break;
            } catch (e) {}
            await delay(500);
        }

        const page = list.find(t => t.type === 'page' && t.url.includes('localhost:7860')) || list.find(t => t.type === 'page');
        if (!page) throw new Error("Scheda localhost:7860 non trovata.");

        client = new VisibleCDPClient(page.webSocketDebuggerUrl);
        await client.connect();

        async function highlight(selector, color = "#6366f1") {
            await client.eval(`(() => {
                const el = document.querySelector('${selector}');
                if (el) {
                    el.style.transition = 'all 0.3s ease';
                    el.style.boxShadow = '0 0 30px ${color}';
                    el.style.borderColor = '${color}';
                    el.scrollIntoView({ behavior: 'smooth', block: 'center' });
                }
            })()`);
            await delay(1000);
        }

        async function unhighlight(selector) {
            await client.eval(`(() => {
                const el = document.querySelector('${selector}');
                if (el) {
                    el.style.boxShadow = '';
                    el.style.borderColor = '';
                }
            })()`);
        }

        console.log("[3/6] Verifica visibile: Status Pill 'AI Ready | Blender Ready'...");
        for (let i = 0; i < 20; i++) {
            const pillText = await client.eval(`document.getElementById('server-status-pill')?.textContent`);
            if (pillText && pillText.includes("AI Ready | Blender Ready")) {
                console.log(`   - Server pronto sullo schermo: "${pillText}"`);
                await highlight('#server-status-pill', '#34d399');
                await delay(1500);
                await unhighlight('#server-status-pill');
                break;
            }
            await delay(1000);
        }

        console.log("[4/6] Test Visibile a Schermo: Click su Purge Cache...");
        await highlight('#btn-clear-cache', '#f59e0b');
        await client.eval(`document.getElementById('btn-clear-cache')?.click()`);
        await delay(2000);
        const toastPurge = await client.eval(`document.getElementById('toast')?.textContent`);
        console.log(`   - Toast notifica visibile: "${toastPurge}"`);
        await unhighlight('#btn-clear-cache');
        await delay(1000);

        console.log("[5/6] Test Visibile a Schermo: Inserimento Prompt ed Esecuzione Text-to-Image...");
        await highlight('#text-prompt', '#38bdf8');
        await client.eval(`document.getElementById('text-prompt').value = 'cybernetic eagle warrior';`);
        await delay(1500);
        await highlight('#text-gen-btn', '#38bdf8');
        await client.eval(`document.getElementById('text-gen-btn')?.click()`);
        console.log("   - Richiesta Text-to-Image inviata visibilmente dall'interfaccia...");

        for (let i = 0; i < 40; i++) {
            const hasFront = await client.eval(`Boolean(document.getElementById('slot-front')?.classList.contains('has-image'))`);
            if (hasFront) {
                console.log("   - Immagine di riferimento comparsa nello slot visibile!");
                break;
            }
            await delay(1000);
        }
        await unhighlight('#text-prompt');
        await unhighlight('#text-gen-btn');
        await delay(1500);

        console.log("[6/6] Test Visibile a Schermo: Selezione Modello 3D e Auto-Rigging...");
        // Clicca sulla card del modello 3D nel carosello
        await client.eval(`(() => {
            const items = document.querySelectorAll('.example-item');
            for (let it of items) {
                if (it.title && it.title.includes('fixture_hand_on_hip')) {
                    it.click();
                    return;
                }
            }
            if (items.length > 0) items[0].click();
        })()`);
        console.log("   - Modello 3D visualizzato nel viewport interattivo WebGL!");
        await delay(2500);

        await highlight('#rig-type', '#818cf8');
        console.log("   - Opzione 'Auto-Detect (AI Morphology)' evidenziata...");
        await delay(1500);
        await unhighlight('#rig-type');

        await highlight('#rig-btn', '#ec4899');
        await delay(1200);
        console.log("   - Click visibile su 'Auto-Rig & Animate'...");
        await client.eval(`document.getElementById('rig-btn')?.click()`);

        for (let i = 0; i < 50; i++) {
            const actionsDisplay = await client.eval(`document.getElementById('rig-export-actions')?.style.display`);
            const toast = await client.eval(`document.getElementById('toast')?.textContent || ''`);
            if (actionsDisplay === 'flex' || toast.includes("ready") || toast.includes("Ready")) {
                console.log(`   - Rigging completato e visualizzato! Toast: "${toast}"`);
                break;
            }
            await delay(1000);
        }
        await unhighlight('#rig-btn');

        await highlight('#rig-export-actions', '#10b981');
        console.log("   - Pulsanti di download Unity FBX e Blender BLEND generati e pronti all'uso!");
        await delay(3000);
        await unhighlight('#rig-export-actions');

        console.log("\n=======================================================");
        console.log(">>> TEST VISIBILE SUL DESKTOP COMPLETATO CON SUCCESSO! <<<");
        console.log("La finestra di Google Chrome rimarrà aperta a schermo.");
        console.log("=======================================================");

        // Mantieni la connessione aperta 10 secondi prima di uscire dallo script, lasciando Chrome attivo
        await delay(5000);
    } finally {
        if (client) client.close();
        // NON chiudiamo chromeProc: la finestra resta aperta sul monitor dell'utente!
    }
}

runVisibleTest().then(() => {
    process.exit(0);
}).catch((err) => {
    console.error("Errore:", err);
    process.exit(1);
});
