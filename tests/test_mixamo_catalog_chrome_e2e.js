const DEBUG_PORT = 9222;
const TARGET_URL = 'http://localhost:7860';

function delay(ms) {
    return new Promise(resolve => setTimeout(resolve, ms));
}

async function waitFor(client, expression, description, timeoutMs = 30000) {
    const deadline = Date.now() + timeoutMs;
    while (Date.now() < deadline) {
        const result = await client.eval(expression);
        if (result) return result;
        await delay(250);
    }
    throw new Error(`Timed out waiting for ${description}`);
}

class CDPClient {
    constructor(wsUrl) {
        this.ws = new WebSocket(wsUrl);
        this.nextId = 1;
        this.callbacks = new Map();
        this.exceptions = [];
        this.consoleErrors = [];
    }

    async connect() {
        await new Promise((resolve, reject) => {
            this.ws.onopen = resolve;
            this.ws.onerror = reject;
        });
        this.ws.onmessage = event => {
            const message = JSON.parse(event.data);
            if (message.id && this.callbacks.has(message.id)) {
                const { resolve, reject } = this.callbacks.get(message.id);
                this.callbacks.delete(message.id);
                if (message.error) reject(new Error(message.error.message));
                else resolve(message.result);
            } else if (message.method === 'Runtime.exceptionThrown') {
                this.exceptions.push(message.params);
            } else if (message.method === 'Runtime.consoleAPICalled'
                && message.params.type === 'error') {
                this.consoleErrors.push(message.params);
            }
        };
        await this.send('Runtime.enable');
        await this.send('Page.enable');
    }

    send(method, params = {}) {
        return new Promise((resolve, reject) => {
            const id = this.nextId++;
            this.callbacks.set(id, { resolve, reject });
            this.ws.send(JSON.stringify({ id, method, params }));
        });
    }

    async eval(expression) {
        const result = await this.send('Runtime.evaluate', {
            expression,
            returnByValue: true,
            awaitPromise: true,
        });
        if (result.exceptionDetails) {
            throw new Error(`Browser evaluation failed: ${JSON.stringify(result.exceptionDetails)}`);
        }
        return result.result?.value;
    }

    close() {
        this.ws.close();
    }
}

async function main() {
    const response = await fetch(`http://127.0.0.1:${DEBUG_PORT}/json`);
    if (!response.ok) throw new Error(`Chrome remote debugging unavailable on port ${DEBUG_PORT}`);
    const targets = await response.json();
    const page = targets.find(target => target.type === 'page' && target.webSocketDebuggerUrl);
    if (!page) throw new Error('No Chrome page is available on the configured debugging port');

    const client = new CDPClient(page.webSocketDebuggerUrl);
    try {
        await client.connect();
        await client.send('Page.navigate', { url: TARGET_URL });
        await waitFor(client, `document.getElementById('mixamo-clip-select')`, 'Falco3DGen Web UI');
        const status = await waitFor(
            client,
            `(() => {
                const text = document.getElementById('server-status-pill')?.textContent || '';
                return /AI Ready|AI Pronto/i.test(text) && /Blender Ready|Blender Pronto/i.test(text)
                    ? text.trim() : null;
            })()`,
            'AI and Blender readiness'
        );
        console.log(`UI server status: ${status}`);

        const state = await waitFor(
            client,
            `(() => {
                const select = document.getElementById('mixamo-clip-select');
                return select && select.options.length > 1
                    ? { optionCount: select.options.length, status: document.getElementById('mixamo-clip-status')?.textContent || '' }
                    : null;
            })()`,
            'local Mixamo catalog in the UI'
        );
        const catalog = await client.eval(`(async () => {
            const response = await fetch('/api/mixamo_clips');
            if (!response.ok) throw new Error('Catalog endpoint failed: ' + response.status);
            return await response.json();
        })()`);
        if (!Array.isArray(catalog.clips) || catalog.clips.length === 0) {
            throw new Error('The local Mixamo catalog is empty');
        }

        const uiState = await client.eval(`(() => {
            const rig = document.getElementById('rig-type');
            rig.value = 'humanoid';
            rig.dispatchEvent(new Event('change', { bubbles: true }));
            const skeleton = document.getElementById('enable-skeleton-check');
            skeleton.checked = true;
            skeleton.dispatchEvent(new Event('change', { bubbles: true }));
            const animation = document.getElementById('enable-animation-check');
            animation.checked = true;
            animation.dispatchEvent(new Event('change', { bubbles: true }));
            const select = document.getElementById('mixamo-clip-select');
            return {
                enabled: !select.disabled,
                selected: select.value,
                optionValues: Array.from(select.options).slice(1).map(option => option.value),
                optionDisabled: Array.from(select.options).slice(1).map(option => option.disabled),
                includeToesDefault: document.getElementById('include-toes-check')?.checked,
                normalizeBindPoseDefault: document.getElementById('normalize-bind-pose-check')?.checked,
                inPlaceDisabled: document.getElementById('mixamo-in-place-check').disabled,
                status: document.getElementById('mixamo-clip-status').textContent
            };
        })()`);
        if (!uiState.enabled || uiState.selected !== '' || !uiState.inPlaceDisabled || !uiState.includeToesDefault || uiState.normalizeBindPoseDefault !== false) {
            throw new Error(`Unexpected initial selection state: ${JSON.stringify(uiState)}`);
        }
        if (state.optionCount !== catalog.clips.length + 1
            || uiState.optionValues.length !== catalog.clips.length
            || uiState.optionValues.some((value, index) => value !== catalog.clips[index].relative_path)
            || uiState.optionDisabled.some((disabled, index) =>
                disabled !== !['loop', 'one_shot'].includes(catalog.clips[index].kind))) {
            throw new Error('UI clip options do not match the local catalog');
        }
        if (catalog.redistributable !== false
            || catalog.clips.some(clip => clip.redistributable !== false
                || clip.relative_path.startsWith('/')
                || /^[A-Za-z]:/.test(clip.relative_path)
                || clip.relative_path.split(/[\\/]/).includes('..'))) {
            throw new Error('Catalog contains redistributable or absolute-path asset metadata');
        }
        if (!/non redistribuibili/i.test(uiState.status)) {
            throw new Error('UI does not disclose that local Mixamo assets are non-redistributable');
        }
        if (client.exceptions.length || client.consoleErrors.length) {
            throw new Error(JSON.stringify({
                exceptions: client.exceptions.slice(0, 3),
                consoleErrors: client.consoleErrors.slice(0, 3)
            }));
        }
        console.log(`Catalog loaded in UI: ${catalog.clips.length} local clips; none selected; no rig/export started; 0 console errors.`);
    } finally {
        client.close();
    }
}

main().catch(error => {
    console.error(error);
    process.exitCode = 1;
});
