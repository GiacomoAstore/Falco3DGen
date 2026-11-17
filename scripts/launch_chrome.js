const { spawn } = require('child_process');
const http = require('http');
const path = require('path');
const fs = require('fs');
const os = require('os');

const PORT = 9222;
const TARGET_URL = "http://localhost:7860";
const CHROME_PATH = "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe";
const TARGET_DEVTOOLS_PORT = path.join(process.env.LOCALAPPDATA, 'Google', 'Chrome', 'User Data', 'DevToolsActivePort');
const PROFILE_DIR = path.join(process.env.LOCALAPPDATA, 'Google', 'Chrome', 'RemoteProfile');

function checkPort(port) {
    return new Promise((resolve) => {
        const req = http.get(`http://127.0.0.1:${port}/json/version`, (res) => {
            // Qualsiasi risposta HTTP (anche 404) indica che il server DevTools e' attivo sul socket
            resolve(true);
        });
        req.on('error', () => resolve(false));
        req.setTimeout(1000, () => {
            req.destroy();
            resolve(false);
        });
    });
}

function delay(ms) {
    return new Promise(resolve => setTimeout(resolve, ms));
}

async function main() {
    console.log("[1/3] Verifica se Chrome DevTools e' gia' attivo su porta " + PORT + "...");
    const isUp = await checkPort(PORT);
    if (isUp) {
        console.log("[OK] Chrome DevTools e' gia' attivo e pronto all'uso.");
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
        stdio: ['ignore', 'pipe', 'pipe']
    });

    let synchronized = false;

    function handleStderr(chunk) {
        const str = chunk.toString();
        const match = str.match(/DevTools listening on ws:\/\/127\.0\.0\.1:9222(\/devtools\/browser\/[a-zA-Z0-9-]+)/);
        if (match && !synchronized) {
            synchronized = true;
            const subpath = match[1];
            const content = `${PORT}\n${subpath}\n`;
            try {
                const targetDir = path.dirname(TARGET_DEVTOOLS_PORT);
                if (!fs.existsSync(targetDir)) fs.mkdirSync(targetDir, { recursive: true });
                fs.writeFileSync(TARGET_DEVTOOLS_PORT, content, 'utf8');
                console.log("[OK] DevToolsActivePort sincronizzato istantaneamente:\n" + content.trim());
            } catch (err) {
                console.error("[WARN] Errore scrittura DevToolsActivePort:", err.message);
            }
        }
    }

    p.stderr.on('data', handleStderr);
    p.stdout.on('data', handleStderr);

    // Lascia il processo Chrome svincolato in background a schermo
    p.unref();

    console.log("[3/3] Attesa conferma socket porta " + PORT + "...");
    for (let i = 0; i < 25; i++) {
        await delay(300);
        if (await checkPort(PORT)) {
            // Se non ancora sincronizzato da stderr, tenta lettura da profilo
            if (!synchronized) {
                const profileActivePort = path.join(PROFILE_DIR, 'DevToolsActivePort');
                if (fs.existsSync(profileActivePort)) {
                    const content = fs.readFileSync(profileActivePort, 'utf8');
                    fs.writeFileSync(TARGET_DEVTOOLS_PORT, content, 'utf8');
                    console.log("[OK] DevToolsActivePort sincronizzato da profilo.");
                    synchronized = true;
                }
            }
            console.log("\n=======================================================");
            console.log(">>> GOOGLE CHROME AVVIATO CON SUCCESSO SUL MONITOR! <<<");
            console.log("Porta 9222 attiva, DevToolsActivePort pronto per l'agent.");
            console.log("=======================================================\n");
            process.exit(0);
        }
    }

    console.error("[ERRORE] Timeout connessione socket porta " + PORT);
    process.exit(1);
}

main().catch(err => {
    console.error("Errore:", err);
    process.exit(1);
});
