const { spawn } = require('child_process');
const http = require('http');
const path = require('path');
const fs = require('fs');

const PORT = 9222;
const TARGET_URL = "http://localhost:7860";
const CHROME_PATH = "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe";
const TARGET_DEVTOOLS_PORT = path.join(process.env.LOCALAPPDATA, 'Google', 'Chrome', 'User Data', 'DevToolsActivePort');
const PROFILE_DIR = path.join(process.env.LOCALAPPDATA, 'Google', 'Chrome', 'RemoteProfile');

function getVersionInfo(port) {
    return new Promise((resolve) => {
        const req = http.get(`http://127.0.0.1:${port}/json/version`, (res) => {
            let data = '';
            res.on('data', chunk => { data += chunk; });
            res.on('end', () => {
                try {
                    const json = JSON.parse(data);
                    resolve({ statusCode: res.statusCode, json });
                } catch (e) {
                    resolve({ statusCode: res.statusCode, json: null });
                }
            });
        });
        req.on('error', () => resolve(null));
        req.setTimeout(1500, () => {
            req.destroy();
            resolve(null);
        });
    });
}

function delay(ms) {
    return new Promise(resolve => setTimeout(resolve, ms));
}

function syncPortFile(guidPath) {
    const content = `${PORT}\n${guidPath}\n`;
    try {
        const targetDir = path.dirname(TARGET_DEVTOOLS_PORT);
        if (!fs.existsSync(targetDir)) fs.mkdirSync(targetDir, { recursive: true });
        fs.writeFileSync(TARGET_DEVTOOLS_PORT, content, 'utf8');
        console.log(`[OK] DevToolsActivePort sincronizzato:\n${content.trim()}`);
    } catch (err) {
        console.error("[WARN] Errore scrittura DevToolsActivePort:", err.message);
    }
}

function hasValidActivePortFile(port) {
    if (!fs.existsSync(TARGET_DEVTOOLS_PORT)) {
        return false;
    }
    try {
        const lines = fs.readFileSync(TARGET_DEVTOOLS_PORT, 'utf8')
            .split(/\r?\n/)
            .map((line) => line.trim())
            .filter(Boolean);
        return (
            lines.length >= 2 &&
            Number(lines[0]) === port &&
            /^\/devtools\/browser\/[a-zA-Z0-9-]+$/.test(lines[1])
        );
    } catch (_) {
        return false;
    }
}

async function main() {
    console.log(`[1/3] Verifica se Chrome DevTools e' gia' attivo su porta ${PORT}...`);
    let probe = await getVersionInfo(PORT);
    let info = probe && probe.json;
    if (info && info.webSocketDebuggerUrl) {
        console.log("[OK] Chrome DevTools e' gia' attivo.");
        const match = info.webSocketDebuggerUrl.match(/\/devtools\/browser\/[a-zA-Z0-9-]+/);
        if (match) syncPortFile(match[0]);
        process.exit(0);
    }

    if (probe !== null && hasValidActivePortFile(PORT)) {
        console.log(`[OK] Chrome DevTools attivo su porta ${PORT} tramite DevToolsActivePort.`);
        process.exit(0);
    }

    console.log("[2/3] Avvio automatico di Google Chrome su desktop con Remote Debugging...");
    if (!fs.existsSync(PROFILE_DIR)) {
        fs.mkdirSync(PROFILE_DIR, { recursive: true });
    }

    const p = spawn(CHROME_PATH, [
        `--remote-debugging-port=${PORT}`,
        `--remote-allow-origins=*`,
        `--user-data-dir=${PROFILE_DIR}`,
        `--no-first-run`,
        `--no-default-browser-check`,
        `--start-maximized`,
        TARGET_URL
    ], {
        detached: true,
        stdio: 'ignore' // Nessun pipe, evita crash da EPIPE su chiusura parent
    });

    p.unref();

    console.log(`[3/3] Attesa conferma socket porta ${PORT}...`);
    for (let i = 0; i < 30; i++) {
        await delay(400);
        probe = await getVersionInfo(PORT);
        info = probe && probe.json;
        if (info && info.webSocketDebuggerUrl) {
            const match = info.webSocketDebuggerUrl.match(/\/devtools\/browser\/[a-zA-Z0-9-]+/);
            if (match) syncPortFile(match[0]);
            console.log("\n=======================================================");
            console.log(">>> GOOGLE CHROME AVVIATO CON SUCCESSO SUL MONITOR! <<<");
            console.log("Porta 9222 attiva, DevToolsActivePort pronto per l'agent.");
            console.log("=======================================================\n");
            if (process.argv.includes('--daemon')) {
                console.log("[DAEMON] Mantenimento processo Chrome attivo in background...");
                setInterval(() => {}, 60000);
                return;
            }
            process.exit(0);
        }
    }

    console.error(`[ERRORE] Timeout connessione socket porta ${PORT}`);
    process.exit(1);
}

main().catch(err => {
    console.error("Errore:", err);
    process.exit(1);
});
